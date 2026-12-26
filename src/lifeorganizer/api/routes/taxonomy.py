"""Collections (top-level categories, instructions, merge) and sub-tags routes."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from lifeorganizer.api.deps import get_db, require_api_auth
from lifeorganizer.api.schemas import (
    CollectionFolderResponse,
    CollectionMergeResponse,
    CollectionReExtractResponse,
    CollectionResponse,
    TagWithCountResponse,
)
from lifeorganizer.db.models import (
    Collection,
    CollectionFolder,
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


class FolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    slug: str | None = None
    icon: str | None = None
    sort_order: int | None = None
    collection_ids: list[str] | None = None


class FolderUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    icon: str | None = None
    sort_order: int | None = None
    collection_ids: list[str] | None = None


class CollectionCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    slug: str | None = None
    icon: str | None = None
    description: str | None = None
    extraction_instructions: str | None = None
    workflow_id: str | None = None
    folder_id: str | None = None
    source_resolution_mode: Literal["code_repo", "explicit_only", "none"] | None = None
    default_view: Literal["table", "gallery"] = "table"
    sort_order: int | None = None


class CollectionUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    icon: str | None = None
    description: str | None = None
    extraction_instructions: str | None = None
    workflow_id: str | None = None
    folder_id: str | None = None
    source_resolution_mode: Literal["code_repo", "explicit_only", "none"] | None = None
    auto_created: bool | None = None
    default_view: Literal["table", "gallery"] | None = None
    sort_order: int | None = None


class CollectionMergeRequest(BaseModel):
    target_collection_id: str


def _serialize_folder(db: Session, folder: CollectionFolder) -> dict:
    col_ids = list(
        db.scalars(select(Collection.id).where(Collection.folder_id == folder.id)).all()
    )
    item_count = 0
    if col_ids:
        item_count = (
            db.scalar(
                select(func.count())
                .select_from(KnowledgeItem)
                .where(KnowledgeItem.collection_id.in_(col_ids))
            )
            or 0
        )
    return {
        "id": folder.id,
        "slug": folder.slug,
        "name": folder.name,
        "icon": folder.icon,
        "sort_order": folder.sort_order,
        "collection_count": len(col_ids),
        "item_count": item_count,
    }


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
    folder_slug = None
    if col.folder_id:
        folder_obj = db.get(CollectionFolder, col.folder_id)
        folder_slug = folder_obj.slug if folder_obj else None
    return {
        "id": col.id,
        "slug": col.slug,
        "name": col.name,
        "icon": col.icon,
        "description": col.description,
        "extraction_instructions": col.extraction_instructions,
        "workflow_id": col.workflow_id,
        "workflow_slug": wf_slug,
        "folder_id": col.folder_id,
        "folder_slug": folder_slug,
        "source_resolution_mode": col.source_resolution_mode,
        "effective_resolution_mode": eff_wf.source_resolution_mode,
        "auto_created": col.auto_created,
        "is_builtin": col.is_builtin,
        "default_view": col.default_view,
        "sort_order": col.sort_order,
        "item_count": item_count,
        "notion_bound": notion_bound,
    }


@router.get(
    "/folders",
    response_model=list[CollectionFolderResponse],
    summary="List sidebar folders",
)
def list_folders(db: Session = Depends(get_db)) -> list[dict]:
    """List all sidebar collection folders ordered by sort_order and name."""
    folders = list(
        db.scalars(
            select(CollectionFolder).order_by(CollectionFolder.sort_order, CollectionFolder.name)
        ).all()
    )
    return [_serialize_folder(db, f) for f in folders]


@router.post(
    "/folders",
    status_code=status.HTTP_201_CREATED,
    response_model=CollectionFolderResponse,
    summary="Create a sidebar folder",
)
def create_folder(body: FolderCreate, db: Session = Depends(get_db)) -> dict:
    """Create a new sidebar folder and optionally assign collections to it."""
    slug = slugify(body.slug or body.name)
    if db.scalar(select(CollectionFolder).where(CollectionFolder.slug == slug)) is not None:
        raise HTTPException(status_code=400, detail=f"Folder slug {slug!r} already exists")

    sort_order = body.sort_order
    if sort_order is None:
        max_order = db.scalar(select(func.max(CollectionFolder.sort_order))) or 0
        sort_order = max_order + 10

    folder = CollectionFolder(
        slug=slug,
        name=body.name.strip(),
        icon=body.icon.strip() if body.icon and body.icon.strip() else None,
        sort_order=sort_order,
    )
    db.add(folder)
    db.flush()

    if body.collection_ids:
        cols = list(
            db.scalars(select(Collection).where(Collection.id.in_(body.collection_ids))).all()
        )
        for col in cols:
            col.folder_id = folder.id
        db.flush()

    return _serialize_folder(db, folder)


@router.patch(
    "/folders/{folder_id}",
    response_model=CollectionFolderResponse,
    summary="Update a sidebar folder",
)
def update_folder(
    folder_id: str, body: FolderUpdate, db: Session = Depends(get_db)
) -> dict:
    """Update a sidebar folder's name, icon, sort order, or member collections."""
    folder = db.scalar(
        select(CollectionFolder).where(
            (CollectionFolder.id == folder_id) | (CollectionFolder.slug == folder_id)
        )
    )
    if folder is None:
        raise HTTPException(status_code=404, detail="Folder not found")

    data = body.model_dump(exclude_unset=True)
    collection_ids = data.pop("collection_ids", None)
    if "name" in data and data["name"] is not None:
        folder.name = data["name"].strip()
    if "icon" in data:
        raw_icon = data["icon"]
        folder.icon = raw_icon.strip() if raw_icon and raw_icon.strip() else None
    if "sort_order" in data and data["sort_order"] is not None:
        folder.sort_order = data["sort_order"]

    if collection_ids is not None:
        target_ids = set(collection_ids)
        # Unassign collections currently in this folder that were removed
        current_cols = list(
            db.scalars(select(Collection).where(Collection.folder_id == folder.id)).all()
        )
        for col in current_cols:
            if col.id not in target_ids:
                col.folder_id = None
        if target_ids:
            new_cols = list(
                db.scalars(select(Collection).where(Collection.id.in_(target_ids))).all()
            )
            for col in new_cols:
                col.folder_id = folder.id

    db.flush()
    return _serialize_folder(db, folder)


