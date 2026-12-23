"""Idempotent Local -> Notion publisher with schema validation, rich blocks, and SHA-256 hashing."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy.orm import Session

from lifeorganizer.db.models import KnowledgeItem, NotionSyncBinding, NotionSyncState, utcnow
from lifeorganizer.sync.notion_client import NotionClient

DEFAULT_PROPERTY_MAP = {
    "title": "Name",
    "tags": "Tags",
    "date": "Date",
    "url": "URL",
    "topic": "Topic",
    "themes": "Themes",
    "original_post_url": "Original Post",
    "summary": "Summary",
    "item_type": "Item Type",
    "confidence": "Confidence",
}


class NotionSyncOutcome(BaseModel):
    item_id: str
    action: Literal["created", "updated", "skipped", "failed"]
    notion_page_id: str | None = None
    notion_page_url: str | None = None
    content_hash: str
    error: str | None = None


def compute_item_sync_hash(item: KnowledgeItem) -> str:
    payload = {
        "title": item.title,
        "topic": item.topic,
        "item_type": item.item_type,
        "summary_what": item.summary_what,
        "summary_good_for": item.summary_good_for,
        "themes": sorted(json.loads(item.themes_json or "[]")),
        "details_markdown": item.details_markdown,
        "source_url": item.source_url,
        "source_url_confidence": item.source_url_confidence,
        "original_post_url": item.source_post.canonical_url if item.source_post else None,
        "user_notes": item.user_notes,
        "tags": sorted(t.name for t in (item.tags or [])),
        "item_date": item.item_date.date().isoformat() if item.item_date else None,
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _rich_text(text: str) -> list[dict[str, Any]]:
    return [{"type": "text", "text": {"content": text[:1900]}}]


def _paragraph(text: str) -> dict[str, Any]:
    return {"object": "block", "type": "paragraph", "paragraph": {"rich_text": _rich_text(text)}}


def _heading(text: str) -> dict[str, Any]:
    return {"object": "block", "type": "heading_3", "heading_3": {"rich_text": _rich_text(text)}}


class NotionPublisher:
    def __init__(self, client: NotionClient) -> None:
        self.client = client

    async def validate_database(
        self, database_id: str, property_map: dict[str, str] | None = None
    ) -> tuple[str | None, list[str], set[str]]:
        """Validate remote Notion database schema. Returns (db_title, warnings, present_prop_names)."""
        db = await self.client.get_database(database_id)
        title_parts = db.get("title") or []
        db_name = "".join(p.get("plain_text", "") for p in title_parts).strip() or None
        props = db.get("properties") or {}
        present = set(props.keys())

        effective_map = {**DEFAULT_PROPERTY_MAP, **(property_map or {})}
        title_prop = effective_map["title"]
        if title_prop not in props or props[title_prop].get("type") != "title":
            raise ValueError(
                f"Target Notion database is missing required title property {title_prop!r}"
            )

        warnings: list[str] = []
        for logical, prop_name in effective_map.items():
            if logical == "title":
                continue
            if prop_name not in props:
                warnings.append(
                    f"Optional property {prop_name!r} (for {logical}) not in Notion DB; written to page body instead."
                )
        return db_name, warnings, present

    def build_properties(
        self,
        item: KnowledgeItem,
        property_map: dict[str, str],
        present_props: set[str] | None = None,
    ) -> dict[str, Any]:
        pmap = {**DEFAULT_PROPERTY_MAP, **property_map}
        props: dict[str, Any] = {}

        def _can_set(name: str) -> bool:
            return present_props is None or name in present_props

        # Required title
        props[pmap["title"]] = {"title": _rich_text(item.title)}

        if _can_set(pmap["tags"]):
            props[pmap["tags"]] = {
                "multi_select": [{"name": t.name[:95]} for t in (item.tags or [])]
            }
        if _can_set(pmap["date"]) and item.item_date:
            props[pmap["date"]] = {"date": {"start": item.item_date.date().isoformat()}}

        post_http_url = (
            item.source_post.canonical_url
            if (
                item.source_post
                and item.source_post.canonical_url
                and item.source_post.canonical_url.startswith(("http://", "https://"))
            )
            else None
        )
        primary_url = item.source_url or post_http_url
        if _can_set(pmap["url"]) and primary_url:
            props[pmap["url"]] = {"url": primary_url}

        if _can_set(pmap["original_post_url"]) and post_http_url:
            props[pmap["original_post_url"]] = {"url": post_http_url}
        if _can_set(pmap["summary"]):
            props[pmap["summary"]] = {
                "rich_text": _rich_text(f"{item.summary_what}\n\n{item.summary_good_for}")
            }
        if _can_set(pmap["topic"]) and item.topic:
            props[pmap["topic"]] = {"rich_text": _rich_text(item.topic)}
        if _can_set(pmap["themes"]):
            themes = json.loads(item.themes_json or "[]")
            if themes:
                props[pmap["themes"]] = {
                    "multi_select": [{"name": str(t)[:95]} for t in themes]
                }
        if _can_set(pmap["item_type"]):
            props[pmap["item_type"]] = {"select": {"name": item.item_type}}
        if _can_set(pmap["confidence"]):
            props[pmap["confidence"]] = {"select": {"name": item.source_url_confidence}}

        return props

    def build_body_blocks(self, item: KnowledgeItem) -> list[dict[str, Any]]:
        blocks: list[dict[str, Any]] = []
        if item.topic:
            blocks.append(_heading("Topic"))
            blocks.append(_paragraph(item.topic))

        blocks.append(_heading("Summary"))
        blocks.append(_paragraph(f"What it is / talks about: {item.summary_what}"))
        blocks.append(_paragraph(f"Why it's useful / takeaway: {item.summary_good_for}"))

        themes = json.loads(item.themes_json or "[]")
        if themes:
            blocks.append(_paragraph(f"Themes: {', '.join(str(t) for t in themes)}"))

        blocks.append(_heading("Links & Provenance"))
        if item.source_url:
            blocks.append(
                _paragraph(f"Source URL ({item.source_url_confidence}): {item.source_url}")
            )
        if item.source_post:
            if item.source_post.canonical_url.startswith(("http://", "https://")):
                post_line = f"Original Post ({item.source_post.platform}): {item.source_post.canonical_url}"
            else:
                label = item.source_post.title or "Submitted content"
                post_line = f"Original Source ({item.source_post.platform}): {label}"
            if item.source_post.author_handle:
                post_line += f" by {item.source_post.author_handle}"
            blocks.append(_paragraph(post_line))
        if item.provenance_quote:
            ts = f" [@{item.provenance_timestamp_sec}s]" if item.provenance_timestamp_sec else ""
            blocks.append(_paragraph(f"Quote{ts}: \"{item.provenance_quote}\""))

        if item.details_markdown:
            blocks.append(_heading("Details"))
            blocks.append(_paragraph(item.details_markdown))
        if item.user_notes:
            blocks.append(_heading("Personal Notes"))
            blocks.append(_paragraph(item.user_notes))

        return blocks

    async def sync_item(
        self,
        session: Session,
        item: KnowledgeItem,
        binding: NotionSyncBinding,
        existing_state: NotionSyncState | None,
        *,
        present_props: set[str] | None = None,
        dry_run: bool = False,
    ) -> NotionSyncOutcome:
        content_hash = compute_item_sync_hash(item)
        if (
            existing_state is not None
            and existing_state.notion_page_id
            and existing_state.last_synced_hash == content_hash
            and existing_state.sync_status == "synced"
        ):
            return NotionSyncOutcome(
                item_id=item.id,
                action="skipped",
                notion_page_id=existing_state.notion_page_id,
                notion_page_url=existing_state.notion_page_url,
                content_hash=content_hash,
            )

        if dry_run:
            action: Literal["created", "updated"] = (
                "updated" if (existing_state and existing_state.notion_page_id) else "created"
            )
            return NotionSyncOutcome(
                item_id=item.id,
                action=action,
                notion_page_id=existing_state.notion_page_id if existing_state else None,
                content_hash=content_hash,
            )

        pmap = json.loads(binding.property_map_json or "{}")
        properties = self.build_properties(item, pmap, present_props=present_props)
        blocks = self.build_body_blocks(item)

        if existing_state is None:
            existing_state = NotionSyncState(
                knowledge_item_id=item.id,
                binding_id=binding.id,
                sync_status="pending",
            )
            session.add(existing_state)
            session.flush()

        try:
            if existing_state.notion_page_id:
                page = await self.client.update_page(
                    page_id=existing_state.notion_page_id,
                    properties=properties,
                )
                action_done: Literal["created", "updated"] = "updated"
            else:
                page = await self.client.create_page(
                    database_id=binding.notion_database_id,
                    properties=properties,
                    children=blocks,
                )
                action_done = "created"

            existing_state.notion_page_id = page.get("id") or existing_state.notion_page_id
            existing_state.notion_page_url = page.get("url") or existing_state.notion_page_url
            existing_state.last_synced_hash = content_hash
            existing_state.sync_status = "synced"
            existing_state.last_error = None
            existing_state.last_synced_at = utcnow()
            session.flush()
            return NotionSyncOutcome(
                item_id=item.id,
                action=action_done,
                notion_page_id=existing_state.notion_page_id,
                notion_page_url=existing_state.notion_page_url,
                content_hash=content_hash,
            )
        except Exception as exc:
            existing_state.sync_status = "failed"
            existing_state.last_error = str(exc)[:1000]
            session.flush()
            return NotionSyncOutcome(
                item_id=item.id,
                action="failed",
                notion_page_id=existing_state.notion_page_id,
                content_hash=content_hash,
                error=str(exc),
            )
