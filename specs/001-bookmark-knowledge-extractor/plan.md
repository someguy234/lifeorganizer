# Implementation Plan: Centralized Bookmark & Video Knowledge Extractor

**Branch**: `001-bookmark-knowledge-extractor` | **Date**: 2026-12-08 | **Spec**: [spec.md](./spec.md)

**Input**: Feature specification from `/specs/001-bookmark-knowledge-extractor/spec.md`

## Summary

Build a local-first personal knowledge ingestion and curation application (**LifeOrganizer**) backed by its own SQLite database (WAL mode + FTS5) for durable ingestion queueing, raw artifact preservation, and structured knowledge storage, with a Notion-style Table/Gallery web UI, CLI, and optional idempotent Local → Notion database sync. Deterministic Python adapters fetch and cache raw content (captions, transcripts via captions or Whisper, and comments) from X, Bluesky, Instagram, YouTube, and the web; a **bounded tool-using AI extraction agent** (`pydantic-ai` multi-turn tool loop by default, with an optional `claude -p` CLI agent harness backend) then reads those artifacts, inspects your existing categories, per-category instructions, and sub-tags, iteratively searches GitHub/the web and follows multi-hop links to verify repos or primary sources, and emits strictly validated `1..N` atomic `KnowledgeItem` records ready for local browsing and optional Notion sync.

## Technical Context

**Language/Version**: Python 3.12+ (backend, worker, CLI managed with `uv`) + TypeScript 5.x / React 19 (web UI built with Vite)

**Primary Dependencies**:
- Backend: `fastapi`, `uvicorn`, `typer`, `sqlalchemy>=2.0`, `alembic`, `pydantic>=2.7`, `pydantic-settings`, `pyyaml`, `httpx`, `yt-dlp`, `youtube-transcript-api`, `trafilatura`
- Optional External CLI Fallback: `agent-reach` (installed from GitHub, auto-detected on `PATH` when enabled) for authenticated X threads/replies and extra platforms (Reddit, LinkedIn, etc.)
- AI Agent & Transcription: `pydantic-ai` (provider-agnostic bounded multi-turn tool-calling agent supporting Anthropic, OpenAI, OpenRouter, Gemini, etc.), optional subprocess backend for local `claude -p` / Cursor CLI agent harness, Whisper API client + optional `faster-whisper` (`--extra local-whisper`)
- Frontend: `react`, `react-dom`, `vite`, `tailwindcss`, `@tanstack/react-query`, `@tanstack/react-table`, `lucide-react`

**Storage**: Single-file SQLite 3 database (`data/lifeorganizer.db`) in WAL mode with `FTS5` virtual table for full-text search, SQLite-backed durable job queue (`ingestion_jobs`), and local cache directory (`data/cache/`) for temporary audio/thumbnails

**Testing**: `pytest`, `pytest-asyncio`, `respx` (HTTP mocking), `httpx.AsyncClient` (FastAPI contract/integration tests), plus `vitest` + `tsc --noEmit` for frontend

**Target Platform**: Single-user Linux workstation / self-hosted home server (with optional LAN/Tailscale access for mobile share-sheet capture via bearer token)

**Project Type**: Local-first web application (Python FastAPI backend + embedded worker + Typer CLI + compiled React SPA served from FastAPI)

**Performance Goals**:
- URL capture (`POST /api/v1/ingest`) responds in < 2s (typically < 100ms) after durable queue insert
- Local FTS5 + multi-tag + collection queries return in < 500ms at 10,000+ items
- Bounded background worker concurrency (default 2 concurrent jobs) with per-platform pacing and Notion sync throttled to ≤ 2.5 req/s

**Constraints**:
- Zero external infrastructure daemons required (no Docker, Redis, or Postgres needed for local run)
- Graceful degradation when platforms block comments/captions or require auth cookies
- SSRF-safe outbound HTTP client for all URL fetching and redirect expansion (HTTP/HTTPS only, reject private/loopback/link-local IPs, max 5 hops, 8s timeout)
- Local database is always source of truth; Notion sync is strictly optional and idempotent

