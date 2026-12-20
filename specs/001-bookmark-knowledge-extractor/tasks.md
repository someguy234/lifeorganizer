---

description: "Actionable, dependency-ordered implementation tasks for Centralized Bookmark & Video Knowledge Extractor"
---

# Tasks: Centralized Bookmark & Video Knowledge Extractor

**Input**: Design documents from `/specs/001-bookmark-knowledge-extractor/`

**Prerequisites**: `plan.md`, `spec.md`, `research.md`, `data-model.md`, `contracts/http-api.yaml`, `contracts/cli-and-adapters.md`, `quickstart.md`

**Organization**: Tasks are grouped by user story in priority order (`P1 → P2 → P3`) so each story can be implemented, tested, and demonstrated as an independent increment.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies on incomplete tasks)
- **[Story]**: Maps task to its user story (`US1`–`US7`) from `spec.md`
- Exact file paths and `data-model.md` `Entity.field` citations are included in implementing tasks

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Initialize Python (`uv`) and React/Vite frontend workspaces, dependencies, and developer tooling per `plan.md`.

- [X] T001 Create repository directory layout (`src/lifeorganizer/`, `frontend/`, `config/`, `tests/unit/`, `tests/contract/`, `tests/integration/`) per `plan.md`
- [X] T002 Initialize Python project with `uv` dependencies (`fastapi`, `uvicorn`, `typer`, `sqlalchemy>=2.0`, `alembic`, `pydantic>=2.7`, `pydantic-settings`, `pyyaml`, `httpx`, `yt-dlp`, `youtube-transcript-api`, `trafilatura`, `pydantic-ai`, optional `local-whisper` extra, dev `pytest`/`pytest-asyncio`/`respx`/`ruff`) and `lifeorg` console script in `pyproject.toml`
- [X] T003 [P] Create environment template documenting optional API keys, CLI agent backend, cookie paths, `LIFEORG_ENABLE_AGENT_REACH`, and `auto_create_categories` policy in `.env.example`
- [X] T004 [P] Configure Alembic SQLite migration runner in `alembic.ini`
- [X] T005 [P] Initialize React 19 + Vite + TypeScript + Tailwind CSS + TanStack Query/Table frontend project in `frontend/package.json`, `frontend/vite.config.ts`, `frontend/tsconfig.json`, `frontend/index.html`, and `frontend/src/main.tsx`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core database, migrations, SSRF guard, FastAPI shell, and CLI bootstrap required before ANY user story can execute.

**⚠️ CRITICAL**: Complete all Phase 2 tasks before beginning Phase 3+.

