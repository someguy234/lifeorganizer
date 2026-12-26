"""Deduplicate KnowledgeItems that resolve to the same canonical library/source URL."""

from __future__ import annotations

from collections import defaultdict
from urllib.parse import urlparse

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from lifeorganizer.db.fts import delete_item_fts
from lifeorganizer.db.models import KnowledgeItem, NotionSyncState
from lifeorganizer.db.tags import prune_unused_tags
from lifeorganizer.resolution.http_safe import clean_url

_REVIEW_RANK = {
    "approved": 3,
    "pending_review": 2,
    "needs_review": 1,
    "archived": 0,
}
_CONFIDENCE_RANK = {
    "verified": 3,
    "likely": 2,
    "ambiguous": 1,
    "none": 0,
}


def library_url_key(url: str | None) -> str | None:
    """Stable identity key for a library/project source URL (case-insensitive, GitHub-normalized)."""
    if not url or not str(url).strip():
        return None
    try:
        cleaned = clean_url(str(url).strip())
    except Exception:
        cleaned = str(url).strip().rstrip("/")
    parsed = urlparse(cleaned)
    if not parsed.scheme or not parsed.hostname:
        return None
    host = parsed.hostname.lower()
    if host.startswith("www."):
        host = host[4:]
    path = (parsed.path or "").rstrip("/")
    if host == "github.com":
        parts = [p for p in path.split("/") if p]
        if len(parts) >= 2:
            owner, repo = parts[0].lower(), parts[1].lower()
            if repo.endswith(".git"):
                repo = repo[:-4]
            return f"https://github.com/{owner}/{repo}"
    query = f"?{parsed.query}" if parsed.query else ""
    return f"{parsed.scheme}://{host}{path}{query}".lower()


def _keeper_score(item: KnowledgeItem) -> tuple:
    """Higher score wins when choosing which duplicate to keep."""
    return (
        1 if item.user_notes else 0,
        _REVIEW_RANK.get(item.review_status, 0),
        _CONFIDENCE_RANK.get(item.source_url_confidence, 0),
        1 if item.source_url else 0,
        -(item.created_at.timestamp() if item.created_at else 0),  # older preferred
    )


def find_existing_by_library_url(
    session: Session,
    url: str | None,
    *,
    exclude_ids: set[str] | None = None,
) -> KnowledgeItem | None:
    """Return an existing KnowledgeItem with the same library URL key, if any."""
    key = library_url_key(url)
    if not key:
        return None
    exclude = exclude_ids or set()
    candidates = session.scalars(
        select(KnowledgeItem).where(
            KnowledgeItem.source_url.is_not(None),
            KnowledgeItem.source_url != "",
        )
    ).all()
    for item in candidates:
        if item.id in exclude:
            continue
        if library_url_key(item.source_url) == key:
            return item
    return None


def dedupe_knowledge_items_by_source_url(session: Session) -> dict[str, int]:
    """Merge existing KnowledgeItems that share the same library URL key.

    Keeps the best item in each duplicate group (notes/approved/verified/oldest)
    and deletes the rest (including FTS rows and Notion sync states).
    """
    items = list(
        session.scalars(
            select(KnowledgeItem).options(
                selectinload(KnowledgeItem.notion_sync_states),
                selectinload(KnowledgeItem.tags),
            )
        ).all()
    )
    groups: dict[str, list[KnowledgeItem]] = defaultdict(list)
    for item in items:
        key = library_url_key(item.source_url)
        if key:
            groups[key].append(item)

    deleted = 0
    groups_merged = 0
    removed_tag_ids: set[str] = set()
    for key, group in groups.items():
        if len(group) < 2:
            continue
        groups_merged += 1
        keeper = max(group, key=_keeper_score)
        for dup in group:
            if dup.id == keeper.id:
                continue
            removed_tag_ids.update(t.id for t in (dup.tags or []))
            # Prefer keeping a Notion-synced page mapping on the survivor
            for st in list(dup.notion_sync_states):
                existing = session.scalar(
                    select(NotionSyncState).where(
                        NotionSyncState.knowledge_item_id == keeper.id,
                        NotionSyncState.binding_id == st.binding_id,
                    )
                )
                if existing is None:
                    st.knowledge_item_id = keeper.id
                else:
                    session.delete(st)
            delete_item_fts(session, dup.id)
            session.delete(dup)
            deleted += 1

    if deleted:
        session.flush()
        if removed_tag_ids:
            prune_unused_tags(session, removed_tag_ids)
    return {"groups_merged": groups_merged, "items_deleted": deleted}
