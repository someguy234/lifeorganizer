"""KnowledgeItem search (FTS5 + faceted sub-tags/themes), detail, inline PATCH, and DELETE."""

from __future__ import annotations

import json
from typing import Literal
from urllib.parse import urlparse

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from lifeorganizer.api.deps import get_db, require_api_auth
from lifeorganizer.api.schemas import (
    ExtractionEvaluationResponse,
    KnowledgeItemDetailResponse,
    KnowledgeItemListResponse,
    KnowledgeItemUpdateResponse,
)
from lifeorganizer.db.fts import delete_item_fts, search_fts_ids, upsert_item_fts
from lifeorganizer.db.models import (
    Collection,
    CollectionFolder,
    ExtractionEvaluation,
    IngestionJob,
    KnowledgeItem,
    SourcePost,
    Tag,
    knowledge_item_tags,
)
from lifeorganizer.db.tags import prune_unused_tags
from lifeorganizer.extraction.evaluator import run_evaluation
from lifeorganizer.recipes import RecipeData, format_recipe_markdown, parse_recipe_json
from lifeorganizer.vaults.service import maybe_sync_auto_vaults
from lifeorganizer.workflows.service import slugify

router = APIRouter(prefix="/api/v1", tags=["items"], dependencies=[Depends(require_api_auth)])

TAG_PALETTE = ["blue", "green", "purple", "orange", "pink", "yellow", "brown", "red", "gray"]


class KnowledgeItemPatch(BaseModel):
    title: str | None = None
    topic: str | None = None
    collection_id: str | None = None
    item_type: str | None = None
    summary_what: str | None = None
    summary_good_for: str | None = None
    themes: list[str] | None = None
    details_markdown: str | None = None
    recipe: RecipeData | None = None
    source_url: str | None = None
    source_url_confidence: Literal["verified", "likely", "ambiguous", "none"] | None = None
    review_status: Literal["pending_review", "needs_review", "approved", "archived"] | None = None
    is_favorite: bool | None = None
    user_notes: str | None = None
    tags: list[str] | None = None


def _infer_review_reason(
    item: KnowledgeItem,
    *,
    parsed_recipe: RecipeData | None,
    candidate_urls: list[dict],
) -> str | None:
    if item.review_status != "needs_review":
        return None
    if item.review_reason and item.review_reason.strip():
        return item.review_reason.strip()
    col = item.collection
    col_slug = col.slug if col else ""
    if item.source_url_confidence == "ambiguous":
        if candidate_urls:
            return (
                f"Source URL is ambiguous — pick from {len(candidate_urls)} candidate URL(s) "
                "or verify the link."
            )
        return "Source URL is ambiguous or failed reachability check — verify the link."
    if item.item_type in ("coding_library", "tech_utility") and not item.source_url:
        return "No verified GitHub repository or official homepage URL was found."
    if (
        item.item_type in ("recipe", "cocktail") or col_slug in ("recipes", "cocktails")
    ) and (parsed_recipe is None or not parsed_recipe.ingredients):
        return "No structured ingredients were extracted — check the source or add ingredients."
    if col is not None and col.auto_created:
        return f"Assigned to newly auto-created collection '{col.name}' — confirm or move category."
    if not item.source_url:
        return (
            "No external Source URL was stored (optional if the original post itself is the "
            "source — click Approve if everything looks good)."
        )
    return "Source URL verification returned a warning — check the Source URL and approve."