- [X] T006 Implement Pydantic settings loader (DB path, cache dir, AI backend/model defaults, API keys, cookie paths, bearer token, `auto_create_categories` policy, `enable_agent_reach`) in `src/lifeorganizer/config.py`
- [X] T007 Implement SQLite 3 WAL-mode engine, foreign-key PRAGMAs, and async/sync session factory in `src/lifeorganizer/db/engine.py`
- [X] T008 Define SQLAlchemy 2.0 ORM models for all 10 tables in `src/lifeorganizer/db/models.py`, enforcing every field type, default, nullability, uniqueness, index, and FK constraint defined in `data-model.md` for:
  - `parsing_workflows` (`parsing_workflows.id`, `parsing_workflows.slug`, `parsing_workflows.name`, `parsing_workflows.description`, `parsing_workflows.is_default`, `parsing_workflows.fetch_comments`, `parsing_workflows.max_comments`, `parsing_workflows.transcribe_audio`, `parsing_workflows.extractor_backend`, `parsing_workflows.model_override`, `parsing_workflows.max_agent_turns`, `parsing_workflows.max_tool_calls`, `parsing_workflows.allow_multi_item_split`, `parsing_workflows.two_pass_extract`, `parsing_workflows.system_prompt_addendum`, `parsing_workflows.focus_fields_json`, `parsing_workflows.source_resolution_mode`, `parsing_workflows.search_providers_json`, `parsing_workflows.auto_approve_threshold`, `parsing_workflows.auto_sync_notion`, `parsing_workflows.created_at`, `parsing_workflows.updated_at`)
  - `collections` (`collections.id`, `collections.slug`, `collections.name`, `collections.icon`, `collections.description`, `collections.extraction_instructions`, `collections.workflow_id`, `collections.source_resolution_mode`, `collections.auto_created`, `collections.is_builtin`, `collections.default_view`, `collections.sort_order`, `collections.created_at`, `collections.updated_at`)
  - `source_posts` (`source_posts.id`, `source_posts.canonical_url`, `source_posts.submitted_url`, `source_posts.platform`, `source_posts.external_id`, `source_posts.feed_source_id`, `source_posts.author_handle`, `source_posts.author_name`, `source_posts.title`, `source_posts.caption_text`, `source_posts.thumbnail_url`, `source_posts.duration_seconds`, `source_posts.published_at`, `source_posts.fetch_warnings_json`, `source_posts.created_at`, `source_posts.updated_at`)
  - `source_artifacts` (`source_artifacts.id`, `source_artifacts.source_post_id`, `source_artifacts.artifact_type`, `source_artifacts.content_text`, `source_artifacts.structured_json`, `source_artifacts.source_method`, `source_artifacts.created_at`)
  - `ingestion_jobs` (`ingestion_jobs.id`, `ingestion_jobs.source_post_id`, `ingestion_jobs.job_type`, `ingestion_jobs.status`, `ingestion_jobs.priority`, `ingestion_jobs.extractor_backend`, `ingestion_jobs.user_hint`, `ingestion_jobs.suggested_collection_id`, `ingestion_jobs.attempts`, `ingestion_jobs.max_attempts`, `ingestion_jobs.run_after`, `ingestion_jobs.locked_by`, `ingestion_jobs.locked_at`, `ingestion_jobs.last_stage_completed`, `ingestion_jobs.error_code`, `ingestion_jobs.error_message`, `ingestion_jobs.items_extracted_count`, `ingestion_jobs.agent_trace_json`, `ingestion_jobs.input_tokens`, `ingestion_jobs.output_tokens`, `ingestion_jobs.estimated_cost_usd`, `ingestion_jobs.started_at`, `ingestion_jobs.completed_at`, `ingestion_jobs.created_at`, `ingestion_jobs.updated_at`)
  - `knowledge_items` (`knowledge_items.id`, `knowledge_items.source_post_id`, `knowledge_items.collection_id`, `knowledge_items.title`, `knowledge_items.topic`, `knowledge_items.item_type`, `knowledge_items.summary_what`, `knowledge_items.summary_good_for`, `knowledge_items.themes_json`, `knowledge_items.details_markdown`, `knowledge_items.source_url`, `knowledge_items.source_url_confidence`, `knowledge_items.candidate_urls_json`, `knowledge_items.source_url_metadata_json`, `knowledge_items.provenance_quote`, `knowledge_items.provenance_timestamp_sec`, `knowledge_items.review_status`, `knowledge_items.user_notes`, `knowledge_items.item_date`, `knowledge_items.created_at`, `knowledge_items.updated_at`)
  - `tags` & `knowledge_item_tags` (`tags.id`, `tags.slug`, `tags.name`, `tags.collection_id`, `tags.color`, `tags.created_at`, `knowledge_item_tags.knowledge_item_id`, `knowledge_item_tags.tag_id`)
  - `notion_sync_bindings` & `notion_sync_states` (`notion_sync_bindings.id`, `notion_sync_bindings.collection_id`, `notion_sync_bindings.notion_database_id`, `notion_sync_bindings.notion_database_name`, `notion_sync_bindings.property_map_json`, `notion_sync_bindings.sync_mode`, `notion_sync_bindings.enabled`, `notion_sync_bindings.last_schema_check_at`, `notion_sync_bindings.created_at`, `notion_sync_bindings.updated_at`, `notion_sync_states.id`, `notion_sync_states.knowledge_item_id`, `notion_sync_states.binding_id`, `notion_sync_states.notion_page_id`, `notion_sync_states.notion_page_url`, `notion_sync_states.last_synced_hash`, `notion_sync_states.sync_status`, `notion_sync_states.last_error`, `notion_sync_states.last_synced_at`, `notion_sync_states.updated_at`)
  - `feed_sources` (`feed_sources.id`, `feed_sources.name`, `feed_sources.platform`, `feed_sources.config_json`, `feed_sources.default_collection_id`, `feed_sources.poll_interval_minutes`, `feed_sources.cursor`, `feed_sources.enabled`, `feed_sources.last_polled_at`, `feed_sources.last_error`, `feed_sources.created_at`, `feed_sources.updated_at`)
- [X] T009 Implement SQLite FTS5 virtual table creation and index sync helpers for `knowledge_items_fts` (`knowledge_items_fts.knowledge_item_id`, `knowledge_items_fts.title`, `knowledge_items_fts.topic`, `knowledge_items_fts.themes_text`, `knowledge_items_fts.summary_what`, `knowledge_items_fts.summary_good_for`, `knowledge_items_fts.details_markdown`, `knowledge_items_fts.user_notes`, `knowledge_items_fts.tag_names`, `knowledge_items_fts.source_excerpt` per `data-model.md`) in `src/lifeorganizer/db/fts.py`
- [X] T010 Create initial Alembic migration (`env.py` and revision `0001_initial_schema.py`) creating all tables, indexes, `knowledge_items_fts`, and seeding the 4 built-in `parsing_workflows` (`code-discovery`, `commentary-themes`, `tutorial-howto`, `default-general`) and 6 built-in `collections` (`coding`, `tech-utilities`, `politics`, `magic-tricks`, `woodworking`, `conceptual-interesting`) per `data-model.md` in `src/lifeorganizer/db/migrations/`
- [X] T011 [P] Implement `SsrfSafeHttpClient` (HTTP/HTTPS-only, post-DNS private/loopback/link-local IP rejection, max 5 redirects, 8s timeout, tracking-param stripping, canonical URL expansion) in `src/lifeorganizer/resolution/http_safe.py`
- [X] T012 [P] Implement FastAPI application factory, lifespan hooks, DB session & optional bearer-token auth dependencies, and `/api/v1/health` route in `src/lifeorganizer/api/app.py`, `src/lifeorganizer/api/deps.py`, and `src/lifeorganizer/api/routes/health.py`
- [X] T013 [P] Implement Typer CLI entry point with `lifeorg init` and `lifeorg serve` commands (supporting `--json` stdout / stderr errors per `contracts/cli-and-adapters.md`) in `src/lifeorganizer/cli/main.py`

