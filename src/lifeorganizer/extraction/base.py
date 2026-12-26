"""ExtractorBackend protocol, structured ExtractionResult schemas, and exception types."""

from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, Field, field_validator

from lifeorganizer.adapters.base import FetchedComment, TranscriptSegment
from lifeorganizer.recipes import RecipeData
from lifeorganizer.workflows.schemas import ParsingWorkflowConfig

ItemType = Literal[
    "coding_library",
    "tech_utility",
    "politics",
    "magic_trick",
    "woodworking",
    "recipe",
    "cocktail",
    "concept",
    "article",
    "video_reference",
    "other",
]
ConfidenceLevel = Literal["verified", "likely", "ambiguous", "none"]


class ExtractionSchemaError(RuntimeError):
    """Raised when an extractor returns malformed or schema-invalid output."""


class AgentBudgetError(RuntimeError):
    """Raised when an extraction agent exceeds configured turn or tool-call limits."""


class AgentTraceStep(BaseModel):
    turn: int
    tool: str
    args_summary: str
    result_summary: str
    duration_ms: int


class CandidateUrl(BaseModel):
    url: str
    title: str = ""
    reason: str = ""
    score: float = 0.0


class ProposedCollection(BaseModel):
    slug: str = Field(min_length=1, max_length=80)
    name: str = Field(min_length=1, max_length=120)
    icon: str | None = None
    description: str
    suggested_instructions: str | None = None


class CollectionSpec(BaseModel):
    slug: str
    name: str
    description: str | None = None
    extraction_instructions: str | None = None
    workflow_slug: str = "default-general"
    source_resolution_mode: Literal["code_repo", "explicit_only", "none"] = "explicit_only"
    focus_fields: list[str] = Field(default_factory=list)


class ExtractedItemDraft(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    topic: str | None = Field(default=None, max_length=200)
    collection_slug: str = Field(min_length=1, max_length=80)
    proposed_collection: ProposedCollection | None = None
    item_type: ItemType = "other"
    summary_what: str = Field(min_length=1)
    summary_good_for: str = Field(min_length=1)
    themes: list[str] = Field(default_factory=list)
    details_markdown: str | None = None
    recipe: RecipeData | None = None
    tags: list[str] = Field(default_factory=list)
    mentioned_urls: list[str] = Field(default_factory=list)
    search_query_hint: str | None = None
    provenance_quote: str | None = None
    provenance_timestamp_sec: int | None = None
    resolved_source_url: str | None = None
    candidate_urls: list[CandidateUrl] = Field(default_factory=list)
    resolution_confidence: ConfidenceLevel = "none"

    @field_validator("title")
    @classmethod
    def _strip_title(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("title must not be blank")
        return stripped[:200]


class ExtractionResult(BaseModel):
    items: list[ExtractedItemDraft] = Field(default_factory=list)
    source_summary: str = ""
    extractor_model: str = ""
    agent_trace: list[AgentTraceStep] = Field(default_factory=list)
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None


class NormalizedSourceContext(BaseModel):
    source_post_id: str
    canonical_url: str
    platform: str
    author_handle: str | None = None
    author_name: str | None = None
    title: str | None = None
    caption_text: str | None = None
    transcript_text: str | None = None
    transcript_segments: list[TranscriptSegment] = Field(default_factory=list)
    comments: list[FetchedComment] = Field(default_factory=list)
    thread_replies: list[str] = Field(default_factory=list)
    explicit_urls: list[str] = Field(default_factory=list)
    user_hint: str | None = None
    suggested_collection_slug: str | None = None


class ExtractorBackend(Protocol):
    name: str

    async def extract(
        self,
        source: NormalizedSourceContext,
        collections: list[CollectionSpec],
        existing_tags: list[str],
        *,
        allow_auto_create_categories: bool = True,
        workflow: ParsingWorkflowConfig | None = None,
    ) -> ExtractionResult: ...
