# CLI & Pluggable Adapter Contracts

**Feature**: `001-bookmark-knowledge-extractor`

This document defines the user-facing CLI contract (`lifeorg`) and the internal Python protocol contracts that decouple platform fetching, transcription, AI extraction (direct API vs. CLI agent harness), URL/repo resolution, and Notion publishing.

---

## 1. CLI Contract (`lifeorg`)

All commands support `--json` for machine-readable output on stdout (errors and progress go to stderr). Exit code `0` on success, non-zero on failure.

| Command | Arguments / Flags | Behavior |
|---|---|---|
| `lifeorg init` | `--db-path PATH` | Initialize SQLite DB, run Alembic migrations, seed default top-level collections (`Coding`, `Tech Utilities`, `Politics`, `Magic Tricks`, `Woodworking`, `Conceptual - Interesting`). |
| `lifeorg serve` | `--host 127.0.0.1 --port 8765 --no-worker` | Start FastAPI server, built web UI, and embedded background queue worker (unless `--no-worker`). |
| `lifeorg worker` | `--concurrency 2 --once` | Run standalone background queue worker (`--once` drains currently queued jobs and exits; useful for cron/testing). |
| `lifeorg add <url>` | `--collection SLUG --hint TEXT --backend pydantic_ai\|cli_agent --wait --json` | Enqueue a URL; `--wait` blocks until job finishes and prints extracted items. |
| `lifeorg import <file>` | `--collection SLUG --json` | Bulk-enqueue URLs from a `.txt`, `.csv`, or bookmark `.json` export with deduplication summary. |
| `lifeorg jobs` | `--status STATUS --limit 20 --json` | Inspect ingestion queue state, errors, and stages. |
| `lifeorg retry <job_id>` | `--refetch --backend pydantic_ai\|cli_agent` | Retry a failed job (resumes from saved artifacts unless `--refetch`). |
| `lifeorg search [query]` | `--collection SLUG --tag TAG... --limit 25 --json` | Query local FTS5 + tag-filtered knowledge database from terminal. |
| `lifeorg sync notion` | `--collection SLUG --dry-run --json` | Execute idempotent Local → Notion sync for configured bindings. |
| `lifeorg feeds poll` | `--feed-id ID --json` | Poll enabled automated feed sources (YouTube playlists, Bluesky likes/bookmarks) and enqueue new URLs. |
| `lifeorg workflows list` | `--json` | List configured parsing workflows and assigned collections. |
| `lifeorg workflows export` | `--output config/workflows.yaml` | Export workflows and per-category extraction instructions to declarative YAML. |
| `lifeorg workflows import` | `<file.yaml> --validate-only` | Validate and apply workflows & per-category instructions from YAML into SQLite. |
| `lifeorg collections instruct` | `<slug> --text TEXT \| --file PATH` | Set or inspect custom per-category `extraction_instructions`. |
| `lifeorg collections merge` | `<source_slug> <target_slug>` | Merge an auto-created or duplicate collection into a target collection. |

---

## 2. Source Adapter Protocol (`SourceAdapter`)

Each supported platform implements a self-contained adapter registered by URL matcher.

```python
class Platform(StrEnum):
    X = "x"
    BLUESKY = "bluesky"
    INSTAGRAM = "instagram"
    YOUTUBE = "youtube"
    WEB = "web"

class FetchedComment(BaseModel):
    author: str | None
    text: str
    likes: int | None = None
    is_pinned: bool = False
    is_author_reply: bool = False

class TranscriptSegment(BaseModel):
    start_sec: float
    end_sec: float | None = None
    text: str

class FetchedSourcePayload(BaseModel):
    canonical_url: str
    platform: Platform
    external_id: str | None = None
    author_handle: str | None = None
    author_name: str | None = None
    title: str | None = None
    caption_text: str | None = None
    thumbnail_url: str | None = None
    duration_seconds: int | None = None
    published_at: datetime | None = None
    transcript_text: str | None = None
    transcript_segments: list[TranscriptSegment] = []
    comments: list[FetchedComment] = []
    thread_replies: list[str] = []
    explicit_urls: list[str] = []
    needs_audio_transcription: bool = False
    audio_temp_path: str | None = None
    warnings: list[str] = []
    source_method: str

class SourceAdapter(Protocol):
    platform: Platform
    def can_handle(self, url: str) -> bool: ...
    def canonicalize_url(self, url: str) -> str: ...
    async def fetch(self, canonical_url: str, *, config: FetchConfig) -> FetchedSourcePayload: ...
```