**Checkpoint**: Foundation ready — `uv run lifeorg init` creates & seeds `data/lifeorganizer.db`, and `GET /api/v1/health` returns `200 ok`.

---

## Phase 3: User Story 1 - Capture & Queue Bookmarked Posts and Videos (Priority: P1) 🎯 MVP

**Goal**: Accept URLs from X, Bluesky, Instagram, YouTube, and the web via HTTP API, CLI, and Web UI; canonicalize and deduplicate submissions; durably queue jobs in SQLite with stage checkpointing, non-retryable fail-fast handling, and preserved raw artifacts (`source_artifacts`).

**Independent Test**: Submit URLs from X, Bluesky, Instagram, and YouTube via `POST /api/v1/ingest` and `lifeorg add`, confirm `<2s` `202` queuing, repeat-URL deduplication, raw artifact persistence in `source_artifacts`, and graceful retry on failure without losing fetched artifacts.

### Implementation for User Story 1

- [X] T014 [P] [US1] Define `SourceAdapter` protocol, `Platform`, `FetchedComment`, `TranscriptSegment`, `FetchedSourcePayload`, and `FetchError` (including retryable vs non-retryable codes matching `ingestion_jobs.error_code` in `data-model.md`) in `src/lifeorganizer/adapters/base.py`
- [X] T015 [P] [US1] Implement `YouTubeAdapter` (`youtube-transcript-api` captions with timestamps + `yt-dlp` metadata/bounded top & pinned comments + audio download trigger when captionless) in `src/lifeorganizer/adapters/youtube.py`
- [X] T016 [P] [US1] Implement `InstagramAdapter` (`yt-dlp` Reels/posts metadata, caption, optional `cookies.txt`, best-effort comments with `comments_unavailable` warning, audio extraction via `ffmpeg`) in `src/lifeorganizer/adapters/instagram.py`
- [X] T017 [P] [US1] Implement `BlueskyAdapter` (public ATProto `getPostThread` + handle resolution capturing root post, author thread replies, embeds, quotes, and external links) in `src/lifeorganizer/adapters/bluesky.py`
- [X] T018 [P] [US1] Implement `XAdapter` (FxTwitter JSON primary + X syndication fallback + `yt-dlp` video audio fallback + optional delegation to `AgentReachAdapter` for authenticated threads) in `src/lifeorganizer/adapters/x.py`
- [X] T019 [P] [US1] Implement `WebAdapter` (GitHub repo REST API + README fast-path and `httpx`/`trafilatura` main-article extraction using `SsrfSafeHttpClient`) in `src/lifeorganizer/adapters/web.py`
- [X] T020 [P] [US1] Implement optional `AgentReachAdapter` subprocess wrapper (`agent-reach twitter thread` and `agent-reach read` JSON parsing, mapping `NEED_LOGIN` → `auth_required` and `PLATFORM_BLOCKED` → `platform_blocked` per `contracts/cli-and-adapters.md`) in `src/lifeorganizer/adapters/agent_reach.py`
- [X] T021 [US1] Implement `AdapterRegistry` with pure URL canonicalization (`source_posts.canonical_url`, `source_posts.platform` per `data-model.md`) and optional `agent-reach` fallback routing in `src/lifeorganizer/adapters/registry.py`
- [X] T022 [P] [US1] Implement `TranscriptionBackend` protocol, OpenAI/Groq Whisper API client, and optional `faster-whisper` local backend in `src/lifeorganizer/transcription/base.py`, `src/lifeorganizer/transcription/api_whisper.py`, and `src/lifeorganizer/transcription/local_whisper.py`
- [X] T023 [US1] Implement durable SQLite `JobQueue` (enqueue with canonical-URL deduplication, atomic `UPDATE ... RETURNING` lease claiming, priority ordering, exponential backoff via `ingestion_jobs.run_after`, stale lease recovery via `ingestion_jobs.locked_at`, and fail-fast on non-retryable `ingestion_jobs.error_code` per `data-model.md`) in `src/lifeorganizer/pipeline/queue.py`
- [X] T024 [US1] Implement async stage-checkpointed `Worker` loop (persisting fetched metadata to `source_posts` and raw text/JSON to `source_artifacts` using `source_artifacts.artifact_type` and `source_artifacts.source_method` per `data-model.md`, updating `ingestion_jobs.last_stage_completed` and `ingestion_jobs.status`) in `src/lifeorganizer/pipeline/worker.py`
- [X] T025 [US1] Implement `/api/v1/ingest`, `/api/v1/ingest/batch`, `/api/v1/jobs`, `/api/v1/jobs/{job_id}`, and `/api/v1/jobs/{job_id}/retry` routes matching `contracts/http-api.yaml` (including manual-text fallback and duplicate detection) in `src/lifeorganizer/api/routes/ingest.py`
- [X] T026 [US1] Wire `lifeorg worker`, `lifeorg add`, `lifeorg import`, `lifeorg jobs`, and `lifeorg retry` CLI commands matching `contracts/cli-and-adapters.md` in `src/lifeorganizer/cli/main.py`
- [X] T027 [P] [US1] Build typed frontend API client base plus `QuickCaptureBar.tsx` (single/multi URL paste, hint, backend selector, manual-text fallback) and `JobsQueueView.tsx` (live pipeline status, fetch warnings, one-click retry) in `frontend/src/api/client.ts`, `frontend/src/components/QuickCaptureBar.tsx`, and `frontend/src/components/JobsQueueView.tsx`

