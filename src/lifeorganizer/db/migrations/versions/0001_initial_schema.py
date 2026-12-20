"""Initial schema with all 10 tables, FTS5 virtual table, and built-in seed data.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-08
"""

from __future__ import annotations

from alembic import op
from sqlalchemy.orm import Session

from lifeorganizer.db.fts import FTS_CREATE_SQL
from lifeorganizer.db.models import Base
from lifeorganizer.db.seed import seed_defaults

revision = "0001_initial_schema"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)
    op.execute(FTS_CREATE_SQL)
    with Session(bind=bind) as session:
        seed_defaults(session)
        session.commit()


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS knowledge_items_fts")
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
