"""LLM-assisted comprehensive search over knowledge items and Obsidian vaults."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from lifeorganizer.api.deps import get_app_settings, get_db, require_api_auth
from lifeorganizer.config import Settings
from lifeorganizer.db.models import ObsidianVault
from lifeorganizer.search.ask import AskSearchError, ask_knowledge

router = APIRouter(prefix="/api/v1", tags=["search"], dependencies=[Depends(require_api_auth)])


class AskSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    vault_id: str | None = None
    collection: str | None = None
    limit: int = Field(default=10, ge=1, le=25)


@router.post("/search/ask")
def ask_search(
    body: AskSearchRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    vault = None
    if body.vault_id:
        vault = db.scalar(
            select(ObsidianVault).where(
                (ObsidianVault.id == body.vault_id) | (ObsidianVault.slug == body.vault_id)
            )
        )
        if vault is None:
            raise HTTPException(status_code=404, detail="Vault not found")
    complete = getattr(request.app.state, "ask_complete", None)
    try:
        return ask_knowledge(
            db,
            settings,
            body.query,
            vault=vault,
            collection=body.collection,
            limit=body.limit,
            complete=complete,
        )
    except AskSearchError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