**Checkpoint**: User Story 1 is independently functional — URLs from all 4 platforms queue durably, fetch & transcribe into `source_artifacts`, deduplicate repeats, and recover cleanly from failures.

---

## Phase 4: User Story 2 - Multi-Item AI Extraction from Posts, Transcripts, and Comments (Priority: P1)

**Goal**: Run a bounded multi-turn AI extraction agent (`pydantic-ai` default, plus optional `claude -p` CLI agent harness) over preserved `source_artifacts` to split 1 post/video into `1..N` atomic `KnowledgeItem` records with titles, topics, general themes, summaries, top-level categories, sub-tags, provenance, and auditable agent traces.

**Independent Test**: Process a multi-library YouTube transcript, a political commentary post, and a woodworking/magic Reel; verify `1..N` atomic `knowledge_items` are created with populated `topic`, `themes_json`, `summary_what`, `summary_good_for`, sub-tags, and `agent_trace_json`, and verify switching between `pydantic_ai` and `cli_agent` via `/re-extract` produces identical schema-valid items without re-scraping.

### Implementation for User Story 2

- [X] T028 [P] [US2] Define `ExtractorBackend` protocol, `AgentTraceStep`, `ProposedCollection`, `CollectionSpec`, `ExtractedItemDraft`, `ExtractionResult`, and `NormalizedSourceContext` Pydantic contracts (matching `contracts/cli-and-adapters.md` and enforcing `knowledge_items.title`, `knowledge_items.item_type`, `knowledge_items.summary_what`, `knowledge_items.summary_good_for`, `knowledge_items.topic`, `knowledge_items.themes_json` constraints in `data-model.md`) in `src/lifeorganizer/extraction/base.py`
- [X] T029 [P] [US2] Implement extraction system prompt builder injecting existing collections, per-category `collections.extraction_instructions`, workflow `parsing_workflows.system_prompt_addendum` & `parsing_workflows.focus_fields_json` (`data-model.md`), and multi-item / neutral-politics guidance in `src/lifeorganizer/extraction/prompts.py`
- [X] T030 [US2] Implement read & taxonomy agent tools (`list_collections_and_instructions`, `search_existing_tags`, `read_transcript_slice`, `search_transcript`, `read_comments`) with execution timing capture for `agent_trace_json` in `src/lifeorganizer/extraction/tools.py`
- [X] T031 [US2] Implement `PydanticAIExtractorAgent` using `pydantic-ai` with `UsageLimits` bound to `parsing_workflows.max_agent_turns` and `parsing_workflows.max_tool_calls` (`data-model.md`), strict `ExtractionResult` validation, and token/cost telemetry extraction in `src/lifeorganizer/extraction/pydantic_ai_agent.py`
- [X] T032 [P] [US2] Implement `CliAgentExtractorBackend` invoking `claude -p --output-format json --json-schema ...` (stdin prompt delivery, 180s timeout, strict `ExtractionResult` validation, `extraction_schema_error` handling) in `src/lifeorganizer/extraction/cli_agent_extractor.py`
- [X] T033 [US2] Implement `PipelineOrchestrator` connecting fetch → transcribe → extract → persist (`knowledge_items`, normalized `tags` scoped via `tags.collection_id` and `knowledge_item_tags`, FTS5 sync, preserving `approved` items & `knowledge_items.user_notes` on re-extraction per `data-model.md` validation rules, and saving `ingestion_jobs.agent_trace_json`, `ingestion_jobs.input_tokens`, `ingestion_jobs.output_tokens`, `ingestion_jobs.estimated_cost_usd`) in `src/lifeorganizer/pipeline/orchestrator.py`
- [X] T034 [US2] Integrate `PipelineOrchestrator` into `Worker` and add `POST /api/v1/sources/{source_id}/re-extract` plus `agent_trace` / token fields on `GET /api/v1/jobs/{job_id}` in `src/lifeorganizer/pipeline/worker.py` and `src/lifeorganizer/api/routes/ingest.py`
- [X] T035 [P] [US2] Add expandable agent trace & token/cost viewer to `frontend/src/components/JobsQueueView.tsx`

