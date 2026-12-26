"""Helpers for keeping tag records synchronized with active knowledge items."""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from lifeorganizer.db.models import KnowledgeItem, Tag, knowledge_item_tags


def prune_unused_tags(
    session: Session,
    tag_ids: Iterable[str] | None = None,
) -> int:
    """Delete Tag rows that have zero associated KnowledgeItems.

    Also removes any dangling knowledge_item_tags rows whose knowledge_item_id
    no longer exists in knowledge_items (for example, if rows were deleted
    outside SQLAlchemy with foreign_keys=OFF).
    """
    candidate_ids: list[str] | None = None
    if tag_ids is not None:
        candidate_ids = [tid for tid in dict.fromkeys(tag_ids) if tid]
        if not candidate_ids:
            return 0

    dangling_stmt = delete(knowledge_item_tags).where(
        ~knowledge_item_tags.c.knowledge_item_id.in_(select(KnowledgeItem.id))
    )
    if candidate_ids is not None:
        dangling_stmt = dangling_stmt.where(knowledge_item_tags.c.tag_id.in_(candidate_ids))
    session.execute(dangling_stmt)

    referenced_tag_ids = (
        select(knowledge_item_tags.c.tag_id)
        .join(KnowledgeItem, KnowledgeItem.id == knowledge_item_tags.c.knowledge_item_id)
        .distinct()
    )
    unused_stmt = select(Tag).where(~Tag.id.in_(referenced_tag_ids))
    if candidate_ids is not None:
        unused_stmt = unused_stmt.where(Tag.id.in_(candidate_ids))

    unused_tags = list(session.scalars(unused_stmt).all())
    for tag in unused_tags:
        session.delete(tag)
    if unused_tags:
        session.flush()
    return len(unused_tags)
