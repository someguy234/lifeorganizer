"""SQLite FTS5 virtual table creation, sync, and ranked query helpers."""

from __future__ import annotations

import json
import logging
import re

from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session, selectinload

from lifeorganizer.db.models import KnowledgeItem
from lifeorganizer.recipes import parse_recipe_json, recipe_fts_text

logger = logging.getLogger(__name__)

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
    source_excerpt,
    tokenize='porter unicode61'
);
"""

_STOP_WORDS = frozenset(
    {
        "a",
        "about",
        "all",
        "am",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "been",
        "best",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "find",
        "for",
        "from",
        "get",
        "give",
        "good",
        "got",
        "great",
        "had",
        "has",
        "have",
        "help",
        "here",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "just",
        "like",
        "list",
        "looking",
        "make",
        "me",
        "more",
        "most",
        "my",
        "need",
        "note",
        "notes",
        "of",
        "on",
        "one",
        "or",
        "our",
        "out",
        "please",
        "recommend",
        "save",
        "saved",
        "search",
        "should",
        "show",
        "some",
        "something",
        "suggest",
        "tell",
        "than",
        "that",
        "the",
        "their",
        "them",
        "there",
        "these",
        "they",
        "thing",
        "things",
        "this",
        "those",
        "to",
        "top",
        "want",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
    }
)


def rebuild_fts_index(session: Session) -> int:
    """Clear and repopulate knowledge_items_fts from all KnowledgeItem rows."""
    session.execute(text("DELETE FROM knowledge_items_fts"))
    stmt = select(KnowledgeItem).options(
        selectinload(KnowledgeItem.tags),
        selectinload(KnowledgeItem.source_post),
    )
    items = list(session.scalars(stmt).all())
    for item in items:
        upsert_item_fts(session, item)
    return len(items)


def ensure_fts_table(engine: Engine) -> None:
    """Ensure knowledge_items_fts exists with Porter stemming, migrating existing tables."""
    needs_rebuild = False
    with engine.begin() as conn:
        row = conn.execute(
            text(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'knowledge_items_fts'"
            )
        ).fetchone()
        if row is not None:
            existing_sql = str(row[0] or "").lower()
            if "porter" not in existing_sql:
                logger.info("Upgrading knowledge_items_fts to porter unicode61 tokenizer")
                conn.execute(text("DROP TABLE knowledge_items_fts"))
                needs_rebuild = True
        conn.execute(text(FTS_CREATE_SQL))

    if needs_rebuild:
        with Session(engine) as session:
            count = rebuild_fts_index(session)
            session.commit()
            logger.info("Rebuilt knowledge_items_fts with Porter stemming for %d items", count)


def sanitize_fts_query(raw: str) -> str:
    """Turn arbitrary user search text into a safe FTS5 MATCH query."""
    tokens = re.findall(r"[A-Za-z0-9_#-]+", raw.strip())
    if not tokens:
        return ""
    return " ".join(f'"{tok}"*' for tok in tokens)


def extract_query_keywords(raw: str) -> list[str]:
    """Extract deduplicated search tokens, stripping noise and stop words when meaningful terms remain."""
    raw_tokens = re.findall(r"[A-Za-z0-9_#-]+", raw.strip())
    if not raw_tokens:
        return []
    deduped: list[str] = []
    seen: set[str] = set()
    for tok in raw_tokens:
        low = tok.lower()
        if low not in seen:
            seen.add(low)
            deduped.append(tok)

    filtered = [
        tok
        for tok in deduped
        if len(tok) >= 2 and not tok.isdigit() and tok.lower() not in _STOP_WORDS
    ]
    return filtered or deduped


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
    tokens = extract_query_keywords(raw)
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