**Checkpoint**: User Stories 1 + 2 deliver full end-to-end capture → fetch/transcribe → multi-item AI extraction (both `pydantic_ai` and `cli_agent`) persisted locally with full trace observability.

---

## Phase 5: User Story 3 - Automated Source URL & Repository Resolution (Priority: P2)

**Goal**: Expand shortened links before extraction, equip the `pydantic-ai` agent with workflow-gated GitHub/web search & SSRF-safe `fetch_url` tools to handle phonetic caption typos and multi-hop links, and run deterministic post-agent verification so ambiguous or unreachable URLs route to `needs_review` with candidate alternatives.

**Independent Test**: Extract a coding library mentioned only phonetically in a transcript (no explicit URL) and a post with a shortened `t.co` link; verify shortened links expand canonically, the agent discovers and inspects the GitHub repo, `UrlVerifier` confirms HTTP 200 and enriches stars/language, and ambiguous matches store `candidate_urls_json` with `review_status = 'needs_review'`.

### Implementation for User Story 3

- [X] T036 [P] [US3] Implement GitHub Repository Search API client (with optional `GITHUB_TOKEN` auth and repo metadata/README fetch) and pluggable web search providers (Brave, Tavily, DuckDuckGo fallback) in `src/lifeorganizer/resolution/search.py`
- [X] T037 [US3] Add workflow-gated research tools (`search_github_repos`, `web_search`, SSRF-safe `fetch_url` with redirect/README/article summary) to `src/lifeorganizer/extraction/tools.py` and register them conditionally on `PydanticAIExtractorAgent` based on effective `source_resolution_mode` (`code_repo` vs `explicit_only` vs `none`) in `src/lifeorganizer/extraction/pydantic_ai_agent.py`
- [X] T038 [US3] Implement deterministic post-agent `UrlVerifier` enforcing `knowledge_items.source_url`, `knowledge_items.source_url_confidence`, `knowledge_items.candidate_urls_json`, `knowledge_items.source_url_metadata_json`, and `knowledge_items.review_status` (`ambiguous` or HTTP 404 → `'needs_review'` per `data-model.md`) in `src/lifeorganizer/resolution/verifier.py`
- [X] T039 [US3] Wire pre-agent explicit-link expansion (`SsrfSafeHttpClient`) and post-agent `UrlVerifier` stage (`resolving` status) into `src/lifeorganizer/pipeline/orchestrator.py`

**Checkpoint**: Coding libraries & tech utilities mentioned by name resolve to verified canonical GitHub/project URLs with enriched metadata; ambiguous matches cleanly surface candidates for 1-click user review.

---

## Phase 6: User Story 4 - Browse, Filter, Search, and Curate the Local Knowledge Database (Priority: P2)

**Goal**: Deliver the Notion-like local workbench with Table and Gallery views per top-level collection, combined multi-sub-tag + theme + FTS5 full-text search (<500ms at 10k items), and inline editing / candidate URL confirmation / review workflows.

**Independent Test**: Seed items across all 6 default collections, switch between Table & Gallery views, combine collection + 2 sub-tags + FTS5 query, edit summary & approve a `needs_review` candidate URL inline, and verify persistence via both UI and `lifeorg search`.

### Implementation for User Story 4

- [X] T040 [US4] Implement `/api/v1/items` (combined collection, `tags` AND/OR, `theme`, `platform`, `review_status`, FTS5 `q` with `bm25` ranking, sorting, pagination) and `/api/v1/items/{item_id}` (`GET`, `PATCH` with inline tag upsert & `data-model.md` validation rules on `knowledge_items.title`, `knowledge_items.source_url`, `knowledge_items.review_status`, `DELETE`) in `src/lifeorganizer/api/routes/items.py`
- [X] T041 [P] [US4] Implement `/api/v1/collections` (`GET` with item counts & Notion binding summary, `POST`) and `/api/v1/tags` (`GET` with optional collection scoping & usage counts) in `src/lifeorganizer/api/routes/taxonomy.py`
- [X] T042 [P] [US4] Wire `lifeorg search [query] --collection --tag --limit --json` CLI command in `src/lifeorganizer/cli/main.py`
- [X] T043 [P] [US4] Build `CollectionSidebar.tsx` (top-level collections with icons/counts/auto-created badges, Review Inbox filter, Jobs Queue & Settings nav) and `FilterToolbar.tsx` (FTS5 search bar, sub-tag & theme pills, platform/review filters, Table/Gallery toggle) in `frontend/src/components/CollectionSidebar.tsx` and `frontend/src/components/FilterToolbar.tsx`
- [X] T044 [P] [US4] Build Notion-style `ItemsTableView.tsx` (Name, Topic/Themes, Summary, Sub-tags, Date, Source URL, Original Post URL using TanStack Table) and `ItemsGalleryView.tsx` (visual cards with thumbnails, badges, sub-tags) in `frontend/src/components/ItemsTableView.tsx` and `frontend/src/components/ItemsGalleryView.tsx`
- [X] T045 [US4] Build `ItemDetailDrawer.tsx` (inline field editing, sub-tag/theme editor, 1-click candidate URL picker for `needs_review` items, approve/archive buttons, provenance quote + `?t=` timestamp deep-link, re-extract trigger) and assemble main workspace routing in `frontend/src/components/ItemDetailDrawer.tsx` and `frontend/src/pages/WorkspacePage.tsx`