def _serialize_item(item: KnowledgeItem, *, include_detail: bool = False) -> dict:
    src = item.source_post
    col = item.collection
    sync_state = item.notion_sync_states[0] if item.notion_sync_states else None
    parsed_recipe = parse_recipe_json(item.recipe_json)
    candidate_urls = json.loads(item.candidate_urls_json or "[]")
    data = {
        "id": item.id,
        "source_post_id": item.source_post_id,
        "collection_id": item.collection_id,
        "collection_slug": col.slug if col else "",
        "title": item.title,
        "topic": item.topic,
        "item_type": item.item_type,
        "summary_what": item.summary_what,
        "summary_good_for": item.summary_good_for,
        "themes": json.loads(item.themes_json or "[]"),
        "details_markdown": item.details_markdown,
        "recipe": parsed_recipe.model_dump() if parsed_recipe is not None else None,
        "source_url": item.source_url,
        "source_url_confidence": item.source_url_confidence,
        "candidate_urls": candidate_urls,
        "original_post_url": src.canonical_url if src else "",
        "source_title": src.title if src else None,
        "platform": src.platform if src else "web",
        "author_handle": src.author_handle if src else None,
        "thumbnail_url": item.thumbnail_url or (src.thumbnail_url if src else None),
        "provenance_timestamp_sec": item.provenance_timestamp_sec,
        "review_status": item.review_status,
        "review_reason": _infer_review_reason(
            item, parsed_recipe=parsed_recipe, candidate_urls=candidate_urls
        ),
        "extractor_model": item.extractor_model,
        "is_favorite": bool(item.is_favorite),
        "user_notes": item.user_notes,
        "tags": [
            {
                "id": t.id,
                "slug": t.slug,
                "name": t.name,
                "collection_id": t.collection_id,
                "color": t.color,
            }
            for t in (item.tags or [])
        ],
        "notion_sync_status": sync_state.sync_status if sync_state else None,
        "item_date": item.item_date.isoformat() if item.item_date else None,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "updated_at": item.updated_at.isoformat() if item.updated_at else None,
    }
    if include_detail:
        data.update(
            {
                "provenance_quote": item.provenance_quote,
                "source_url_metadata": (
                    json.loads(item.source_url_metadata_json)
                    if item.source_url_metadata_json
                    else None
                ),
                "notion_page_url": sync_state.notion_page_url if sync_state else None,
                "source_caption": src.caption_text if src else None,
            }
        )
    return data


