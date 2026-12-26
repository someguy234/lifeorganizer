"""Export curated KnowledgeItems to Markdown for offline / skill reference use."""

from __future__ import annotations

import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from lifeorganizer.db.models import Collection, KnowledgeItem
from lifeorganizer.recipes import format_recipe_markdown, parse_recipe_json


def _themes(item: KnowledgeItem) -> list[str]:
    try:
        raw = json.loads(item.themes_json or "[]")
    except json.JSONDecodeError:
        return []
    return [str(t).strip() for t in raw if str(t).strip()]


def _sort_key(item: KnowledgeItem) -> tuple:
    return (item.title.lower(), item.created_at.isoformat() if item.created_at else "")


def export_knowledge_markdown(
    session: Session,
    *,
    collection_slugs: list[str] | None = None,
    require_source_url: bool = True,
    include_archived: bool = False,
) -> tuple[str, int]:
    """Render selected knowledge items as a Markdown catalog grouped by collection.

    Returns ``(markdown_text, item_count)``.
    """
    stmt = select(KnowledgeItem).options(
        selectinload(KnowledgeItem.tags),
        selectinload(KnowledgeItem.collection),
        selectinload(KnowledgeItem.source_post),
    )
    if not include_archived:
        stmt = stmt.where(KnowledgeItem.review_status != "archived")
    if require_source_url:
        stmt = stmt.where(
            KnowledgeItem.source_url.is_not(None),
            KnowledgeItem.source_url != "",
        )
    if collection_slugs:
        cols = list(
            session.scalars(select(Collection).where(Collection.slug.in_(collection_slugs))).all()
        )
        if not cols:
            raise ValueError(
                f"No collections found for slugs: {', '.join(collection_slugs)}"
            )
        col_ids = [c.id for c in cols]
        stmt = stmt.where(KnowledgeItem.collection_id.in_(col_ids))

    items = list(session.scalars(stmt).all())
    by_collection: dict[str, list[KnowledgeItem]] = defaultdict(list)
    collection_meta: dict[str, Collection] = {}
    for item in items:
        col = item.collection
        slug = col.slug if col else "uncategorized"
        by_collection[slug].append(item)
        if col is not None:
            collection_meta[slug] = col

    # Prefer requested collection order, then any remaining alphabetical
    ordered_slugs: list[str] = []
    if collection_slugs:
        for slug in collection_slugs:
            if slug in by_collection:
                ordered_slugs.append(slug)
        for slug in sorted(by_collection.keys()):
            if slug not in ordered_slugs:
                ordered_slugs.append(slug)
    else:
        ordered_slugs = sorted(by_collection.keys())

    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    lines: list[str] = [
        "# LifeOrganizer Stack Catalog",
        "",
        f"Generated: {generated}",
        f"Items: {len(items)}"
        + (f" · Collections: {', '.join(ordered_slugs)}" if ordered_slugs else ""),
        "",
        "Curated libraries and utilities from the local LifeOrganizer database. "
        "Use when planning a new project stack or choosing tools.",
        "",
    ]

    if not items:
        lines.append("_No items matched the export filters._")
        lines.append("")
        return "\n".join(lines), 0

    # TOC
    lines.append("## Collections")
    lines.append("")
    for slug in ordered_slugs:
        col = collection_meta.get(slug)
        label = f"{col.icon} {col.name}" if col and col.icon else (col.name if col else slug)
        count = len(by_collection[slug])
        lines.append(f"- [{label}](#{slug}) ({count})")
    lines.append("")

    for slug in ordered_slugs:
        col = collection_meta.get(slug)
        heading = f"{col.icon} {col.name}" if col and col.icon else (col.name if col else slug)
        lines.append(f"## {heading}")
        lines.append("")
        if col and col.description:
            lines.append(col.description)
            lines.append("")

        for item in sorted(by_collection[slug], key=_sort_key):
            lines.append(f"### {item.title}")
            lines.append("")
            if item.source_url:
                lines.append(f"- **Source:** {item.source_url}")
            if item.source_url_confidence and item.source_url_confidence != "none":
                lines.append(f"- **Confidence:** `{item.source_url_confidence}`")
            if item.topic:
                lines.append(f"- **Topic:** {item.topic}")
            tag_names = [t.name for t in (item.tags or [])]
            if tag_names:
                lines.append(f"- **Tags:** {', '.join(tag_names)}")
            themes = _themes(item)
            if themes:
                lines.append(f"- **Themes:** {', '.join(themes)}")
            if item.source_post and item.source_post.canonical_url:
                if item.source_post.canonical_url.startswith(("http://", "https://")):
                    lines.append(f"- **Original post:** {item.source_post.canonical_url}")
                else:
                    src_label = item.source_post.title or item.source_post.platform
                    if item.source_post.author_handle:
                        src_label = f"{src_label} ({item.source_post.author_handle})"
                    lines.append(f"- **Original source ({item.source_post.platform}):** {src_label}")
            lines.append("")
            lines.append(f"**What it is:** {item.summary_what}")
            lines.append("")
            lines.append(f"**Good for:** {item.summary_good_for}")
            lines.append("")
            body_md = item.details_markdown.strip() if item.details_markdown and item.details_markdown.strip() else ""
            if not body_md and item.recipe_json:
                parsed_recipe = parse_recipe_json(item.recipe_json)
                if parsed_recipe is not None:
                    body_md = format_recipe_markdown(parsed_recipe)
            if body_md:
                lines.append(body_md)
                lines.append("")

    return "\n".join(lines).rstrip() + "\n", len(items)


def write_knowledge_markdown(path: Path, markdown: str) -> Path:
    path = path.expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(markdown, encoding="utf-8")
    return path
