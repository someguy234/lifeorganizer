"""Optional Local -> Notion sync binding and trigger routes."""

from __future__ import annotations

import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from lifeorganizer.api.deps import get_app_settings, get_db, require_api_auth
from lifeorganizer.api.schemas import NotionBindingResponse, NotionSyncResponse
from lifeorganizer.config import Settings
from lifeorganizer.db.models import (
    Collection,
    KnowledgeItem,
    NotionSyncBinding,
    NotionSyncState,
    utcnow,
)
from lifeorganizer.sync.notion_client import NotionClient
from lifeorganizer.sync.notion_publisher import DEFAULT_PROPERTY_MAP, NotionPublisher

router = APIRouter(prefix="/api/v1", tags=["notion"], dependencies=[Depends(require_api_auth)])


class NotionBindingUpsert(BaseModel):
    collection_id: str
    notion_database_id: str
    property_map: dict[str, str] | None = None
    sync_mode: Literal["manual", "auto_on_approve", "auto_all"] = "manual"
    enabled: bool = True


class NotionSyncRequest(BaseModel):
    collection_id: str | None = None
    item_ids: list[str] | None = None
    dry_run: bool = False


def _serialize_binding(b: NotionSyncBinding, warnings: list[str] | None = None) -> dict:
    return {
        "id": b.id,
        "collection_id": b.collection_id,
        "notion_database_id": b.notion_database_id,
        "notion_database_name": b.notion_database_name,
        "property_map": json.loads(b.property_map_json or "{}"),
        "sync_mode": b.sync_mode,
        "enabled": b.enabled,
        "schema_warnings": warnings or [],
    }


def _get_publisher(request: Request, settings: Settings) -> NotionPublisher | None:
    if getattr(request.app.state, "notion_publisher", None) is not None:
        return request.app.state.notion_publisher
    if not settings.notion_api_key:
        return None
    return NotionPublisher(NotionClient(api_key=settings.notion_api_key))


@router.get(
    "/notion/bindings",
    response_model=list[NotionBindingResponse],
    summary="List Notion sync bindings",
)
def list_notion_bindings(db: Session = Depends(get_db)) -> list[dict]:
    """List all configured collection-to-Notion database bindings."""
    bindings = list(db.scalars(select(NotionSyncBinding)).all())
    return [_serialize_binding(b) for b in bindings]


@router.post(
    "/notion/bindings",
    response_model=NotionBindingResponse,
    summary="Create or update a Notion sync binding",
)
async def upsert_notion_binding(
    body: NotionBindingUpsert,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    """Bind a collection to a Notion database and validate target schema properties when `NOTION_API_KEY` is configured."""
    col = db.scalar(
        select(Collection).where(
            (Collection.id == body.collection_id) | (Collection.slug == body.collection_id)
        )
    )
    if col is None:
        raise HTTPException(status_code=404, detail="Collection not found")

    pmap = {**DEFAULT_PROPERTY_MAP, **(body.property_map or {})}
    db_name: str | None = None
    warnings: list[str] = []

    publisher = _get_publisher(request, settings)
    if publisher is not None:
        try:
            db_name, warnings, _ = await publisher.validate_database(
                body.notion_database_id, pmap
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Notion schema check failed: {exc}") from exc
    else:
        warnings.append("NOTION_API_KEY is not configured; binding saved without live schema validation.")

    binding = db.scalar(
        select(NotionSyncBinding).where(NotionSyncBinding.collection_id == col.id)
    )
    if binding is None:
        binding = NotionSyncBinding(
            collection_id=col.id,
            notion_database_id=body.notion_database_id,
            notion_database_name=db_name,
            property_map_json=json.dumps(pmap),
            sync_mode=body.sync_mode,
            enabled=body.enabled,
            last_schema_check_at=utcnow() if publisher else None,
        )
        db.add(binding)
    else:
        binding.notion_database_id = body.notion_database_id
        binding.notion_database_name = db_name or binding.notion_database_name
        binding.property_map_json = json.dumps(pmap)
        binding.sync_mode = body.sync_mode
        binding.enabled = body.enabled
        if publisher:
            binding.last_schema_check_at = utcnow()
    db.flush()
    return _serialize_binding(binding, warnings=warnings)


@router.post(
    "/notion/sync",
    response_model=NotionSyncResponse,
    summary="Trigger Notion sync",
)
async def trigger_notion_sync(
    request: Request,
    body: NotionSyncRequest | None = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    """Idempotently sync knowledge items to their bound Notion databases (supports dry-run mode)."""
    payload = body or NotionSyncRequest()
    publisher = _get_publisher(request, settings)
    if publisher is None:
        raise HTTPException(
            status_code=400,
            detail="NOTION_API_KEY is not configured. Local storage works normally without Notion.",
        )

    binding_stmt = select(NotionSyncBinding).where(NotionSyncBinding.enabled.is_(True))
    if payload.collection_id:
        col = db.scalar(
            select(Collection).where(
                (Collection.id == payload.collection_id)
                | (Collection.slug == payload.collection_id)
            )
        )
        if col is None:
            raise HTTPException(status_code=404, detail="Collection not found")
        binding_stmt = binding_stmt.where(NotionSyncBinding.collection_id == col.id)

    bindings = list(db.scalars(binding_stmt).all())
    created = updated = skipped = failed = 0
    errors: list[dict[str, str]] = []

    for binding in bindings:
        present_props: set[str] | None = None
        if not payload.dry_run:
            try:
                _, _, present_props = await publisher.validate_database(
                    binding.notion_database_id, json.loads(binding.property_map_json or "{}")
                )
            except Exception as exc:
                errors.append({"item_id": binding.collection_id, "message": str(exc)})
                failed += 1
                continue

        item_stmt = (
            select(KnowledgeItem)
            .options(selectinload(KnowledgeItem.tags), selectinload(KnowledgeItem.source_post))
            .where(KnowledgeItem.collection_id == binding.collection_id)
        )
        if payload.item_ids:
            item_stmt = item_stmt.where(KnowledgeItem.id.in_(payload.item_ids))
        items = list(db.scalars(item_stmt).all())

        for item in items:
            state = db.scalar(
                select(NotionSyncState).where(
                    NotionSyncState.knowledge_item_id == item.id,
                    NotionSyncState.binding_id == binding.id,
                )
            )
            outcome = await publisher.sync_item(
                db,
                item,
                binding,
                state,
                present_props=present_props,
                dry_run=payload.dry_run,
            )
            if outcome.action == "created":
                created += 1
            elif outcome.action == "updated":
                updated += 1
            elif outcome.action == "skipped":
                skipped += 1
            else:
                failed += 1
                errors.append({"item_id": item.id, "message": outcome.error or "Unknown error"})

    return {
        "created": created,
        "updated": updated,
        "skipped": skipped,
        "failed": failed,
        "errors": errors,
    }