**Contract Guarantees**:
- `canonicalize_url` MUST be pure and deterministic (no network calls required for canonical forms, except optional short-link expansion handled in ingestion).
- `fetch` MUST NOT raise on missing optional fields (e.g., unavailable comments); instead append a structured code to `warnings` (`"comments_unavailable"`, `"captions_unavailable"`).
- Raised errors MUST map to structured `FetchError(code="auth_required" | "platform_blocked" | "not_found" | "rate_limited" | "network_error", message=..., retryable=bool)`. Non-retryable codes (`auth_required`, `platform_blocked`, `not_found`) MUST fail fast without spinning in retry loops.
- **Optional `AgentReachAdapter` Fallback**: If `agent-reach` is on `PATH` and `LIFEORG_ENABLE_AGENT_REACH=true`, the `XAdapter` may delegate full thread/reply fetching or login-walled tweets to `agent-reach twitter thread <url>`, and the `AdapterRegistry` may route unsupported extra platforms (e.g., Reddit, LinkedIn) or failed web reads to `agent-reach read <url>` — parsing its JSON output (`ok`, `items`, `error.code`) and mapping `NEED_LOGIN` → `auth_required` and `PLATFORM_BLOCKED` → `platform_blocked`. Native adapters remain primary for YouTube (comments + timestamps), Instagram Reels, and Bluesky.

---

## 3. Pluggable AI Extraction Agent Protocol (`ExtractorBackend`)

Both the default bounded Python tool-calling agent (`PydanticAIExtractorAgent` via `pydantic-ai`) and the alternate local CLI agent harness (`CliAgentExtractorBackend`, e.g., `claude -p`) MUST conform to this exact input/output contract:

```python
class AgentTraceStep(BaseModel):
    turn: int
    tool: str
    args_summary: str
    result_summary: str
    duration_ms: int

class ProposedCollection(BaseModel):
    slug: str                                  # Normalized kebab-case slug (e.g., "cooking")
    name: str                                  # Display name (e.g., "Cooking")
    icon: str | None = None                    # Suggested emoji icon
    description: str                           # Short scope description
    suggested_instructions: str | None = None  # Initial extraction guidance for this new category

class CollectionSpec(BaseModel):
    slug: str
    name: str
    description: str | None = None
    extraction_instructions: str | None = None
    workflow_slug: str
    focus_fields: list[str] = []

class ExtractedItemDraft(BaseModel):
    title: str                                 # Concise name (e.g., "FastUI", "Municipal Zoning Reform")
    topic: str | None = None                   # Core subject/issue (especially for Politics/commentary)
    collection_slug: str                       # Matches existing Collection slug OR proposed_collection.slug
    proposed_collection: ProposedCollection | None = None  # Populated ONLY when no existing collection fits
    item_type: Literal[
        "coding_library", "tech_utility", "politics", "magic_trick",
        "woodworking", "concept", "article", "video_reference", "other"
    ]
    summary_what: str                          # 1-2 sentences: what it does / what it is talking about
    summary_good_for: str                      # 1-2 sentences: what it's good for / key takeaway
    themes: list[str] = []                     # 1-5 general themes (e.g., ["housing-policy", "local-governance"])
    details_markdown: str | None = None        # Optional key steps, claims/evidence, features, materials
    tags: list[str]                            # 2-6 normalized sub-tags scoped to category or global
    mentioned_urls: list[str] = []             # Explicit URLs found in post/comments for this item
    search_query_hint: str | None = None       # e.g., "FastUI Samuel Colvin python github"
    provenance_quote: str | None = None        # Short supporting quote from source
    provenance_timestamp_sec: int | None = None
    resolved_source_url: str | None = None     # Canonical URL found & verified by agent tools
    candidate_urls: list[CandidateUrl] = []    # Up to 3 alternatives when ambiguous
    resolution_confidence: Literal["verified", "likely", "ambiguous", "none"] = "none"

class ExtractionResult(BaseModel):
    items: list[ExtractedItemDraft]            # 0..N atomic items
    source_summary: str                        # 1-sentence summary of the overall post/video
    extractor_model: str                       # Model / CLI identifier used
    agent_trace: list[AgentTraceStep] = []     # Tool calls executed during extraction & research
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd: float | None = None

class ExtractorBackend(Protocol):
    name: str  # "pydantic_ai" | "cli_agent"
    async def extract(
        self,
        source: NormalizedSourceContext,       # Caption, metadata, expanded URLs, transcript/comments handles, user_hint
        collections: list[CollectionSpec],     # Available collections with per-category extraction_instructions
        existing_tags: list[str],              # Top existing tags to encourage taxonomy consistency
        *,
        allow_auto_create_categories: bool = True,
        workflow: ParsingWorkflowConfig | None = None,
    ) -> ExtractionResult: ...
```

