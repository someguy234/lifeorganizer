"""LLM-assisted comprehensive search over knowledge items and Obsidian vaults."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from lifeorganizer.api.deps import get_app_settings, get_db, require_api_auth
from lifeorganizer.api.schemas import AskSearchResponse
from lifeorganizer.config import Settings
from lifeorganizer.db.models import ObsidianVault
from lifeorganizer.search.ask import AskSearchError, ask_knowledge_async, ask_knowledge_stream

router = APIRouter(prefix="/api/v1", tags=["search"], dependencies=[Depends(require_api_auth)])


class AskChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=8000)


class AskSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    vault_id: str | None = None
    collection: str | None = None
    limit: int = Field(default=10, ge=1, le=25)
    history: list[AskChatTurn] = Field(default_factory=list, max_length=20)


def _resolve_vault(db: Session, vault_id: str | None) -> ObsidianVault | None:
    if not vault_id:
        return None
    vault = db.scalar(
        select(ObsidianVault).where(
            (ObsidianVault.id == vault_id) | (ObsidianVault.slug == vault_id)
        )
    )
    if vault is None:
        raise HTTPException(status_code=404, detail="Vault not found")
    return vault


def _sse_frame(event_type: str, payload: dict) -> str:
    return f"event: {event_type}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post(
    "/search/ask",
    response_model=AskSearchResponse,
    summary="Ask a question across saved knowledge",
)
async def ask_search(
    body: AskSearchRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    """Run agentic LLM-assisted Q&A (with automatic retrieval fallback) across all items, a collection, or an Obsidian vault."""
    vault = _resolve_vault(db, body.vault_id)
    complete = getattr(request.app.state, "ask_complete", None)
    agent_model = getattr(request.app.state, "ask_model_override", None)
    try:
        return await ask_knowledge_async(
            db,
            settings,
            body.query,
            vault=vault,
            collection=body.collection,
            limit=body.limit,
            complete=complete,
            agent_model=agent_model,
            history=[turn.model_dump() for turn in body.history],
        )
    except AskSearchError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post(
    "/search/ask/stream",
    summary="Stream live search steps and answer tokens for an Ask question (SSE)",
)
async def ask_search_stream(
    body: AskSearchRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> StreamingResponse:
    """Stream Server-Sent Events (`start`, `status`, `step`, `delta`, `reset_answer`, `done`, `error`) while answering."""
    if not body.query.strip():
        raise HTTPException(status_code=400, detail="Query is required")
    vault = _resolve_vault(db, body.vault_id)
    vault_id_resolved = vault.id if vault else None
    complete = getattr(request.app.state, "ask_complete", None)
    agent_model = getattr(request.app.state, "ask_model_override", None)
    history_payload = [turn.model_dump() for turn in body.history]
    session_factory = request.app.state.session_factory

    async def _event_generator() -> AsyncIterator[str]:
        with session_factory() as stream_db:
            stream_vault = (
                stream_db.get(ObsidianVault, vault_id_resolved) if vault_id_resolved else None
            )
            try:
                async for event in ask_knowledge_stream(
                    stream_db,
                    settings,
                    body.query,
                    vault=stream_vault,
                    collection=body.collection,
                    limit=body.limit,
                    complete=complete,
                    agent_model=agent_model,
                    history=history_payload,
                ):
                    event_type = str(event.get("type") or "message")
                    yield _sse_frame(event_type, event)
            except AskSearchError as exc:
                yield _sse_frame("error", {"type": "error", "detail": str(exc)})
            except Exception as exc:  # noqa: BLE001
                yield _sse_frame("error", {"type": "error", "detail": str(exc)})

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