**Checkpoint**: Complete local Notion-style knowledge workbench — fast FTS5 + faceted filtering, Table/Gallery views, and inline curation work completely offline on already-extracted items.

---

## Phase 7: User Story 7 - Per-Category Instructions, Auto-Created Categories & Configurable Parsing Workflows (Priority: P2)

**Goal**: Enable per-category `extraction_instructions`, controlled auto-creation of new top-level collections (`auto_create_categories` policy + anti-fragmentation slug dedup + 1-click merge), and declarative `ParsingWorkflow` management editable in the Web UI and via YAML import/export (`config/workflows.yaml`).

**Independent Test**: Add custom `extraction_instructions` to `Woodworking`, export & re-import `config/workflows.yaml`, ingest a bookmark from a novel domain (e.g., Cooking) to verify automatic collection creation with `auto_created=true`, and merge an auto-created collection into another collection cleanly.

### Implementation for User Story 7

- [X] T046 [P] [US7] Define declarative Pydantic schemas for `ParsingWorkflow` CRUD and `workflows.yaml` export/import validation (enforcing `parsing_workflows.*` and `collections.extraction_instructions`, `collections.workflow_id`, `collections.source_resolution_mode` constraints in `data-model.md`) in `src/lifeorganizer/workflows/schemas.py` and create default starter template `config/workflows.yaml`
- [X] T047 [US7] Implement `WorkflowService` (resolving effective workflow per collection, YAML export & transactional validated import, `auto_create_categories` slug normalization + similarity dedup setting `collections.auto_created = true`, and transactional collection merge reassigning `knowledge_items.collection_id` and `tags.collection_id`) in `src/lifeorganizer/workflows/service.py`
- [X] T048 [US7] Integrate `WorkflowService` into `PipelineOrchestrator` (pre-extraction workflow resolution, per-category `extraction_instructions` injection, optional `two_pass_extract` refinement, auto-category creation on `ProposedCollection`, and per-item downstream workflow routing for `source_resolution_mode` & `auto_approve_threshold`) in `src/lifeorganizer/pipeline/orchestrator.py`
- [X] T049 [US7] Implement `/api/v1/workflows` (`GET`, `POST`, `PATCH`, `DELETE`, `GET /export`, `POST /import`) in `src/lifeorganizer/api/routes/workflows.py` and add `PATCH /api/v1/collections/{collection_id}` and `POST /api/v1/collections/{collection_id}/merge` in `src/lifeorganizer/api/routes/taxonomy.py`
- [X] T050 [P] [US7] Wire `lifeorg workflows list|export|import` and `lifeorg collections instruct|merge` CLI commands matching `contracts/cli-and-adapters.md` in `src/lifeorganizer/cli/main.py`
- [X] T051 [P] [US7] Build `WorkflowsAndCategoriesSettings.tsx` (edit per-category `extraction_instructions`, assign/edit parsing workflow stage options & agent turn/tool budgets, review/merge `auto_created` collections, upload/download `workflows.yaml`) in `frontend/src/components/WorkflowsAndCategoriesSettings.tsx`

**Checkpoint**: Users can tune per-category extraction instructions, edit workflows in UI or YAML, let novel topics auto-create collections safely, and merge duplicates without touching code.

---

## Phase 8: User Story 5 - Optional Sync to Notion Databases (Priority: P3)

**Goal**: Provide optional, idempotent Local → Notion publishing mapped per collection (`Name`, `Tags`, `Date`, `URL` + optional `Topic`, `Themes`, `Original Post`, `Summary` properties + rich page body blocks), tracking SHA-256 content hashes and external Notion page IDs with rate-limit throttling and zero impact on local workflows when Notion is disabled or unreachable.

**Independent Test**: Bind local `Coding` collection to a mock/real Notion database, run `--dry-run`, run sync once (creates N pages), re-run immediately (0 created, 0 updated, N skipped), edit 1 item locally and re-sync (updates 1 page in place with 0 duplicates).

### Implementation for User Story 5