**Scale/Scope**: Personal knowledge archive targeting 1,000–50,000 `KnowledgeItem` records, 6 default top-level collections (`Coding`, `Tech Utilities`, `Politics`, `Magic Tricks`, `Woodworking`, `Conceptual - Interesting`) + user-defined collections and category-scoped sub-tags, 4 social/video platforms + general web URLs, single-user concurrency

## AI Extraction Agent Architecture

To handle messy real-world bookmarks — phonetic auto-caption typos (e.g., `"pie-dantic fast UI"`), multi-hop link trails (pinned comment → Linktree/blog → GitHub repo), 2-hour video transcripts, and consistent reuse of your taxonomy — the pipeline cleanly splits **deterministic engineering** from a **bounded multi-turn AI agent**:

```text
[Deterministic Python]                             [Bounded AI Agent Loop]
URL submit -> SQLite Job Queue                     PydanticAIExtractorAgent (default)
  -> SourceAdapter (yt-dlp / ATProto / FxTwitter)    OR CliAgentExtractorBackend (claude -p)
  -> TranscriptionBackend (captions / Whisper)       Tools (workflow-gated & SSRF-safe):
  -> Save raw SourceArtifacts in SQLite               • list_collections_and_instructions()
                                                      • search_existing_tags(collection, query)
                                                      • read_transcript_slice(start_sec, end_sec)
                                                      • read_comments(filter, limit)
                                                      • search_github_repos(query)
                                                      • web_search(query)
                                                      • fetch_url(url)  [redirect/README/article check]
                                                     Output: Strict ExtractionResult (1..N items)
                                                     Trace: tool calls + token usage saved on Job
                                                             │
[Deterministic Python]                                       ▼
Auto-create collection (if enabled) -> Persist KnowledgeItems + FTS5 -> Optional Notion Sync
```

- **Why `pydantic-ai` as default agent runtime**: Native multi-turn tool calling, strict Pydantic structured output validation with automatic retry, provider-agnostic model switching (Anthropic, OpenAI, OpenRouter, Gemini, local models), built-in request/turn usage limits (`UsageLimits(request_limit=max_agent_turns, tool_calls_limit=max_tool_calls)`), and deterministic `TestModel`/`FunctionModel` testing without network calls.
- **Why keep `claude -p` (`CliAgentExtractorBackend`) as an alternate backend**: Lets you run jobs through your existing Claude Code subscription using the exact same `ExtractionResult` JSON schema contract.
- **Guardrails & Observability**: Every `ParsingWorkflow` configures `max_agent_turns` (default `10`), `max_tool_calls` (default `15`), and workflow-gated tool permissions (e.g., `search_github_repos` only active for `code_repo` workflows). Full tool-call traces, token counts, and estimated cost are stored on `ingestion_jobs` and viewable in the UI for debugging.

## Constitution Check

*GATE: Evaluated before Phase 0 research and re-evaluated after Phase 1 design.*

> **Note**: `.specify/memory/constitution.md` currently contains the unfilled Spec Kit starter template (no project-specific constitution has been ratified yet). Until `/speckit-constitution` is run to ratify project-specific rules, this plan enforces baseline engineering quality gates aligned with the template principles and feature spec:

| Gate | Pre-Research Status | Post-Design Status | Verification |
|---|---|---|---|
| **Modular Library Boundaries** | PASS | PASS | Core ingestion, adapters, AI extractors, URL resolver, and Notion publisher live in isolated Python modules with explicit Protocol contracts ([contracts/cli-and-adapters.md](./contracts/cli-and-adapters.md)) independent of FastAPI/UI. |
| **CLI + HTTP API Parity** | PASS | PASS | Every core workflow (init, add, import, jobs, retry, search, Notion sync, feed poll) is exposed via both `lifeorg` CLI (with `--json` output) and versioned `/api/v1/*` HTTP endpoints ([contracts/http-api.yaml](./contracts/http-api.yaml)). |
| **Testability & Contract Isolation** | PASS | PASS | All external dependencies (X, Bluesky, IG, YouTube, LLM APIs, CLI agent subprocess, GitHub/web search, Notion API) sit behind injectable Protocol interfaces enabling deterministic offline unit/contract/integration tests. |
| **Simplicity & Minimal Infrastructure** | PASS | PASS | Single SQLite file handles knowledge storage, FTS5 search, and durable job queue; React frontend compiles into static assets served by FastAPI for a single-command `lifeorg serve` runtime. |
| **Security & Secret Hygiene** | PASS | PASS | API keys/cookies stay in env/local config (never stored in SQLite `feed_sources.config_json` or logs); SSRF-safe HTTP client guards all URL expansion/scraping; optional bearer token protects LAN capture endpoint. |

