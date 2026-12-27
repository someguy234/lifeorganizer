"""Shared Pydantic response schemas for OpenAPI/Swagger documentation."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from lifeorganizer.recipes import RecipeData
from lifeorganizer.workflows.schemas import ParsingWorkflowConfig


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    db_ok: bool
    worker_running: bool
    queued_jobs: int
    active_extractor: str
    ask_model: str | None = None
    agent_reach_available: bool
    auth_required: bool
    backup_enabled: bool
    backup_running: bool
    last_backup_archive: str | None = None
    last_backup_error: str | None = None


class TagSummary(BaseModel):
    id: str
    slug: str
    name: str
    collection_id: str | None = None
    color: str


class TagWithCountResponse(TagSummary):
    item_count: int


class CandidateUrl(BaseModel):
    url: str
    title: str = ""
    reason: str = ""
    score: float = 0.0


class KnowledgeItemResponse(BaseModel):
    id: str
    source_post_id: str
    collection_id: str
    collection_slug: str
    title: str
    topic: str | None = None
    item_type: str
    summary_what: str
    summary_good_for: str
    themes: list[str]
    details_markdown: str | None = None
    recipe: RecipeData | None = None
    source_url: str | None = None
    source_url_confidence: str
    candidate_urls: list[dict[str, Any]]
    original_post_url: str
    source_title: str | None = None
    platform: str
    author_handle: str | None = None
    thumbnail_url: str | None = None
    provenance_timestamp_sec: int | None = None
    review_status: str
    review_reason: str | None = None
    extractor_model: str | None = None
    is_favorite: bool = False
    user_notes: str | None = None
    tags: list[TagSummary]
    notion_sync_status: str | None = None
    item_date: str | None = None
    created_at: str | None = None
    updated_at: str | None = None


class KnowledgeItemDetailResponse(KnowledgeItemResponse):
    provenance_quote: str | None = None
    source_url_metadata: dict[str, Any] | None = None
    notion_page_url: str | None = None
    source_caption: str | None = None


class KnowledgeItemUpdateResponse(KnowledgeItemResponse):
    triggered_evaluation_id: str | None = Field(
        default=None,
        description="Set when editing a needs_review item automatically triggers a diagnostic evaluation.",
    )


class KnowledgeItemListResponse(BaseModel):
    items: list[KnowledgeItemResponse]
    total: int


class ExtractionEvaluationResponse(BaseModel):
    id: str
    knowledge_item_id: str
    knowledge_item_title: str | None = None
    source_post_id: str | None = None
    ingestion_job_id: str | None = None
    status: str
    changes: dict[str, Any]
    root_cause_category: str | None = None
    summary: str | None = None
    diagnosis_markdown: str | None = None
    suggested_prompt_fix: str | None = None
    suggested_tool_fix: str | None = None
    evidence: list[dict[str, Any]]
    error_message: str | None = None
    created_at: str
    completed_at: str | None = None


class IngestResponse(BaseModel):
    job_id: str | None = None
    source_post_id: str
    canonical_url: str
    platform: str
    title: str | None = None
    status: str
    duplicate: bool


class BatchIngestResponse(BaseModel):
    enqueued_count: int
    duplicate_count: int
    invalid_count: int
    jobs: list[IngestResponse]


class ImportFileResponse(BaseModel):
    discovered: int
    enqueued_count: int
    duplicate_count: int


class IngestionJobResponse(BaseModel):
    id: str
    source_post_id: str
    canonical_url: str
    platform: str
    source_title: str | None = None
    feed_source_id: str | None = None
    feed_source_name: str | None = None
    job_type: str
    status: str
    extractor_backend: str
    extractor_model: str | None = None
    model_override: str | None = None
    attempts: int
    max_attempts: int
    last_stage_completed: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    items_extracted_count: int
    created_at: str | None = None
    completed_at: str | None = None


class IngestionJobDetailResponse(IngestionJobResponse):
    author_handle: str | None = None
    fetch_warnings: list[str]
    artifact_types: list[str]
    agent_trace: list[dict[str, Any]]
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None


class JobListResponse(BaseModel):
    items: list[IngestionJobResponse]
    total: int


class SourceItemSummaryResponse(BaseModel):
    id: str
    title: str
    collection_slug: str
    source_url: str | None = None
    source_url_confidence: str
    review_status: str


class SourceLatestJobResponse(BaseModel):
    id: str
    status: str
    extractor_model: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    items_extracted_count: int
    attempts: int
    created_at: str | None = None


class SourceSummaryResponse(BaseModel):
    id: str
    canonical_url: str
    platform: str
    title: str | None = None
    author_handle: str | None = None
    thumbnail_url: str | None = None
    created_at: str | None = None
    item_count: int
    items: list[SourceItemSummaryResponse]
    latest_job: SourceLatestJobResponse | None = None


class SourceListResponse(BaseModel):
    items: list[SourceSummaryResponse]
    total: int


class CollectionFolderResponse(BaseModel):
    id: str
    slug: str
    name: str
    icon: str | None = None
    sort_order: int = 0
    collection_count: int = 0
    item_count: int = 0


class CollectionResponse(BaseModel):
    id: str
    slug: str
    name: str
    icon: str | None = None
    description: str | None = None
    extraction_instructions: str | None = None
    workflow_id: str | None = None
    workflow_slug: str | None = None
    folder_id: str | None = None
    folder_slug: str | None = None
    source_resolution_mode: str | None = None
    effective_resolution_mode: str
    auto_created: bool
    is_builtin: bool
    default_view: str
    sort_order: int = 0
    item_count: int
    notion_bound: bool


class CollectionMergeResponse(BaseModel):
    moved_items: int
    merged_into_id: str


class CollectionReExtractResponse(BaseModel):
    collection_id: str
    collection_slug: str
    source_posts: int
    queued: int
    skipped_already_active: int


class WorkflowResponse(ParsingWorkflowConfig):
    id: str
    created_at: str | None = None
    updated_at: str | None = None


class WorkflowImportResponse(BaseModel):
    workflows_upserted: int
    collections_updated: int


class AskSearchHitResponse(BaseModel):
    id: str
    title: str
    collection_slug: str
    collection_name: str
    summary_what: str
    summary_good_for: str
    source_url: str | None = None
    tags: list[str]
    score: float
    excerpt: str


class AskChatTurnResponse(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class AskTraceStepResponse(BaseModel):
    step: int
    tool: str
    label: str
    detail: str = ""
    count: int | None = None
    duration_ms: int = 0


class AskSearchResponse(BaseModel):
    query: str
    mode: Literal["llm", "retrieval"]
    answer: str
    model: str | None = None
    llm_error: str | None = None
    vault_id: str | None = None
    vault_name: str | None = None
    hits: list[AskSearchHitResponse]
    trace: list[AskTraceStepResponse] = Field(default_factory=list)
    history: list[AskChatTurnResponse]
    collection_ids: list[str]
    tag_slugs: list[str]


class VaultResponse(BaseModel):
    id: str
    slug: str
    name: str
    collection_ids: list[str]
    tag_slugs: list[str]
    include_archived: bool
    auto_sync: bool
    last_synced_at: str | None = None
    last_error: str | None = None
    note_count: int
    path: str
    created_at: str | None = None
    updated_at: str | None = None


class VaultNoteSummaryResponse(BaseModel):
    item_id: str | None = None
    path: str
    title: str
    collection: str


class VaultNotesResponse(BaseModel):
    items: list[VaultNoteSummaryResponse]
    vault: VaultResponse


class VaultNoteContentResponse(BaseModel):
    path: str
    content: str


class FeedSourceResponse(BaseModel):
    id: str
    name: str
    platform: str
    config: dict[str, Any]
    default_collection_id: str | None = None
    poll_interval_minutes: int
    enabled: bool
    last_polled_at: str | None = None
    last_error: str | None = None


class FeedPollResponse(BaseModel):
    discovered: int
    enqueued: int
    duplicates: int


class NotionBindingResponse(BaseModel):
    id: str
    collection_id: str
    notion_database_id: str
    notion_database_name: str | None = None
    property_map: dict[str, str]
    sync_mode: str
    enabled: bool
    schema_warnings: list[str]


class NotionSyncErrorItem(BaseModel):
    item_id: str
    message: str


class NotionSyncResponse(BaseModel):
    created: int
    updated: int
    skipped: int
    failed: int
    errors: list[NotionSyncErrorItem]