- [X] T052 [P] [US5] Implement rate-limited Notion REST API client (≤ 2.5 req/s token bucket, `Retry-After` handling on HTTP 429, `GET /v1/databases/{id}`, `POST /v1/pages`, `PATCH /v1/pages/{id}`, page block replacement) in `src/lifeorganizer/sync/notion_client.py`
- [X] T053 [US5] Implement `NotionPublisher` (remote database schema validator returning non-fatal warnings, flexible property mapper supporting minimal 4-column `Name/Tags/Date/URL` DBs + optional `Topic/Themes/Original Post/Summary`, rich page body block builder, and SHA-256 idempotent sync updating `notion_sync_bindings.*` and `notion_sync_states.*` per `data-model.md`) in `src/lifeorganizer/sync/notion_publisher.py`
- [X] T054 [US5] Implement `/api/v1/notion/bindings` (`GET`, `POST`) and `/api/v1/notion/sync` (`POST` with `dry_run`) in `src/lifeorganizer/api/routes/notion.py`, and hook optional `auto_on_approve` / `auto_all` non-blocking sync marking `dirty` on local edits in `src/lifeorganizer/api/routes/items.py` and `src/lifeorganizer/pipeline/orchestrator.py`
- [X] T055 [P] [US5] Wire `lifeorg sync notion --collection --dry-run --json` CLI command in `src/lifeorganizer/cli/main.py`
- [X] T056 [P] [US5] Build `NotionSyncSettings.tsx` (configure collection → Notion database ID, property map preview, schema warning banner, sync mode selector, manual Sync Now & Dry Run triggers, per-item sync badge in `ItemDetailDrawer.tsx`) in `frontend/src/components/NotionSyncSettings.tsx`

**Checkpoint**: Optional Notion sync publishes curated items idempotently while local DB remains source of truth.

---

## Phase 9: User Story 6 - Automated Bookmark Feed Sync for Open Platforms (Priority: P3)

**Goal**: Support recurring automated polling of YouTube playlists and Bluesky likes/bookmarks plus file import for X/Instagram bookmark exports, feeding newly discovered URLs into the deduplicated ingestion queue.

**Independent Test**: Register a YouTube playlist and a Bluesky feed source, trigger `POST /api/v1/feeds/{id}/poll` and `lifeorg feeds poll`, verify newly discovered URLs enqueue while already-seen URLs are skipped, and import a sample X/IG bookmark JSON/CSV/TXT file via `lifeorg import`.

### Implementation for User Story 6

- [X] T057 [US6] Implement `FeedPoller` (YouTube playlist discovery via `yt-dlp --flat-playlist`, Bluesky likes/bookmarks via authenticated ATProto cursor pagination, plus X/Instagram JSON/CSV/TXT bookmark export URL extractor) persisting `feed_sources.cursor`, `feed_sources.last_polled_at`, `feed_sources.last_error`, and `source_posts.feed_source_id` per `data-model.md` in `src/lifeorganizer/sync/feeds.py`
- [X] T058 [US6] Implement `/api/v1/feeds` (`GET`, `POST`) and `/api/v1/feeds/{feed_id}/poll` (`POST`) routes matching `contracts/http-api.yaml` in `src/lifeorganizer/api/routes/feeds.py`
- [X] T059 [US6] Add periodic feed-polling scheduler loop (respecting `feed_sources.poll_interval_minutes` and `feed_sources.enabled` per `data-model.md`) to `src/lifeorganizer/pipeline/worker.py` and wire `lifeorg feeds poll` in `src/lifeorganizer/cli/main.py`
- [X] T060 [P] [US6] Build Feed Sources management panel (register/toggle YouTube playlist & Bluesky feeds, Poll Now button, bookmark export file upload) in `frontend/src/components/FeedSourcesSettings.tsx`

**Checkpoint**: All 7 user stories are independently functional and integrated through the single local database and queue.

---

## Phase 10: Polish & Cross-Cutting Concerns

**Purpose**: Bundle React SPA into FastAPI single-command runtime, verify automated unit/contract/integration tests, audit security/SSRF boundaries, and validate all `quickstart.md` scenarios.