No unjustified gate violations exist.

## Project Structure

### Documentation (this feature)

```text
specs/001-bookmark-knowledge-extractor/
├── spec.md                       # Feature specification
├── plan.md                       # This file (/speckit-plan output)
├── research.md                   # Phase 0 architectural decisions & trade-offs
├── data-model.md                 # Phase 1 SQLite entities, FTS5, & job state machine
├── quickstart.md                 # Phase 1 setup & end-to-end validation guide
├── contracts/
│   ├── http-api.yaml             # OpenAPI 3.1 REST API contract
│   └── cli-and-adapters.md       # CLI command schema & Python Protocol contracts
└── tasks.md                      # Phase 2 output (/speckit-tasks - not created here)
```

### Source Code (repository root)

```text
pyproject.toml                    # uv-managed Python project, lifeorg console script
alembic.ini                       # SQLite migration config
.env.example                      # Documented optional API keys & backend settings
config/workflows.yaml             # Optional human-editable declarative workflows & category instructions

src/lifeorganizer/
├── __init__.py
├── config.py                     # Pydantic Settings (DB path, AI backend, auto_create_categories, keys, cookies)
├── db/
│   ├── engine.py                 # SQLite WAL engine, PRAGMAs, session factory
│   ├── models.py                 # SQLAlchemy 2.0 ORM models (all 10 entities incl. parsing_workflows)
│   ├── fts.py                    # FTS5 virtual table & sync helpers
│   └── migrations/               # Alembic migrations + preset workflows & default collection seed
├── workflows/
│   ├── schemas.py                # Declarative ParsingWorkflow & YAML import/export Pydantic models
│   └── service.py                # Workflow resolution, YAML sync, auto-category creation & merge logic
├── adapters/
│   ├── base.py                   # SourceAdapter Protocol, FetchedSourcePayload, FetchError
│   ├── registry.py               # URL canonicalizer & platform router (with optional agent-reach fallback)
│   ├── youtube.py                # youtube-transcript-api + yt-dlp metadata/comments
│   ├── instagram.py              # yt-dlp + optional cookies + audio extraction
│   ├── bluesky.py                # Public ATProto getPostThread + embed/reply extraction
│   ├── x.py                      # FxTwitter / syndication + yt-dlp video + optional agent-reach thread fallback
│   ├── web.py                    # GitHub repo API fast-path + trafilatura articles
│   └── agent_reach.py            # Optional agent-reach CLI subprocess adapter (X threads, Reddit/extra platforms)
├── transcription/
│   ├── base.py                   # TranscriptionBackend Protocol
│   ├── api_whisper.py            # OpenAI / Groq Whisper API client
│   └── local_whisper.py          # Optional faster-whisper local backend
├── extraction/
│   ├── base.py                   # ExtractorBackend Protocol, ExtractionResult & AgentTrace schemas
│   ├── prompts.py                # System prompt builder (injecting per-category instructions & workflow rules)
│   ├── tools.py                  # Agent toolset (taxonomy lookup, transcript slice, comments, GitHub/web search, fetch_url)
│   ├── pydantic_ai_agent.py      # Default bounded multi-turn tool-calling agent (pydantic-ai)
│   └── cli_agent_extractor.py    # Alternate local CLI agent harness backend (claude -p / Cursor CLI)
├── resolution/
│   ├── http_safe.py              # SSRF-safe HTTP client & redirect canonicalizer (used by fetch_url & resolver)
│   ├── search.py                 # GitHub Search API + Brave/Tavily/DDG search providers (backing agent tools)
│   └── verifier.py               # Post-agent deterministic URL canonicalization, reachability check & GitHub metadata enrichment
├── pipeline/
│   ├── queue.py                  # Durable SQLite job queue (claim, backoff, stale lease recovery)
│   ├── worker.py                 # Async stage-checkpointed worker loop
│   └── orchestrator.py           # End-to-end fetch -> transcribe -> extract -> resolve -> persist
├── sync/
│   ├── notion_client.py          # Rate-limited Notion REST API client
│   ├── notion_publisher.py       # Schema validator, block builder, idempotent hash sync
│   └── feeds.py                  # YouTube playlist & Bluesky feed pollers + file import parser
├── api/
│   ├── app.py                    # FastAPI factory, lifespan worker, static SPA mount
│   ├── deps.py                   # DB session & bearer-auth dependencies
│   └── routes/
│       ├── health.py
│       ├── ingest.py             # /ingest, /ingest/batch, /jobs, /sources/{id}/re-extract
│       ├── items.py              # /items FTS5 search, filter, detail, inline patch, delete
│       ├── taxonomy.py           # /collections (incl. instructions & merge), /tags
│       ├── workflows.py          # /workflows CRUD + YAML /export & /import
│       ├── notion.py             # /notion/bindings, /notion/sync
│       └── feeds.py              # /feeds, /feeds/{id}/poll
└── cli/
    └── main.py                   # Typer CLI (lifeorg init|serve|worker|add|import|jobs|retry|search|sync|feeds|workflows|collections)

frontend/
├── package.json
├── vite.config.ts
├── tsconfig.json
├── index.html
└── src/
    ├── main.tsx
    ├── api/                      # Typed fetch client matching contracts/http-api.yaml
    ├── components/
    │   ├── QuickCaptureBar.tsx   # Paste URL(s), hint, backend selector, manual text fallback
    │   ├── CollectionSidebar.tsx # Top-level collections (w/ auto-created badges), Review Queue, Jobs, Settings
    │   ├── FilterToolbar.tsx     # Full-text search, sub-tag & theme pills, platform/status filters, Table|Gallery toggle
    │   ├── ItemsTableView.tsx    # Notion-like table (Name, Topic/Themes, Summary, Sub-tags, Date, Source URL, Post URL)
    │   ├── ItemsGalleryView.tsx  # Visual card gallery with thumbnails, sub-tags, repo/theme badges
    │   ├── ItemDetailDrawer.tsx  # Inline edit, candidate URL picker, transcript/quote provenance, Notion sync button
    │   ├── JobsQueueView.tsx     # Live job pipeline status, warnings, one-click retry
    │   ├── WorkflowsAndCategoriesSettings.tsx # Edit per-category instructions, assign/edit workflows, merge auto-categories, YAML import/export
    │   └── NotionSyncSettings.tsx# Collection -> Notion DB mapping, schema validation, sync trigger
    └── pages/

tests/
├── unit/                         # URL canonicalization, SSRF guard, chunker, hash idempotency
├── contract/                     # Adapter payloads, ExtractionResult schema, OpenAPI endpoint shapes
└── integration/                  # SQLite queue lifecycle, FTS5 search, mocked E2E pipeline & Notion sync
```

**Structure Decision**: Single repository with a Python package (`src/lifeorganizer`) and a co-located React SPA (`frontend/`) built into static assets served by FastAPI. This avoids multi-repo friction while maintaining a clean separation between backend domain libraries, HTTP/CLI interfaces, and the Notion-style web UI.

## Complexity Tracking

No Constitution violations requiring justification. The two minor areas of intentional modularity — pluggable `ExtractorBackend` (API + CLI agent) and pluggable `SourceAdapter` (4 platforms + web) — are directly required by FR-004 and FR-007 in [spec.md](./spec.md) and kept lightweight via simple Python `Protocol` interfaces without dynamic plugin loaders or external message brokers.
