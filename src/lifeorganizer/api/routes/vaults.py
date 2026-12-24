"""Obsidian vault configuration, browsing, rebuild, and download."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from lifeorganizer.api.deps import get_app_settings, get_db, require_api_auth
from lifeorganizer.api.schemas import (
    VaultNoteContentResponse,
    VaultNotesResponse,
    VaultResponse,
)
from lifeorganizer.config import Settings
from lifeorganizer.db.models import Collection, ObsidianVault, utcnow
from lifeorganizer.vaults.service import (
    VaultError,
    delete_vault_files,
    list_vault_notes,
    read_vault_note,
    rebuild_vault,
    serialize_vault,
    unique_vault_slug,
    zip_vault_bytes,
)
from lifeorganizer.workflows.service import slugify

router = APIRouter(prefix="/api/v1", tags=["vaults"], dependencies=[Depends(require_api_auth)])


class VaultCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    collection_ids: list[str] = Field(default_factory=list)
    tag_slugs: list[str] = Field(default_factory=list)
    include_archived: bool = False
    auto_sync: bool = True


class VaultPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    collection_ids: list[str] | None = None
    tag_slugs: list[str] | None = None
    include_archived: bool | None = None
    auto_sync: bool | None = None


def _get_vault(db: Session, vault_id: str) -> ObsidianVault:
    vault = db.scalar(
        select(ObsidianVault).where((ObsidianVault.id == vault_id) | (ObsidianVault.slug == vault_id))
    )
    if vault is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    return vault


def _validate_collections(db: Session, collection_ids: list[str]) -> list[str]:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in collection_ids:
        value = raw.strip()
        if not value or value in seen:
            continue
        col = db.scalar(
            select(Collection).where((Collection.id == value) | (Collection.slug == value))
        )
        if col is None:
            raise HTTPException(status_code=400, detail=f"Unknown collection: {value}")
        cleaned.append(col.id)
        seen.add(col.id)
    return cleaned


def _normalize_tags(tag_slugs: list[str]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in tag_slugs:
        slug = slugify(raw)
        if slug and slug not in seen:
            out.append(slug)
            seen.add(slug)
    return out


@router.get(
    "/vaults",
    response_model=list[VaultResponse],
    summary="List Obsidian vaults",
)
def list_vaults(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> list[dict]:
    """List all configured Obsidian vaults."""
    vaults = list(db.scalars(select(ObsidianVault).order_by(ObsidianVault.name)).all())
    return [serialize_vault(v, settings) for v in vaults]


@router.post(
    "/vaults",
    status_code=status.HTTP_201_CREATED,
    response_model=VaultResponse,
    summary="Create an Obsidian vault",
)
def create_vault(
    body: VaultCreate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    """Create an Obsidian vault definition and build its markdown files immediately."""
    vault = ObsidianVault(
        slug=unique_vault_slug(db, body.name),
        name=body.name.strip(),
        collection_ids_json=json.dumps(_validate_collections(db, body.collection_ids)),
        tag_slugs_json=json.dumps(_normalize_tags(body.tag_slugs)),
        include_archived=body.include_archived,
        auto_sync=body.auto_sync,
    )
    db.add(vault)
    db.flush()
    try:
        rebuild_vault(db, vault, settings)
    except Exception as exc:  # noqa: BLE001
        vault.last_error = str(exc)
        db.flush()
        raise HTTPException(status_code=500, detail=f"Vault created but rebuild failed: {exc}") from exc
    return serialize_vault(vault, settings)


@router.get(
    "/vaults/{vault_id}",
    response_model=VaultResponse,
    summary="Get an Obsidian vault",
)
def get_vault(
    vault_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    """Retrieve a single Obsidian vault by ID or slug."""
    return serialize_vault(_get_vault(db, vault_id), settings)


@router.patch(
    "/vaults/{vault_id}",
    response_model=VaultResponse,
    summary="Update an Obsidian vault",
)
def update_vault(
    vault_id: str,
    body: VaultPatch,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    """Update vault filters or settings and rebuild its markdown files."""
    vault = _get_vault(db, vault_id)
    data = body.model_dump(exclude_unset=True)
    if "name" in data and data["name"]:
        vault.name = data["name"].strip()
    if "collection_ids" in data and data["collection_ids"] is not None:
        vault.collection_ids_json = json.dumps(_validate_collections(db, data["collection_ids"]))
    if "tag_slugs" in data and data["tag_slugs"] is not None:
        vault.tag_slugs_json = json.dumps(_normalize_tags(data["tag_slugs"]))
    if "include_archived" in data and data["include_archived"] is not None:
        vault.include_archived = data["include_archived"]
    if "auto_sync" in data and data["auto_sync"] is not None:
        vault.auto_sync = data["auto_sync"]
    vault.updated_at = utcnow()
    db.flush()
    rebuild_vault(db, vault, settings)
    return serialize_vault(vault, settings)


@router.delete(
    "/vaults/{vault_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete an Obsidian vault",
)
def delete_vault(
    vault_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> Response:
    """Delete an Obsidian vault record and its generated files on disk."""
    vault = _get_vault(db, vault_id)
    delete_vault_files(vault, settings)
    db.delete(vault)
    db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/vaults/{vault_id}/rebuild",
    response_model=VaultResponse,
    summary="Rebuild an Obsidian vault",
)
def rebuild_vault_endpoint(
    vault_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    """Regenerate all markdown notes and indexes for an Obsidian vault."""
    vault = _get_vault(db, vault_id)
    result = rebuild_vault(db, vault, settings)
    payload = serialize_vault(vault, settings)
    payload.update(result)
    return payload


@router.get(
    "/vaults/{vault_id}/notes",
    response_model=VaultNotesResponse,
    summary="List notes in a vault",
)
def list_notes(
    vault_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    """List generated markdown notes inside an Obsidian vault."""
    vault = _get_vault(db, vault_id)
    return {"items": list_vault_notes(vault, settings), "vault": serialize_vault(vault, settings)}


@router.get(
    "/vaults/{vault_id}/notes/content",
    response_model=VaultNoteContentResponse,
    summary="Read a vault note",
)
def get_note_content(
    vault_id: str,
    path: str = Query(..., min_length=1, description="Relative path of the markdown note inside the vault."),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    """Return the raw markdown content of a specific note in an Obsidian vault."""
    vault = _get_vault(db, vault_id)
    try:
        content = read_vault_note(vault, settings, path)
    except VaultError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"path": path, "content": content}


@router.get(
    "/vaults/{vault_id}/download",
    summary="Download vault as ZIP",
    responses={
        200: {
            "description": "ZIP archive containing the generated Obsidian vault.",
            "content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
def download_vault(
    vault_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> Response:
    """Download the generated Obsidian vault directory as a ZIP archive."""
    vault = _get_vault(db, vault_id)
    if vault.last_synced_at is None:
        rebuild_vault(db, vault, settings)
    try:
        payload = zip_vault_bytes(vault, settings)
    except VaultError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    filename = f"{vault.slug}.zip"
    return Response(
        content=payload,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