- [X] T061 Mount compiled Vite SPA static bundle (`frontend/dist`) onto FastAPI with client-side router fallback so `lifeorg serve` serves both API and UI from one process in `src/lifeorganizer/api/app.py`
- [X] T062 [P] Write offline unit tests covering URL canonicalization, `SsrfSafeHttpClient` private-IP/redirect blocking, workflow YAML validation & auto-category slug dedup, and Notion SHA-256 hash idempotency in `tests/unit/test_core.py`
- [X] T063 [P] Write contract tests verifying OpenAPI endpoint shapes (`contracts/http-api.yaml`), `SourceAdapter` payloads, and `PydanticAIExtractorAgent` (`TestModel`/`FunctionModel`) + `CliAgentExtractorBackend` schema compliance in `tests/contract/test_contracts.py`
- [X] T064 [P] Write end-to-end integration tests covering SQLite queue leasing/retry/fail-fast, FTS5 search + multi-sub-tag/theme filtering, mocked multi-item extraction & `UrlVerifier` routing, collection merge, and idempotent Notion sync in `tests/integration/test_pipeline.py`
- [X] T065 [P] Add frontend TypeScript typecheck & Vitest component tests (`QuickCaptureBar`, `ItemsTableView`, `ItemDetailDrawer`) in `frontend/src/__tests__/`
- [X] T066 Run full test suites (`uv run pytest`, `cd frontend && npm run typecheck && npm run test && npm run build`) and execute end-to-end validation scenarios from `specs/001-bookmark-knowledge-extractor/quickstart.md`

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — start immediately.
- **Foundational (Phase 2)**: Depends on Phase 1 — **BLOCKS all user stories** (DB models, migrations, FTS5, SSRF client, FastAPI/CLI shells).
- **US1 (Phase 3 — P1 MVP)**: Depends on Phase 2.
- **US2 (Phase 4 — P1)**: Depends on Phase 2 + US1 (`source_artifacts`, `JobQueue`, `Worker`) for end-to-end execution; agent schemas/prompts/tools (`T028`–`T032`) can be authored in parallel with late US1 tasks.
- **US3 (Phase 5 — P2)**: Depends on US2 (`PydanticAIExtractorAgent`, `extraction/tools.py`, `PipelineOrchestrator`).
- **US4 (Phase 6 — P2)**: Depends on Phase 2 (and benefits from US2 items for realistic UI data, though API & UI can be developed in parallel against seeded fixtures).
- **US7 (Phase 7 — P2)**: Depends on Phase 2 + US2 (`PipelineOrchestrator` prompt & post-extraction hooks).
- **US5 (Phase 8 — P3)**: Depends on Phase 2 + US4/US2 (`knowledge_items` & `collections`); independent of US3/US6.
- **US6 (Phase 9 — P3)**: Depends on US1 (`JobQueue`, `Worker`, `AdapterRegistry`); independent of US4/US5/US7.
- **Polish (Phase 10)**: Depends on all targeted user story phases completing.

### Parallel Opportunities

- **Phase 1**: `T003`, `T004`, `T005` run in parallel after `T001`/`T002`.
- **Phase 2**: `T011`, `T012`, `T013` run in parallel alongside `T008`–`T010`.
- **Phase 3 (US1)**: All 6 platform adapters (`T015`–`T020`) and `TranscriptionBackend` (`T022`) + frontend capture UI (`T027`) run in parallel once `T014` defines `SourceAdapter`.
- **Phase 4 (US2)**: `T028`, `T029`, `T032`, `T035` run in parallel.
- **Phase 6 (US4)**: Backend routes (`T040`, `T041`), CLI search (`T042`), and React views (`T043`, `T044`) run in parallel.
- **Phase 7–9**: US7 (`workflows`), US5 (`notion`), and US6 (`feeds`) touch largely disjoint modules and can be developed in parallel after Phase 4/6.

### Parallel Example: User Story 1 (Platform Adapters)

```bash
# After T014 (adapters/base.py), implement all platform adapters in parallel:
Task: "T015 [P] [US1] Implement YouTubeAdapter in src/lifeorganizer/adapters/youtube.py"
Task: "T016 [P] [US1] Implement InstagramAdapter in src/lifeorganizer/adapters/instagram.py"
Task: "T017 [P] [US1] Implement BlueskyAdapter in src/lifeorganizer/adapters/bluesky.py"
Task: "T018 [P] [US1] Implement XAdapter in src/lifeorganizer/adapters/x.py"
Task: "T019 [P] [US1] Implement WebAdapter in src/lifeorganizer/adapters/web.py"
Task: "T020 [P] [US1] Implement AgentReachAdapter in src/lifeorganizer/adapters/agent_reach.py"
```

---

## Implementation Strategy

### MVP First (Phases 1–4: US1 + US2)

1. Complete Phase 1 (Setup) + Phase 2 (Foundational SQLite/FTS5/FastAPI/CLI).
2. Complete Phase 3 (US1: Capture, Platform Adapters, Whisper Transcription, Durable Queue).
3. Complete Phase 4 (US2: Bounded `pydantic-ai` Extraction Agent + `claude -p` backend + Trace Observability).
4. **STOP & VALIDATE**: Ingest 1 YouTube video, 1 Bluesky post, 1 X post, and 1 Instagram Reel via CLI/API and confirm multi-item structured extraction works end-to-end.

### Incremental Delivery

1. **Increment 1 (MVP)**: Setup + Foundational + US1 + US2 → durable inbox & agentic multi-item extraction.
2. **Increment 2 (Daily Workbench)**: US3 (GitHub/web repo discovery + `UrlVerifier`) + US4 (Notion-style Table/Gallery UI, sub-tag/theme filtering, FTS5 search, inline curation).
3. **Increment 3 (Adaptability)**: US7 (per-category `extraction_instructions`, auto-created collections + merge, declarative `workflows.yaml` + UI editor).
4. **Increment 4 (Ecosystem Sync)**: US5 (idempotent Local → Notion sync) + US6 (YouTube playlist & Bluesky automated feed sync + bookmark file import) + Phase 10 polish & test suite.
