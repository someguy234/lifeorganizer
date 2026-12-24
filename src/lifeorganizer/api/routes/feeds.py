"""Automated feed sources CRUD and manual poll routes."""

from __future__ import annotations

import json
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from lifeorganizer.api.deps import get_db, require_api_auth
from lifeorganizer.api.schemas import FeedPollResponse, FeedSourceResponse
from lifeorganizer.db.models import FeedSource

router = APIRouter(prefix="/api/v1", tags=["feeds"], dependencies=[Depends(require_api_auth)])


class FeedCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    platform: Literal[
        "youtube_playlist", "bluesky_likes", "bluesky_bookmarks", "instagram_saved"
    ]
    config: dict[str, Any] = Field(default_factory=dict)
    default_collection_id: str | None = None
    poll_interval_minutes: int = Field(default=60, ge=5, le=10080)


def _serialize_feed(feed: FeedSource) -> dict:
    return {
        "id": feed.id,
        "name": feed.name,
        "platform": feed.platform,
        "config": json.loads(feed.config_json or "{}"),
        "default_collection_id": feed.default_collection_id,
        "poll_interval_minutes": feed.poll_interval_minutes,
        "enabled": feed.enabled,
        "last_polled_at": feed.last_polled_at.isoformat() if feed.last_polled_at else None,
        "last_error": feed.last_error,
    }


@router.get(
    "/feeds",
    response_model=list[FeedSourceResponse],
    summary="List feed sources",
)
def list_feeds(db: Session = Depends(get_db)) -> list[dict]:
    """List configured automated feed sources ordered newest first."""
    feeds = list(db.scalars(select(FeedSource).order_by(FeedSource.created_at.desc())).all())
    return [_serialize_feed(f) for f in feeds]


@router.post(
    "/feeds",
    status_code=status.HTTP_201_CREATED,
    response_model=FeedSourceResponse,
    summary="Create a feed source",
)
def create_feed(body: FeedCreateRequest, db: Session = Depends(get_db)) -> dict:
    """Create a new automated feed source (YouTube playlist, Bluesky likes/bookmarks, or Instagram saved)."""
    feed = FeedSource(
        name=body.name.strip(),
        platform=body.platform,
        config_json=json.dumps(body.config),
        default_collection_id=body.default_collection_id,
        poll_interval_minutes=body.poll_interval_minutes,
        enabled=True,
    )
    db.add(feed)
    db.flush()
    return _serialize_feed(feed)


@router.post(
    "/feeds/{feed_id}/poll",
    response_model=FeedPollResponse,
    summary="Poll a feed source immediately",
)
async def poll_feed(
    feed_id: str, request: Request, db: Session = Depends(get_db)
) -> dict:
    """Trigger an immediate backfill poll for a feed source and enqueue newly discovered URLs."""
    feed = db.get(FeedSource, feed_id)
    if feed is None:
        raise HTTPException(status_code=404, detail="Feed source not found")
    poller = request.app.state.feed_poller
    try:
        return await poller.poll_feed(db, feed, backfill=True)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete(
    "/feeds/{feed_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a feed source",
)
def delete_feed(feed_id: str, db: Session = Depends(get_db)) -> None:
    """Delete an automated feed source."""
    feed = db.get(FeedSource, feed_id)
    if feed is None:
        raise HTTPException(status_code=404, detail="Feed source not found")
    db.delete(feed)
    db.flush()
