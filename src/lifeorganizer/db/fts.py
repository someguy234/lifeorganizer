"""SQLite FTS5 virtual table creation, sync, and ranked query helpers."""

from __future__ import annotations

import json
import re

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from lifeorganizer.db.models import KnowledgeItem
from lifeorganizer.recipes import parse_recipe_json, recipe_fts_text

FTS_CREATE_SQL = """
CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_items_fts USING fts5(
    knowledge_item_id UNINDEXED,
    title,
    topic,
    themes_text,
    summary_what,
    summary_good_for,
    details_markdown,
    user_notes,
    tag_names,
    source_excerpt
);
"""


def ensure_fts_table(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text(FTS_CREATE_SQL))


def sanitize_fts_query(raw: str) -> str:
    """Turn arbitrary user search text into a safe FTS5 MATCH query."""
    tokens = re.findall(r"[A-Za-z0-9_#-]+", raw.strip())
    if not tokens:
        return ""
    return " ".join(f'"{tok}"*' for tok in tokens)


def upsert_item_fts(session: Session, item: KnowledgeItem) -> None:
    """Synchronize a single KnowledgeItem row into knowledge_items_fts."""
    themes_list = json.loads(item.themes_json or "[]")
    themes_text = " ".join(str(t) for t in themes_list)
    tag_names = " ".join(t.name for t in (item.tags or []))

    excerpt_parts: list[str] = []
    if item.source_post is not None:
        if item.source_post.title:
            excerpt_parts.append(item.source_post.title)
        if item.source_post.author_handle:
            excerpt_parts.append(item.source_post.author_handle)
        if item.source_post.caption_text:
            excerpt_parts.append(item.source_post.caption_text[:1000])
    if item.provenance_quote:
        excerpt_parts.append(item.provenance_quote)
    recipe_text = recipe_fts_text(parse_recipe_json(item.recipe_json))
    if recipe_text:
        excerpt_parts.append(recipe_text)
    source_excerpt = " ".join(excerpt_parts)

    session.execute(
        text("DELETE FROM knowledge_items_fts WHERE knowledge_item_id = :id"),
        {"id": item.id},
    )
    session.execute(
        text(
            """
            INSERT INTO knowledge_items_fts (
                knowledge_item_id, title, topic, themes_text, summary_what,
                summary_good_for, details_markdown, user_notes, tag_names, source_excerpt
            ) VALUES (
                :id, :title, :topic, :themes_text, :summary_what,
                :summary_good_for, :details_markdown, :user_notes, :tag_names, :source_excerpt
            )
            """
        ),
        {
            "id": item.id,
            "title": item.title or "",
            "topic": item.topic or "",
            "themes_text": themes_text,
            "summary_what": item.summary_what or "",
            "summary_good_for": item.summary_good_for or "",
            "details_markdown": item.details_markdown or "",
            "user_notes": item.user_notes or "",
            "tag_names": tag_names,
            "source_excerpt": source_excerpt,
        },
    )


def delete_item_fts(session: Session, item_id: str) -> None:
    session.execute(
        text("DELETE FROM knowledge_items_fts WHERE knowledge_item_id = :id"),
        {"id": item_id},
    )


def sanitize_fts_query_any(raw: str) -> str:
    """Turn a natural-language query into an FTS5 OR MATCH expression."""
    tokens = re.findall(r"[A-Za-z0-9_#-]+", raw.strip())
    if not tokens:
        return ""
    return " OR ".join(f'"{tok}"*' for tok in tokens)


def _search_fts_ids(session: Session, fts_q: str, *, limit: int) -> list[str]:
    if not fts_q:
        return []
    rows = session.execute(
        text(
            """
            SELECT knowledge_item_id
            FROM knowledge_items_fts
            WHERE knowledge_items_fts MATCH :q
            ORDER BY bm25(knowledge_items_fts)
            LIMIT :limit
            """
        ),
        {"q": fts_q, "limit": limit},
    ).fetchall()
    return [row[0] for row in rows]


def search_fts_ids(session: Session, query: str, *, limit: int = 500) -> list[str]:
    return _search_fts_ids(session, sanitize_fts_query(query), limit=limit)


def search_fts_ids_any(session: Session, query: str, *, limit: int = 500) -> list[str]:
    return _search_fts_ids(session, sanitize_fts_query_any(query), limit=limit)
