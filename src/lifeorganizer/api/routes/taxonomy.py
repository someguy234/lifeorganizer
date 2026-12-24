"""Collections (top-level categories, instructions, merge) and sub-tags routes."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from lifeorganizer.api.deps import get_db, require_api_auth
from lifeorganizer.api.schemas import (
    CollectionMergeResponse,
    CollectionReExtractResponse,
    CollectionResponse,
    TagWithCountResponse,
)
from lifeorganizer.db.models import (
    Collection,
    IngestionJob,
    KnowledgeItem,
    NotionSyncBinding,
    ParsingWorkflow,
    Tag,
    knowledge_item_tags,
)
from lifeorganizer.vaults.service import maybe_sync_auto_vaults
from lifeorganizer.workflows.service import WorkflowService, slugify

router = APIRouter(prefix="/api/v1", tags=["taxonomy"], dependencies=[Depends(require_api_auth)])
_workflow_service = WorkflowService()


class CollectionReExtractRequest(BaseModel):
    extractor_backend: Literal["default", "pydantic_ai", "cli_agent"] = "default"
    user_hint: str | None = None


class CollectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    slug: str | None = None
    icon: str | None = None
    description: str | None = None
    extraction_instructions: str | None = None
    workflow_id: str | None = None
    source_resolution_mode: Literal["code_repo", "explicit_only", "none"] | None = None
    default_view: Literal["table", "gallery"] = "table"


class CollectionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    icon: str | None = None
    description: str | None = None
    extraction_instructions: str | None = None
    workflow_id: str | None = None
    source_resolution_mode: Literal["code_repo", "explicit_only", "none"] | None = None
    auto_created: bool | None = None
    default_view: Literal["table", "gallery"] | None = None


class CollectionMergeRequest(BaseModel):
    target_collection_id: str


def _serialize_collection(db: Session, col: Collection) -> dict:
    item_count = (
        db.scalar(
            select(func.count())
            .select_from(KnowledgeItem)
            .where(KnowledgeItem.collection_id == col.id)
        )
        or 0
    )
    notion_bound = (
        db.scalar(
            select(func.count())
            .select_from(NotionSyncBinding)
            .where(
                NotionSyncBinding.collection_id == col.id,
                NotionSyncBinding.enabled.is_(True),
            )
        )
        or 0
    ) > 0
    eff_wf = _workflow_service.get_effective_workflow(db, col)
    wf_slug = eff_wf.slug
    return {
        "id": col.id,
        "slug": col.slug,
        "name": col.name,
        "icon": col.icon,
        "description": col.description,
        "extraction_instructions": col.extraction_instructions,
        "workflow_id": col.workflow_id,
        "workflow_slug": wf_slug,
        "source_resolution_mode": col.source_resolution_mode,
        "effective_resolution_mode": eff_wf.source_resolution_mode,
        "auto_created": col.auto_created,
        "is_builtin": col.is_builtin,
        "default_view": col.default_view,
        "item_count": item_count,
        "notion_bound": notion_bound,
    }


@router.get(
    "/collections",
    response_model=list[CollectionResponse],
    summary="List collections",
)
def list_collections(db: Session = Depends(get_db)) -> list[dict]:
    """List all top-level collections (categories) with item counts, effective workflow, and Notion binding status."""
    cols = list(
        db.scalars(select(Collection).order_by(Collection.sort_order, Collection.slug)).all()
    )
    return [_serialize_collection(db, c) for c in cols]


@router.post(
    "/collections",
    status_code=status.HTTP_201_CREATED,
    response_model=CollectionResponse,
    summary="Create a collection",
)
def create_collection(body: CollectionCreate, db: Session = Depends(get_db)) -> dict:
    """Create a new top-level collection with optional extraction instructions and workflow link."""
    slug = slugify(body.slug or body.name)
    if db.scalar(select(Collection).where(Collection.slug == slug)) is not None:
        raise HTTPException(status_code=400, detail=f"Collection slug {slug!r} already exists")
    if body.workflow_id and db.get(ParsingWorkflow, body.workflow_id) is None:
        raise HTTPException(status_code=400, detail="Referenced workflow_id not found")

    col = Collection(
        slug=slug,
        name=body.name.strip(),
        icon=body.icon,
        description=body.description,
        extraction_instructions=body.extraction_instructions,
        workflow_id=body.workflow_id,
        source_resolution_mode=body.source_resolution_mode,
        default_view=body.default_view,
        auto_created=False,
        is_builtin=False,
    )
    db.add(col)
    db.flush()
    return _serialize_collection(db, col)


@router.patch(
    "/collections/{collection_id}",
    response_model=CollectionResponse,
    summary="Update a collection",
)
def update_collection(
    collection_id: str, body: CollectionUpdate, db: Session = Depends(get_db)
) -> dict:
    """Partially update a collection by ID or slug."""
    col = db.scalar(
        select(Collection).where(
            (Collection.id == collection_id) | (Collection.slug == collection_id)
        )
    )
    if col is None:
        raise HTTPException(status_code=404, detail="Collection not found")

    data = body.model_dump(exclude_unset=True)
    if "workflow_id" in data and data["workflow_id"] is not None:
        if db.get(ParsingWorkflow, data["workflow_id"]) is None:
            raise HTTPException(status_code=400, detail="Referenced workflow_id not found")
    for k, v in data.items():
        setattr(col, k, v)
    db.flush()
    return _serialize_collection(db, col)


@router.post(
    "/collections/{collection_id}/merge",
    response_model=CollectionMergeResponse,
    summary="Merge one collection into another",
)
def merge_collection(
    collection_id: str,
    body: CollectionMergeRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Move all items from the source collection into the target collection and delete the source collection."""
    source = db.scalar(
        select(Collection).where(
            (Collection.id == collection_id) | (Collection.slug == collection_id)
        )
    )
    target = db.scalar(
        select(Collection).where(
            (Collection.id == body.target_collection_id)
            | (Collection.slug == body.target_collection_id)
        )
    )
    if source is None or target is None:
        raise HTTPException(status_code=404, detail="Source or target collection not found")
    try:
        moved, merged = _workflow_service.merge_collections(
            db, source_id=source.id, target_id=target.id
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    maybe_sync_auto_vaults(db, request.app.state.settings)
    return {"moved_items": moved, "merged_into_id": merged.id}


_ACTIVE_JOB_STATUSES = ("queued", "fetching", "transcribing", "extracting", "resolving")


@router.post(
    "/collections/{collection_id}/re-extract",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=CollectionReExtractResponse,
    summary="Re-extract all sources in a collection",
)
def re_extract_collection(
    collection_id: str,
    request: Request,
    body: CollectionReExtractRequest | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """Queue one re_extract job per unique source post in a collection (uses current workflow)."""
    col = db.scalar(
        select(Collection).where(
            (Collection.id == collection_id) | (Collection.slug == collection_id)
        )
    )
    if col is None:
        raise HTTPException(status_code=404, detail="Collection not found")

    payload = body or CollectionReExtractRequest()
    source_ids = list(
        db.scalars(
            select(KnowledgeItem.source_post_id)
            .where(
                KnowledgeItem.collection_id == col.id,
                KnowledgeItem.source_post_id.is_not(None),
            )
            .distinct()
        ).all()
    )
    busy_source_ids = set(
        db.scalars(
            select(IngestionJob.source_post_id).where(
                IngestionJob.source_post_id.in_(source_ids),
                IngestionJob.status.in_(_ACTIVE_JOB_STATUSES),
            )
        ).all()
    )

    queue = request.app.state.queue
    queued = 0
    skipped_busy = 0
    for sp_id in source_ids:
        if sp_id in busy_source_ids:
            skipped_busy += 1
            continue
        queue.enqueue_re_extract(
            db,
            source_post_id=sp_id,
            extractor_backend=payload.extractor_backend,
            user_hint=payload.user_hint,
            suggested_collection_id=col.id,
            priority=60,
        )
        queued += 1

    return {
        "collection_id": col.id,
        "collection_slug": col.slug,
        "source_posts": len(source_ids),
        "queued": queued,
        "skipped_already_active": skipped_busy,
    }


@router.get(
    "/tags",
    response_model=list[TagWithCountResponse],
    summary="List tags",
)
def list_tags(
    collection: str | None = Query(default=None, description="Optionally filter tags to a single collection slug or ID."),
    db: Session = Depends(get_db),
) -> list[dict]:
    """List tags ordered by item count descending."""
    col_id: str | None = None
    if collection:
        col = db.scalar(
            select(Collection).where(
                (Collection.slug == collection) | (Collection.id == collection)
            )
        )
        if col is None:
            return []
        col_id = col.id

    stmt = (
        select(
            Tag,
            func.count(knowledge_item_tags.c.knowledge_item_id).label("item_count"),
        )
        .outerjoin(knowledge_item_tags, Tag.id == knowledge_item_tags.c.tag_id)
    )
    if col_id:
        stmt = (
            stmt.outerjoin(
                KnowledgeItem, KnowledgeItem.id == knowledge_item_tags.c.knowledge_item_id
            )
            .where((KnowledgeItem.collection_id == col_id) | (Tag.collection_id == col_id))
        )
    rows = db.execute(stmt.group_by(Tag.id).order_by(func.count(knowledge_item_tags.c.knowledge_item_id).desc(), Tag.name)).all()
    return [
        {
            "id": tag.id,
            "slug": tag.slug,
            "name": tag.name,
            "collection_id": tag.collection_id,
            "color": tag.color,
            "item_count": count,
        }
        for tag, count in rows
    ]