@router.delete(
    "/folders/{folder_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a sidebar folder",
)
def delete_folder(folder_id: str, db: Session = Depends(get_db)) -> Response:
    """Delete a sidebar folder and return its collections to the top level (collections and items are kept)."""
    folder = db.scalar(
        select(CollectionFolder).where(
            (CollectionFolder.id == folder_id) | (CollectionFolder.slug == folder_id)
        )
    )
    if folder is None:
        raise HTTPException(status_code=404, detail="Folder not found")

    db.execute(
        update(Collection).where(Collection.folder_id == folder.id).values(folder_id=None)
    )
    db.delete(folder)
    db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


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
    if body.folder_id and db.get(CollectionFolder, body.folder_id) is None:
        raise HTTPException(status_code=400, detail="Referenced folder_id not found")

    sort_order = body.sort_order
    if sort_order is None:
        max_order = db.scalar(select(func.max(Collection.sort_order))) or 0
        sort_order = max_order + 10

    col = Collection(
        slug=slug,
        name=body.name.strip(),
        icon=body.icon,
        description=body.description,
        extraction_instructions=body.extraction_instructions,
        workflow_id=body.workflow_id,
        folder_id=body.folder_id,
        source_resolution_mode=body.source_resolution_mode,
        default_view=body.default_view,
        sort_order=sort_order,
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
    if "folder_id" in data and data["folder_id"] is not None:
        if db.get(CollectionFolder, data["folder_id"]) is None:
            raise HTTPException(status_code=400, detail="Referenced folder_id not found")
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
    folder: str | None = Query(default=None, description="Optionally filter tags to collections inside a folder slug or ID."),
    db: Session = Depends(get_db),
) -> list[dict]:
    """List tags ordered by item count descending."""
    col_ids: list[str] | None = None
    if collection:
        col = db.scalar(
            select(Collection).where(
                (Collection.slug == collection) | (Collection.id == collection)
            )
        )
        if col is None:
            return []
        col_ids = [col.id]
    elif folder:
        folder_obj = db.scalar(
            select(CollectionFolder).where(
                (CollectionFolder.slug == folder) | (CollectionFolder.id == folder)
            )
        )
        if folder_obj is None:
            return []
        col_ids = list(
            db.scalars(select(Collection.id).where(Collection.folder_id == folder_obj.id)).all()
        )
        if not col_ids:
            return []

    item_count_expr = func.count(func.distinct(KnowledgeItem.id))
    stmt = (
        select(
            Tag,
            item_count_expr.label("item_count"),
        )
        .join(knowledge_item_tags, Tag.id == knowledge_item_tags.c.tag_id)
        .join(KnowledgeItem, KnowledgeItem.id == knowledge_item_tags.c.knowledge_item_id)
    )
    if col_ids is not None:
        stmt = stmt.where(KnowledgeItem.collection_id.in_(col_ids))
    rows = db.execute(
        stmt.group_by(Tag.id)
        .having(item_count_expr > 0)
        .order_by(item_count_expr.desc(), Tag.name)
    ).all()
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