### Agent Toolset (`PydanticAIExtractorAgent`)
Bound via `pydantic-ai` `RunContext[AgentToolDeps]` with `UsageLimits(request_limit=workflow.max_agent_turns, tool_calls_limit=workflow.max_tool_calls)`:

| Tool | Purpose | Workflow Gate |
|---|---|---|
| `list_collections_and_instructions()` | Returns all top-level collections, descriptions, custom `extraction_instructions`, and focus fields | Always enabled |
| `search_existing_tags(collection_slug, query)` | Queries existing sub-tags and themes in SQLite to encourage reuse over near-duplicates | Always enabled |
| `read_transcript_slice(start_sec, end_sec)` | Reads a timestamped slice of a long video transcript from `source_artifacts` | Always enabled when transcript exists |
| `search_transcript(query)` | Keyword searches the full transcript and returns matching snippets + timestamps | Always enabled when transcript exists |
| `read_comments(filter, limit)` | Reads pinned, author-reply, or top-liked comments from `source_artifacts` | Always enabled when comments exist |
| `search_github_repos(query)` | Queries GitHub Repository Search API + README snippet (recovers from phonetic caption typos) | Enabled when `source_resolution_mode == "code_repo"` |
| `web_search(query)` | Queries Brave/Tavily/DuckDuckGo for official docs, homepages, or cited primary sources | Enabled when `source_resolution_mode == "code_repo"` or `web` in `search_providers` |
| `fetch_url(url)` | SSRF-safe HTTP fetch & clean text/README extractor to traverse multi-hop links (comment → blog → repo) | Always enabled (SSRF-guarded) |

**CLI Agent Invocation Contract (`CliAgentExtractorBackend`)**:
- Invokes configured command template (default: `claude -p --output-format json --json-schema <ExtractionResult JSON Schema>`) with strict subprocess timeout (default 180s), non-interactive flags, and sanitized environment.
- Passes the prompt + source bundle + per-category instructions via stdin to avoid OS command-line length limits on long transcripts.
- Parses stdout JSON and validates through `ExtractionResult.model_validate(...)`; raises `ExtractionSchemaError` on malformed output so the job queue retries cleanly.

---

## 4. Deterministic Post-Agent URL Verifier Contract (`UrlVerifier`)

```python
class VerificationResult(BaseModel):
    canonical_url: str | None
    confidence: Literal["verified", "likely", "ambiguous", "none"]
    metadata: dict[str, Any] | None = None     # e.g., GitHub stars, language, archived flag
    warning: str | None = None

class UrlVerifier(Protocol):
    async def verify(
        self,
        item: ExtractedItemDraft,
        *,
        mode: Literal["code_repo", "explicit_only", "none"],
    ) -> VerificationResult: ...
```

**Security & Reliability Guarantees**:
- All outbound HTTP calls (both inside the agent's `fetch_url` tool and `UrlVerifier`) pass through `SsrfSafeHttpClient` enforcing `http`/`https`, DNS resolution check rejecting loopback/private/link-local/metadata ranges (`127.0.0.0/8`, `10.0.0.0/8`, `169.254.0.0/16`, `::1`, etc.), max 5 redirects, and 8s connect/read timeout.
- Any agent-proposed URL that returns HTTP 404/unreachable is downgraded from `verified` and flagged `review_status = "needs_review"` so hallucinated links never silently pass as verified.

---

## 5. Notion Sync Publisher Contract (`NotionPublisher`)

```python
class NotionSyncOutcome(BaseModel):
    item_id: str
    action: Literal["created", "updated", "skipped", "failed"]
    notion_page_id: str | None = None
    notion_page_url: str | None = None
    content_hash: str
    error: str | None = None

class NotionPublisher(Protocol):
    async def validate_database(
        self, database_id: str, property_map: dict[str, str]
    ) -> list[str]: ...  # Returns non-fatal schema warnings; raises on invalid auth/missing title property

    async def sync_item(
        self,
        item: KnowledgeItemSyncPayload,
        binding: NotionBindingConfig,
        existing_state: NotionSyncState | None,
        *,
        dry_run: bool = False,
    ) -> NotionSyncOutcome: ...
```

**Idempotency Contract**:
- `content_hash = sha256(canonical_json(synced_fields))`.
- If `existing_state.notion_page_id` exists and `existing_state.last_synced_hash == content_hash`, `sync_item` MUST return `action="skipped"` without calling Notion.
- Rate-limited to ≤ 2.5 requests/second per Notion workspace token with automatic `Retry-After` backoff on HTTP `429`.
