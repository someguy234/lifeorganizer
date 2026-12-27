"""SQLAlchemy 2.0 ORM models matching specs/001-bookmark-knowledge-extractor/data-model.md."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Table,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


knowledge_item_tags = Table(
    "knowledge_item_tags",
    Base.metadata,
    Column(
        "knowledge_item_id",
        String(36),
        ForeignKey("knowledge_items.id", ondelete="CASCADE"),
        primary_key=True,
    ),
    Column(
        "tag_id",
        String(36),
        ForeignKey("tags.id", ondelete="CASCADE"),
        primary_key=True,
    ),
)


class ParsingWorkflow(Base):
    __tablename__ = "parsing_workflows"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fetch_comments: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    max_comments: Mapped[int] = mapped_column(Integer, nullable=False, default=40)
    transcribe_audio: Mapped[str] = mapped_column(String(16), nullable=False, default="auto")
    extractor_backend: Mapped[str] = mapped_column(String(32), nullable=False, default="default")
    model_override: Mapped[str | None] = mapped_column(String(120), nullable=True)
    max_agent_turns: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    max_tool_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=15)
    allow_multi_item_split: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    two_pass_extract: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    system_prompt_addendum: Mapped[str | None] = mapped_column(Text, nullable=True)
    focus_fields_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    source_resolution_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default="explicit_only"
    )
    search_providers_json: Mapped[str] = mapped_column(
        Text, nullable=False, default='["github","web"]'
    )
    auto_approve_threshold: Mapped[str] = mapped_column(
        String(32), nullable=False, default="never"
    )
    auto_sync_notion: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    collections: Mapped[list[Collection]] = relationship("Collection", back_populates="workflow")


class CollectionFolder(Base):
    __tablename__ = "collection_folders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    icon: Mapped[str | None] = mapped_column(String(32), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    collections: Mapped[list[Collection]] = relationship("Collection", back_populates="folder")


class Collection(Base):
    __tablename__ = "collections"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    icon: Mapped[str | None] = mapped_column(String(32), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    extraction_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    workflow_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("parsing_workflows.id", ondelete="SET NULL"), nullable=True
    )
    folder_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("collection_folders.id", ondelete="SET NULL"), nullable=True
    )
    source_resolution_mode: Mapped[str | None] = mapped_column(String(32), nullable=True)
    auto_created: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_builtin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    default_view: Mapped[str] = mapped_column(String(16), nullable=False, default="table")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    workflow: Mapped[ParsingWorkflow | None] = relationship(
        "ParsingWorkflow", back_populates="collections"
    )
    folder: Mapped[CollectionFolder | None] = relationship(
        "CollectionFolder", back_populates="collections"
    )
    items: Mapped[list[KnowledgeItem]] = relationship("KnowledgeItem", back_populates="collection")
    notion_binding: Mapped[NotionSyncBinding | None] = relationship(
        "NotionSyncBinding", back_populates="collection", uselist=False
    )


class FeedSource(Base):
    __tablename__ = "feed_sources"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    config_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    default_collection_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("collections.id", ondelete="SET NULL"), nullable=True
    )
    poll_interval_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=60)
    cursor: Mapped[str | None] = mapped_column(Text, nullable=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class SourcePost(Base):
    __tablename__ = "source_posts"
    __table_args__ = (
        Index("ix_source_posts_platform_external_id", "platform", "external_id"),
        Index("ix_source_posts_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    canonical_url: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    submitted_url: Mapped[str] = mapped_column(Text, nullable=False)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    feed_source_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("feed_sources.id", ondelete="SET NULL"), nullable=True
    )
    author_handle: Mapped[str | None] = mapped_column(String(255), nullable=True)
    author_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    caption_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumbnail_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    duration_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fetch_warnings_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    artifacts: Mapped[list[SourceArtifact]] = relationship(
        "SourceArtifact", back_populates="source_post", cascade="all, delete-orphan"
    )
    jobs: Mapped[list[IngestionJob]] = relationship(
        "IngestionJob", back_populates="source_post", cascade="all, delete-orphan"
    )
    items: Mapped[list[KnowledgeItem]] = relationship(
        "KnowledgeItem", back_populates="source_post", cascade="all, delete-orphan"
    )


class SourceArtifact(Base):
    __tablename__ = "source_artifacts"
    __table_args__ = (Index("ix_source_artifacts_post_type", "source_post_id", "artifact_type"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    source_post_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("source_posts.id", ondelete="CASCADE"), nullable=False
    )
    artifact_type: Mapped[str] = mapped_column(String(32), nullable=False)
    content_text: Mapped[str] = mapped_column(Text, nullable=False)
    structured_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_method: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    source_post: Mapped[SourcePost] = relationship("SourcePost", back_populates="artifacts")


class IngestionJob(Base):
    __tablename__ = "ingestion_jobs"
    __table_args__ = (
        Index("ix_ingestion_jobs_queue", "status", "priority", "run_after"),
        Index("ix_ingestion_jobs_source_created", "source_post_id", "created_at"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    source_post_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("source_posts.id", ondelete="CASCADE"), nullable=False
    )
    job_type: Mapped[str] = mapped_column(String(32), nullable=False, default="full_ingest")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="queued")
    priority: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    extractor_backend: Mapped[str] = mapped_column(String(32), nullable=False, default="default")
    extractor_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    model_override: Mapped[str | None] = mapped_column(String(120), nullable=True)
    user_hint: Mapped[str | None] = mapped_column(Text, nullable=True)
    suggested_collection_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("collections.id", ondelete="SET NULL"), nullable=True
    )
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    run_after: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    locked_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    locked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_stage_completed: Mapped[str | None] = mapped_column(String(32), nullable=True)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    items_extracted_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    agent_trace_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    input_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    estimated_cost_usd: Mapped[float | None] = mapped_column(Float, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    source_post: Mapped[SourcePost] = relationship("SourcePost", back_populates="jobs")


class Tag(Base):
    __tablename__ = "tags"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    collection_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("collections.id", ondelete="SET NULL"), nullable=True
    )
    color: Mapped[str] = mapped_column(String(24), nullable=False, default="gray")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)

    items: Mapped[list[KnowledgeItem]] = relationship(
        "KnowledgeItem", secondary=knowledge_item_tags, back_populates="tags"
    )


class KnowledgeItem(Base):
    __tablename__ = "knowledge_items"
    __table_args__ = (
        Index("ix_knowledge_items_collection_date", "collection_id", "item_date"),
        Index("ix_knowledge_items_source_post", "source_post_id"),
        Index("ix_knowledge_items_review_status", "review_status"),
        Index("ix_knowledge_items_source_url", "source_url"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    source_post_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("source_posts.id", ondelete="CASCADE"), nullable=False
    )
    collection_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("collections.id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    topic: Mapped[str | None] = mapped_column(String(200), nullable=True)
    item_type: Mapped[str] = mapped_column(String(32), nullable=False, default="other")
    summary_what: Mapped[str] = mapped_column(Text, nullable=False)
    summary_good_for: Mapped[str] = mapped_column(Text, nullable=False)
    themes_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    details_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    recipe_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    thumbnail_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_url_confidence: Mapped[str] = mapped_column(String(16), nullable=False, default="none")
    candidate_urls_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    source_url_metadata_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    provenance_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    provenance_timestamp_sec: Mapped[int | None] = mapped_column(Integer, nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending_review"
    )
    review_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    extractor_model: Mapped[str | None] = mapped_column(String(120), nullable=True)
    is_favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    user_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    item_date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    source_post: Mapped[SourcePost] = relationship("SourcePost", back_populates="items")
    collection: Mapped[Collection] = relationship("Collection", back_populates="items")
    tags: Mapped[list[Tag]] = relationship(
        "Tag", secondary=knowledge_item_tags, back_populates="items"
    )
    notion_sync_states: Mapped[list[NotionSyncState]] = relationship(
        "NotionSyncState", back_populates="knowledge_item", cascade="all, delete-orphan"
    )


class NotionSyncBinding(Base):
    __tablename__ = "notion_sync_bindings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    collection_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("collections.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    notion_database_id: Mapped[str] = mapped_column(String(64), nullable=False)
    notion_database_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    property_map_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    sync_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="manual")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_schema_check_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    collection: Mapped[Collection] = relationship("Collection", back_populates="notion_binding")
    sync_states: Mapped[list[NotionSyncState]] = relationship(
        "NotionSyncState", back_populates="binding", cascade="all, delete-orphan"
    )


class NotionSyncState(Base):
    __tablename__ = "notion_sync_states"
    __table_args__ = (
        UniqueConstraint("knowledge_item_id", "binding_id", name="uq_notion_item_binding"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    knowledge_item_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("knowledge_items.id", ondelete="CASCADE"), nullable=False
    )
    binding_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("notion_sync_bindings.id", ondelete="CASCADE"), nullable=False
    )
    notion_page_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    notion_page_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_synced_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sync_status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )

    knowledge_item: Mapped[KnowledgeItem] = relationship(
        "KnowledgeItem", back_populates="notion_sync_states"
    )
    binding: Mapped[NotionSyncBinding] = relationship(
        "NotionSyncBinding", back_populates="sync_states"
    )


class ObsidianVault(Base):
    """Named Obsidian vault generated from selected collections and optional tag sections."""

    __tablename__ = "obsidian_vaults"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    slug: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    collection_ids_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    tag_slugs_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    include_archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    auto_sync: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    note_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )


class ExtractionEvaluation(Base):
    """Post-review root-cause diagnosis produced when a user corrects a needs_review item."""

    __tablename__ = "extraction_evaluations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    knowledge_item_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("knowledge_items.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_post_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("source_posts.id", ondelete="SET NULL"), nullable=True
    )
    ingestion_job_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("ingestion_jobs.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="running", index=True)
    changes_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    root_cause_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    diagnosis_markdown: Mapped[str | None] = mapped_column(Text, nullable=True)
    suggested_prompt_fix: Mapped[str | None] = mapped_column(Text, nullable=True)
    suggested_tool_fix: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    knowledge_item: Mapped[KnowledgeItem] = relationship("KnowledgeItem")