@router.get(
    "/items",
    response_model=KnowledgeItemListResponse,
    summary="Search and list knowledge items",
)
def list_items(
    collection: str | None = Query(default=None, description="Filter by collection slug or ID."),
    folder: str | None = Query(default=None, description="Filter by folder slug or ID (includes all collections in that folder)."),
    tags: str | None = Query(default=None, description="Comma-separated tag names or slugs."),
    tag_mode: Literal["and", "or"] = Query(default="and", description="Combine multiple tags with AND or OR."),
    theme: str | None = Query(default=None, description="Filter by substring match on item themes."),
    q: str | None = Query(default=None, description="Full-text search (FTS5) query across titles, summaries, and details."),
    platform: str | None = Query(default=None, description="Filter by source platform."),
    review_status: str | None = Query(default=None, description="Filter by review status (pending_review, needs_review, approved, archived)."),
    favorite: bool | None = Query(default=None, description="Filter by favorite status (true or false)."),
    sort: Literal["date_desc", "date_asc", "updated_desc", "relevance"] = Query(
        default="date_desc"
    ),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict:
    """List knowledge items with optional FTS5 keyword search, faceted filtering, and sorting."""
    stmt = select(KnowledgeItem).options(
        selectinload(KnowledgeItem.tags),
        selectinload(KnowledgeItem.source_post),
        selectinload(KnowledgeItem.collection),
        selectinload(KnowledgeItem.notion_sync_states),
    )

    if collection:
        col = db.scalar(
            select(Collection).where(
                (Collection.slug == collection) | (Collection.id == collection)
            )
        )
        if col is None:
            return {"items": [], "total": 0}
        stmt = stmt.where(KnowledgeItem.collection_id == col.id)
    elif folder:
        folder_obj = db.scalar(
            select(CollectionFolder).where(
                (CollectionFolder.slug == folder) | (CollectionFolder.id == folder)
            )
        )
        if folder_obj is None:
            return {"items": [], "total": 0}
        folder_col_ids = list(
            db.scalars(select(Collection.id).where(Collection.folder_id == folder_obj.id)).all()
        )
        if not folder_col_ids:
            return {"items": [], "total": 0}
        stmt = stmt.where(KnowledgeItem.collection_id.in_(folder_col_ids))

    if platform:
        stmt = stmt.join(SourcePost, KnowledgeItem.source_post_id == SourcePost.id).where(
            SourcePost.platform == platform
        )

    if review_status:
        stmt = stmt.where(KnowledgeItem.review_status == review_status)

    if favorite is not None:
        stmt = stmt.where(KnowledgeItem.is_favorite.is_(favorite))

    if theme:
        stmt = stmt.where(func.lower(KnowledgeItem.themes_json).contains(theme.strip().lower()))

    if tags:
        tag_slugs = [slugify(t) for t in tags.split(",") if t.strip()]
        if tag_slugs:
            if tag_mode == "or":
                subq = (
                    select(knowledge_item_tags.c.knowledge_item_id)
                    .join(Tag, Tag.id == knowledge_item_tags.c.tag_id)
                    .where(Tag.slug.in_(tag_slugs))
                )
                stmt = stmt.where(KnowledgeItem.id.in_(subq))
            else:
                for tslug in tag_slugs:
                    subq = (
                        select(knowledge_item_tags.c.knowledge_item_id)
                        .join(Tag, Tag.id == knowledge_item_tags.c.tag_id)
                        .where(Tag.slug == tslug)
                    )
                    stmt = stmt.where(KnowledgeItem.id.in_(subq))

    fts_rank: dict[str, int] = {}
    if q and q.strip():
        matched_ids = search_fts_ids(db, q)
        if not matched_ids:
            return {"items": [], "total": 0}
        fts_rank = {item_id: idx for idx, item_id in enumerate(matched_ids)}
        stmt = stmt.where(KnowledgeItem.id.in_(matched_ids))

    all_matching = list(db.scalars(stmt).all())
    total = len(all_matching)

    if sort == "relevance" and fts_rank:
        all_matching.sort(key=lambda it: (fts_rank.get(it.id, 10**9), it.id))
    elif sort == "date_asc":
        all_matching.sort(key=lambda it: (it.item_date, it.id))
    elif sort == "updated_desc":
        all_matching.sort(key=lambda it: (it.updated_at, it.id), reverse=True)
    else:
        all_matching.sort(key=lambda it: (it.item_date, it.id), reverse=True)

    page = all_matching[offset : offset + limit]
    return {"items": [_serialize_item(it) for it in page], "total": total}


@router.get(
    "/items/{item_id}",
    response_model=KnowledgeItemDetailResponse,
    summary="Get knowledge item details",
)
def get_item(item_id: str, db: Session = Depends(get_db)) -> dict:
    """Return full details for a single knowledge item including provenance quote, source caption, and URL metadata."""
    item = db.scalar(
        select(KnowledgeItem)
        .options(
            selectinload(KnowledgeItem.tags),
            selectinload(KnowledgeItem.source_post),
            selectinload(KnowledgeItem.collection),
            selectinload(KnowledgeItem.notion_sync_states),
        )
        .where(KnowledgeItem.id == item_id)
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Knowledge item not found")
    return _serialize_item(item, include_detail=True)


def _snapshot_eval_fields(item: KnowledgeItem) -> dict[str, object]:
    parsed_recipe = parse_recipe_json(item.recipe_json)
    return {
        "title": item.title,
        "source_url": item.source_url,
        "collection_id": item.collection_id,
        "summary_what": item.summary_what,
        "summary_good_for": item.summary_good_for,
        "details_markdown": item.details_markdown,
        "recipe": parsed_recipe.model_dump() if parsed_recipe is not None else None,
        "themes": json.loads(item.themes_json or "[]"),
        "tags": sorted(t.name for t in item.tags),
    }


def _serialize_evaluation(ev: ExtractionEvaluation) -> dict:
    return {
        "id": ev.id,
        "knowledge_item_id": ev.knowledge_item_id,
        "knowledge_item_title": ev.knowledge_item.title if ev.knowledge_item else None,
        "source_post_id": ev.source_post_id,
        "ingestion_job_id": ev.ingestion_job_id,
        "status": ev.status,
        "changes": json.loads(ev.changes_json or "{}"),
        "root_cause_category": ev.root_cause_category,
        "summary": ev.summary,
        "diagnosis_markdown": ev.diagnosis_markdown,
        "suggested_prompt_fix": ev.suggested_prompt_fix,
        "suggested_tool_fix": ev.suggested_tool_fix,
        "evidence": json.loads(ev.evidence_json or "[]"),
        "error_message": ev.error_message,
        "created_at": ev.created_at.isoformat(),
        "completed_at": ev.completed_at.isoformat() if ev.completed_at else None,
    }


@router.patch(
    "/items/{item_id}",
    response_model=KnowledgeItemUpdateResponse,
    response_model_exclude_unset=True,
    summary="Update a knowledge item",
)
def update_item(
    item_id: str,
    body: KnowledgeItemPatch,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
) -> KnowledgeItemUpdateResponse:
    """Partially update a knowledge item, refresh FTS5 and auto-synced vaults, and trigger an evaluation when editing a `needs_review` item."""
    item = db.scalar(
        select(KnowledgeItem)
        .options(
            selectinload(KnowledgeItem.tags),
            selectinload(KnowledgeItem.source_post),
            selectinload(KnowledgeItem.collection),
            selectinload(KnowledgeItem.notion_sync_states),
        )
        .where(KnowledgeItem.id == item_id)
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Knowledge item not found")

    was_needs_review = item.review_status == "needs_review"
    before_fields = _snapshot_eval_fields(item)
    previous_collection_id = item.collection_id

    patch_data = body.model_dump(exclude_unset=True)

    if "title" in patch_data and patch_data["title"] is not None:
        cleaned = patch_data["title"].strip()
        if not cleaned or len(cleaned) > 200:
            raise HTTPException(status_code=400, detail="title must be 1..200 characters")
        item.title = cleaned

    if "source_url" in patch_data:
        raw_url = patch_data["source_url"]
        if raw_url:
            parsed = urlparse(raw_url.strip())
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                raise HTTPException(
                    status_code=400, detail="source_url must be a valid http:// or https:// URL"
                )
            item.source_url = raw_url.strip()
        else:
            item.source_url = None

    if "collection_id" in patch_data and patch_data["collection_id"]:
        col = db.get(Collection, patch_data["collection_id"])
        if col is None:
            raise HTTPException(status_code=400, detail="Target collection not found")
        item.collection_id = col.id

    for simple_field in (
        "topic",
        "item_type",
        "summary_what",
        "summary_good_for",
        "details_markdown",
        "source_url_confidence",
        "review_status",
        "is_favorite",
        "user_notes",
    ):
        if simple_field in patch_data:
            setattr(item, simple_field, patch_data[simple_field])

    if patch_data.get("review_status") in ("approved", "archived"):
        item.review_reason = None

    if "themes" in patch_data and patch_data["themes"] is not None:
        item.themes_json = json.dumps([t.strip() for t in patch_data["themes"] if t.strip()])

    if "recipe" in patch_data:
        raw_recipe = patch_data["recipe"]
        if raw_recipe is None:
            item.recipe_json = None
        else:
            validated_recipe = RecipeData.model_validate(raw_recipe)
            item.recipe_json = validated_recipe.model_dump_json()
            if "details_markdown" not in patch_data:
                item.details_markdown = format_recipe_markdown(validated_recipe)

    removed_tag_ids: list[str] = []
    if "tags" in patch_data and patch_data["tags"] is not None:
        previous_tag_ids = {t.id for t in item.tags}
        new_tags: list[Tag] = []
        seen: set[str] = set()
        for raw_tag in patch_data["tags"]:
            t_slug = slugify(raw_tag)
            if not t_slug or t_slug in seen:
                continue
            seen.add(t_slug)
            tag_obj = db.scalar(select(Tag).where(Tag.slug == t_slug))
            if tag_obj is None:
                color = TAG_PALETTE[sum(ord(c) for c in t_slug) % len(TAG_PALETTE)]
                tag_obj = Tag(
                    slug=t_slug,
                    name=raw_tag.strip()[:80],
                    collection_id=item.collection_id,
                    color=color,
                )
                db.add(tag_obj)
                db.flush()
            new_tags.append(tag_obj)
        item.tags = new_tags
        removed_tag_ids = list(previous_tag_ids - {t.id for t in new_tags})

    # Mark any existing Notion sync states dirty so next sync updates them in place
    for state in item.notion_sync_states:
        if state.sync_status == "synced":
            state.sync_status = "dirty"

    db.flush()
    if removed_tag_ids:
        prune_unused_tags(db, removed_tag_ids)
    db.refresh(item)
    upsert_item_fts(db, item)
    maybe_sync_auto_vaults(
        db,
        request.app.state.settings,
        collection_ids={previous_collection_id, item.collection_id},
    )

    after_fields = _snapshot_eval_fields(item)
    changes = {
        k: {"before": before_fields[k], "after": after_fields[k]}
        for k in before_fields
        if before_fields[k] != after_fields[k]
    }
    evaluation_id: str | None = None
    if was_needs_review and changes:
        latest_job = (
            db.scalar(
                select(IngestionJob)
                .where(IngestionJob.source_post_id == item.source_post_id)
                .order_by(IngestionJob.created_at.desc())
                .limit(1)
            )
            if item.source_post_id
            else None
        )
        ev = ExtractionEvaluation(
            knowledge_item_id=item.id,
            source_post_id=item.source_post_id,
            ingestion_job_id=latest_job.id if latest_job else None,
            status="running",
            changes_json=json.dumps(changes),
        )
        db.add(ev)
        db.commit()
        evaluation_id = ev.id
        background_tasks.add_task(
            run_evaluation,
            eval_id=ev.id,
            session_factory=request.app.state.session_factory,
            settings=request.app.state.settings,
        )

    payload = _serialize_item(item)
    if evaluation_id:
        payload["triggered_evaluation_id"] = evaluation_id
    return KnowledgeItemUpdateResponse(**payload)


@router.get(
    "/evaluations",
    response_model=list[ExtractionEvaluationResponse],
    summary="List extraction evaluations",
)
def list_evaluations(
    knowledge_item_id: str | None = Query(default=None),
    category: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> list[dict]:
    """List diagnostic extraction evaluations ordered newest first."""
    stmt = (
        select(ExtractionEvaluation)
        .options(selectinload(ExtractionEvaluation.knowledge_item))
        .order_by(ExtractionEvaluation.created_at.desc())
        .limit(limit)
    )
    if knowledge_item_id:
        stmt = stmt.where(ExtractionEvaluation.knowledge_item_id == knowledge_item_id)
    if category:
        stmt = stmt.where(ExtractionEvaluation.root_cause_category == category)
    rows = list(db.scalars(stmt).all())
    return [_serialize_evaluation(r) for r in rows]


@router.post(
    "/items/{item_id}/evaluate",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ExtractionEvaluationResponse,
    summary="Trigger extraction evaluation",
)
def trigger_item_evaluation(
    item_id: str,
    background_tasks: BackgroundTasks,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Manually trigger an asynchronous diagnostic evaluation for a knowledge item's extraction run."""
    item = db.scalar(
        select(KnowledgeItem)
        .options(selectinload(KnowledgeItem.tags))
        .where(KnowledgeItem.id == item_id)
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Knowledge item not found")
    latest_job = (
        db.scalar(
            select(IngestionJob)
            .where(IngestionJob.source_post_id == item.source_post_id)
            .order_by(IngestionJob.created_at.desc())
            .limit(1)
        )
        if item.source_post_id
        else None
    )
    ev = ExtractionEvaluation(
        knowledge_item_id=item.id,
        source_post_id=item.source_post_id,
        ingestion_job_id=latest_job.id if latest_job else None,
        status="running",
        changes_json=json.dumps({"manual_evaluation": {"before": None, "after": _snapshot_eval_fields(item)}}),
    )
    db.add(ev)
    db.commit()
    background_tasks.add_task(
        run_evaluation,
        eval_id=ev.id,
        session_factory=request.app.state.session_factory,
        settings=request.app.state.settings,
    )
    return _serialize_evaluation(ev)


@router.delete(
    "/evaluations/{eval_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an extraction evaluation",
)
def delete_evaluation(eval_id: str, db: Session = Depends(get_db)) -> Response:
    """Delete an extraction evaluation record."""
    ev = db.get(ExtractionEvaluation, eval_id)
    if ev is None:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    db.delete(ev)
    db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a knowledge item",
)
def delete_item(
    item_id: str,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    """Delete a knowledge item from SQLite, prune any now-unused tags, remove it from FTS5, and sync affected auto-synced vaults."""
    item = db.scalar(
        select(KnowledgeItem)
        .options(selectinload(KnowledgeItem.tags))
        .where(KnowledgeItem.id == item_id)
    )
    if item is None:
        raise HTTPException(status_code=404, detail="Knowledge item not found")
    collection_id = item.collection_id
    candidate_tag_ids = [t.id for t in item.tags]
    delete_item_fts(db, item.id)
    db.delete(item)
    db.flush()
    prune_unused_tags(db, candidate_tag_ids)
    maybe_sync_auto_vaults(
        db,
        request.app.state.settings,
        collection_ids={collection_id} if collection_id else None,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)
