# Research & Architectural Decisions: Centralized Bookmark & Video Knowledge Extractor

**Feature**: `001-bookmark-knowledge-extractor`
**Date**: 2026-12-08

This document resolves all technical unknowns from the feature specification and records key architectural choices, rationale, and rejected alternatives.

---

## 1. Core Application Runtime, Packaging, and Database

- **Decision**: Python 3.12+ monorepo backend (`FastAPI`, `uvicorn`, `Typer` CLI, `SQLAlchemy 2.0`, `Alembic`, `Pydantic v2`) backed by **SQLite** (WAL mode + `FTS5` full-text search) for both the durable ingestion queue and the local knowledge database, paired with a **React + Vite + TypeScript + Tailwind CSS** frontend compiled into static assets served by FastAPI. Python dependencies managed via `uv`.
- **Rationale**:
  - Video/media tooling (`yt-dlp`, `youtube-transcript-api`, `faster-whisper`), clean web scraping (`trafilatura`, `httpx`), and AI/structured-output libraries (`pydantic`, LLM SDKs) are native and mature in Python.
  - `uv` and `ffmpeg` are already installed on the host Linux environment, minimizing bootstrap friction.
  - Using SQLite in WAL mode handles concurrent web reads and background worker writes smoothly for a personal knowledge base (10k–100k items), provides ACID queue leasing/retries without running Redis/Celery/PostgreSQL, and includes `FTS5` for sub-100ms full-text search across titles, summaries, tags, notes, and transcripts.
  - Serving the built React SPA directly from FastAPI yields a single-command local runtime (`lifeorg serve`) while preserving full hot-reload developer ergonomics (`vite dev` + `uvicorn --reload`).
- **Alternatives considered**:
  - *PostgreSQL + Redis + Celery*: Over-engineered for a single-user local-first app; adds Docker/daemon operational overhead with no benefit at personal scale.
  - *Full-stack TypeScript (Next.js / Node)*: Would still need to shell out to Python/`yt-dlp`/Whisper for YouTube/Instagram media and transcription, splitting logic across two runtimes unnecessarily.
  - *Pure Notion as primary database*: Rejected by user — cannot reliably manage ingestion queues, raw transcripts, retry state, deduplication, or offline browsing.

---

## 2. Durable Background Queue & Worker Architecture

- **Decision**: Implement a SQLite-backed durable job queue (`ingestion_jobs` table) with an in-process async worker pool (run inside the FastAPI lifespan or as a standalone `lifeorg worker` process), using atomic `UPDATE ... RETURNING` job claiming, stage-level checkpointing (`fetching` → `transcribing` → `extracting` → `resolving` → `completed`/`needs_review`), exponential backoff retries, and stale-lease recovery on restart.
- **Rationale**:
  - Keeping queue state in the same SQLite database as `source_posts` and `knowledge_items` makes job creation, deduplication, and completion atomic in a single transaction.
  - Stage checkpointing ensures that if AI extraction or URL resolution fails after a 2-minute video transcription, retrying resumes from saved `source_artifacts` without re-downloading or re-transcribing the video.
  - Bounded concurrency (e.g., default 2 workers, per-platform rate spacing) protects against platform throttling and runaway API costs during batch imports.
- **Alternatives considered**:
  - *Celery / Dramatiq / BullMQ*: Requires an external broker (Redis/RabbitMQ).
  - *FastAPI `BackgroundTasks` alone*: In-memory only; loses queued jobs on restart and lacks retry/backoff or visibility.

---

## 3. Platform Source Adapters (YouTube, Instagram, Bluesky, X/Twitter, Web)

- **Decision**: Implement a `SourceAdapter` interface with per-platform adapters that normalize fetched content into a shared `FetchedSourcePayload` (metadata, text/caption, transcript with timestamps, comments, embedded links, thumbnail URL, partial-fetch warnings):
  1. **YouTube (`youtube.com`, `youtu.be`)**:
     - Transcript: `youtube-transcript-api` first (fast, zero media download, supports manual & auto-generated captions with timestamps); fallback to `yt-dlp` subtitles; fallback to audio-only download (`yt-dlp`) + speech-to-text if no captions exist.
     - Metadata & Comments: `yt-dlp` Python API with bounded comment extraction (`max_comments` capped to top ~40 comments + pinned/author replies so fetch completes in seconds).
  2. **Instagram (`instagram.com/reel/...`, `instagram.com/p/...`)**:
     - Metadata, caption, thumbnail, audio/video: `yt-dlp` Python API with optional user-configured Netscape `cookies.txt` path for authenticated access.
     - Transcript: Extract audio track via `yt-dlp` + `ffmpeg` and transcribe via pluggable `TranscriptionBackend` (local `faster-whisper` or OpenAI/Groq Whisper API).
     - Comments: Best-effort via `yt-dlp` comment extraction (when authenticated cookies allow); if blocked or empty, record a non-fatal warning (`comments_unavailable`) and continue with caption + transcript.
  3. **Bluesky (`bsky.app/profile/.../post/...`)**:
     - Public ATProto XRPC endpoint (`https://public.api.bsky.app/xrpc/app.bsky.feed.getPostThread` + `com.atproto.identity.resolveHandle`): free, fast, unauthenticated for public posts; captures the root post, author self-thread replies, quoted posts, external embed link cards, and embedded video playlist URLs (transcribable via `yt-dlp` + Whisper if present).
  4. **X / Twitter (`x.com/.../status/...`, `twitter.com/.../status/...`)**:
     - Layered no-paywall strategy:
       1. Primary: FxTwitter JSON API (`https://api.fxtwitter.com/{user}/status/{id}`) with fallback to X syndication endpoint (`https://cdn.syndication.twimg.com/tweet-result`) — captures full tweet text, long-form notes, expanded links, quote tweets, and media URLs without requiring paid X API tiers.
       2. Video: If tweet includes video media, download audio via `yt-dlp` and run transcription.
       3. Authenticated thread/fallback path: If optional `agent-reach` CLI (`https://github.com/Panniantong/agent-reach`, installed from GitHub, **not** PyPI) is detected on `PATH` and enabled (`LIFEORG_ENABLE_AGENT_REACH=true`), fall back to `agent-reach twitter thread <url>` to retrieve full authenticated tweet threads/replies or login-gated posts; otherwise support user-provided cookies for `yt-dlp` or manual pasted-text ingestion in the UI.
  5. **General Web, GitHub & Extra Platforms (`https://...`)**:
     - GitHub repo URLs (`github.com/<owner>/<repo>`): Query GitHub REST API (`GET /repos/{owner}/{repo}` + README) directly for clean description, topics, language, and stars.
     - Articles/blogs: `httpx` + `trafilatura` for clean main-body extraction and metadata.
     - Optional `AgentReachAdapter` fallback: When `agent-reach` is installed and enabled, route unsupported extra platforms it excels at (e.g., Reddit posts/comments, LinkedIn, Bilibili) or failed web reads to `agent-reach read <url>` (JSON stdout), translating its structured error codes (`NEED_LOGIN`, `PLATFORM_BLOCKED`, `RATE_LIMITED`, `UPSTREAM_BROKEN`) directly into `FetchError` — stopping retries immediately on `auth_required` / `platform_blocked` instead of looping against login walls or captchas.
- **Rationale**:
  - Directly addresses real-world platform constraints (X and Instagram aggressively restrict official bookmark/scraping APIs) while keeping our native zero-browser adapters primary for YouTube (comments + timestamped transcripts), Instagram Reels (single-reel audio transcription + comments), and Bluesky (ATProto), and using `agent-reach` purely where it adds genuine lift (authenticated X threads/replies, Reddit/extra platforms, and optional pairing with `claude -p`).
  - Keeping all raw fetched artifacts in SQLite/local storage decouples scraping from extraction so prompts or models can be re-run freely.
- **Alternatives considered**:
  - *Official X API / Meta Graph API*: X Basic API costs $200/month; Instagram Graph API does not allow reading arbitrary third-party public Reels/comments.
  - *Headless Playwright for every URL*: Slow, heavy memory footprint, fragile to anti-bot detection; better reserved only as an optional user-enabled fallback if ever needed later.

---

## 4. Speech-to-Text Transcription Strategy

- **Decision**: Define a pluggable `TranscriptionBackend` with two implementations:
  1. **API Transcription (Default when API key present)**: OpenAI Whisper / Groq Whisper API (`whisper-1` / `whisper-large-v3-turbo`) — fast (~2–5s for a 60s Reel), near-zero CPU/RAM usage, pennies per hour of audio.
  2. **Local Transcription (`faster-whisper`)**: Runs locally using CTranslate2 (`base`/`small` int8 model) for zero API cost and full privacy; optional dependency group (`uv sync --extra local-whisper`).
  - Only invoked when a video lacks usable subtitle/caption tracks (primarily Instagram Reels and uncaptioned X/YouTube videos).
- **Rationale**: Most YouTube videos already have free caption tracks via `youtube-transcript-api`, so audio transcription is only needed for Reels and captionless videos. Offering both API and local options avoids forcing heavy ML model downloads on first install while still allowing 100% local operation.
- **Alternatives considered**:
  - *Mandatory local Whisper large-v3*: Heavy disk/RAM footprint and slow on CPU-only Linux workstations.
  - *API-only transcription*: Blocks offline/zero-API-cost local setups.

---

## 5. AI Extraction Runtime: Bounded Python Tool-Calling Agent (`pydantic-ai`) + Optional CLI Agent Harness

- **Decision**: Keep media fetching, transcription, durable queueing, and database persistence deterministic in Python, and implement the extraction, categorization, tagging, and source-research step as a **bounded multi-turn tool-calling agent** behind a single `ExtractorBackend` protocol returning a strictly validated Pydantic `ExtractionResult`:
  1. **`PydanticAIExtractorAgent` (Default — `pydantic-ai`)**:
     - Runs a bounded multi-turn tool-calling agent loop (`UsageLimits(request_limit=max_agent_turns, tool_calls_limit=max_tool_calls)`) over any supported LLM provider (`anthropic`, `openai`, `openrouter`, `gemini`, etc.).
     - Equipped with explicit, workflow-gated tools:
       - `list_collections_and_instructions()` — reads current top-level collections, descriptions, and custom `extraction_instructions`.
       - `search_existing_tags(collection_slug, query)` — queries existing sub-tags so the agent reuses established taxonomy labels instead of creating duplicates.
       - `read_transcript_slice(start_sec, end_sec)` & `search_transcript(query)` — navigates long (1–3 hour) video transcripts without overflowing prompt windows or losing timestamps.
       - `read_comments(filter, limit)` — inspects pinned, author, and top-liked comments for links, tool names, or corrections.
       - `search_github_repos(query)` — queries GitHub Repository Search API (enabled when workflow allows `code_repo` discovery) so the agent can retry queries when auto-captions contain phonetic typos (e.g., `"pie-dantic fast UI"` → `pydantic/FastUI`).
       - `web_search(query)` — queries Brave/Tavily/DuckDuckGo to locate official homepages, docs, or cited primary political reports/bills.
       - `fetch_url(url)` — SSRF-safe link expander and page/README reader to follow multi-hop link trails (e.g., pinned comment → Linktree/blog → GitHub repo) and verify candidate matches.
     - Persists an auditable `agent_trace_json` (tool calls, arguments, short results) plus token counts and estimated cost onto the `IngestionJob`.
  2. **`CliAgentExtractorBackend` (Alternate — `claude -p` / Cursor CLI)**:
     - Invokes a configured local CLI agent subprocess (`claude -p --output-format json --json-schema <schema>`) passing the normalized source bundle and collection instructions on stdin, letting the CLI agent run its own native tool loop and validating stdout against the exact same `ExtractionResult` schema.
- **Rationale**:
  - A single 1-shot LLM call fails on real bookmarks requiring detective work (phonetic transcription errors, multi-hop pinned-comment links, verifying whether a GitHub repo actually matches what the speaker described, or inspecting long transcripts selectively).
  - `pydantic-ai` gives full multi-turn agent reasoning, strict schema enforcement, turn/cost caps, provider neutrality, and deterministic offline testing (`TestModel`/`FunctionModel`) without heavy framework lock-in.
  - Preserving `CliAgentExtractorBackend` lets the user run jobs against an existing Claude Code subscription (`claude` already installed locally) whenever desired.
- **Alternatives considered**:
  - *Single 1-shot LLM call + fixed search/rank pipeline*: Cannot iteratively recover from phonetic auto-caption errors or follow multi-hop links (comment → blog → repo).
  - *Claude Agent SDK / `claude -p` only*: Ties the entire app to a single vendor/CLI runtime and makes deterministic offline testing harder.
  - *LangGraph / CrewAI*: Heavier framework abstraction and boilerplate than needed for a focused single-agent tool loop with strict Pydantic output.

---

## 6. Automated Source URL & GitHub Repo Verification

- **Decision**: Combine **agent-driven iterative discovery** (`search_github_repos`, `web_search`, `fetch_url` tools inside the agent loop, gated by the collection/workflow's `source_resolution_mode`) with a **deterministic post-agent `UrlVerifier`** pass:
  1. **Deterministic Explicit Link Pre-Expansion**: Before the agent runs, extract URLs from post text, video description, and pinned/author comments, expand shorteners (`t.co`, `bit.ly`, `youtu.be`) through the SSRF-safe HTTP client (HTTP/HTTPS only, reject RFC1918/loopback/link-local/metadata IPs after DNS resolution, max 5 redirects, 8s timeout), strip tracking params, and pass expanded URLs directly in the agent's initial context.
  2. **Agentic Iterative Discovery (`code_repo` mode)**: For coding libraries and tech utilities lacking an explicit repo URL, the agent uses `search_github_repos`, `web_search`, and `fetch_url` (e.g., inspecting candidate READMEs or following a blog post linked in the pinned comment) to handle phonetic transcript typos and confirm the exact project match, outputting `resolved_source_url`, `resolution_confidence` (`verified`, `likely`, `ambiguous`, `none`), and up to 3 `candidate_urls` when uncertain.
  3. **Deterministic Post-Agent Verification (`UrlVerifier`)**: Canonicalizes every URL emitted by the agent (`github.com/<owner>/<repo>`), confirms live reachability (preventing hallucinated 404 URLs from ever being marked `verified`), fetches GitHub repo metadata (`stars`, `language`, `license`, `archived`), and automatically routes `ambiguous` or unreachable URLs to `review_status = 'needs_review'`.
- **Rationale**: Letting the agent iterate on search queries and READMEs solves the hardest real-world failure modes, while the deterministic `UrlVerifier` guarantees zero hallucinated or dead URLs sneak into the database as verified.
- **Alternatives considered**:
  - *Trusting agent-returned URLs without deterministic HTTP verification*: Risks occasional hallucinated or stale links slipping through.
  - *Non-agentic single search query per item*: Fails whenever video captions misspell a library name or hide the repo behind an intermediate link.

---

## 7. Optional Notion Sync Architecture

- **Decision**: One-way, idempotent **Local → Notion** publisher using the official Notion REST API (`2022-06-28` / current stable version via `httpx`), configured per `Collection` via `notion_sync_bindings` (target `database_id`, customizable property name map, sync mode: `manual` or `auto_on_approve`).
  - **Default Property Mapping** (compatible with user's existing `Coding` and `Conceptual - Interesting` Notion databases):
    - `Name` (title) ← `item.title`
    - `Tags` (multi_select) ← `item.tags` (sub-tags)
    - `Date` (date) ← `source_post.published_at ?? item.created_at`
    - `URL` (url) ← `item.source_url ?? source_post.canonical_url`
    - Optional mapped properties (populated only if present in target Notion DB schema, discovered via `GET /v1/databases/{id}`): `Topic` (rich_text), `Themes` (multi_select), `Original Post` (url), `Summary` (rich_text), `Item Type` (select), `Confidence` (select).
  - **Rich Page Body**: Every synced Notion page also receives clean structured body blocks (Topic, General Themes, Summary: What it does / what it's talking about & key takeaway, Source URL, Original Post URL + Author, Key Notes/Timestamp, Extracted Metadata) so zero detail is lost even on minimal 4-column Notion databases.
  - **Idempotency & Rate Limiting**: Store `notion_page_id` and `last_synced_hash` (SHA-256 of canonical synced payload) in `notion_sync_state`. Skip unchanged items; update in place (`PATCH /v1/pages/{id}` + block replace) when local edits change the hash; throttle to ≤ 2.5 req/s with `Retry-After` handling on HTTP 429.
- **Rationale**: Matches the user's exact existing Notion database layout from the screenshots while adding rich summaries and both URLs safely, keeping the local SQLite DB as the undisputed source of truth.
- **Alternatives considered**:
  - *Two-way Notion sync*: High conflict-resolution complexity for minimal gain when local UI is the primary curation workspace.
  - *Notion MCP-only sync*: Requires an active MCP client session; direct Notion API works in unattended background workers and CLI commands.

---

## 8. Capture & Feed Sync Entry Points

- **Decision**:
  1. **Primary Capture (All Platforms)**:
     - Local Web UI quick-add bar (single URL, multi-URL paste, optional hint/collection, or manual raw-text fallback).
     - Authenticated-optional local HTTP endpoint (`POST /api/v1/ingest`) with optional static bearer token for LAN/Tailscale access — directly callable from **iOS Shortcuts**, **Android HTTP Share**, **browser bookmarklet**, and the **`lifeorg add <url>` CLI**.
  2. **Optional Automated Feed Sync (`feed_sources`)**:
     - **YouTube Playlists** (e.g., an unlisted "To Extract" playlist or Watch Later export): Polled via `yt-dlp --flat-playlist` on schedule or manual trigger.
     - **Bluesky Likes / Bookmarks**: Polled via ATProto API (`app.bsky.feed.getActorLikes` / bookmarks endpoint with user app password).
     - **X & Instagram Batch Import**: File upload / CLI import (`lifeorg import <file.json|csv|txt>`) accepting standard browser bookmark exports or newline-separated URL lists.
- **Rationale**: iOS/Android share sheet → HTTP endpoint + browser bookmarklet eliminates the need to bookmark inside walled-garden apps in the first place, while playlist/Bluesky polling and batch import smoothly migrate existing bookmarks.
- **Alternatives considered**:
  - *Custom Chrome Extension in v1*: Adds Chrome Web Store/manifest packaging overhead when a 10-line bookmarklet + Web UI + iOS Shortcut covers desktop and mobile immediately; extension can be added later against the exact same `POST /api/v1/ingest` API.

---

## 9. Configurable Parsing Workflows, Per-Category Instructions & Auto-Category Creation

- **Decision**:
  1. **Declarative `ParsingWorkflow` Registry (SQLite + UI + YAML sync)**:
     - Store workflows in a `parsing_workflows` SQLite table seeded from built-in presets (`code-discovery`, `commentary-themes`, `tutorial-howto`, `default-general`) and linked to `collections.workflow_id`.
     - Expose full CRUD in a dedicated Web UI **"Workflows & Categories"** page AND support declarative YAML import/export (`config/workflows.yaml` via `lifeorg workflows export` / `lifeorg workflows import --apply` or optional sync-on-startup). Users get both point-and-click editing and git-trackable YAML configuration.
  2. **Per-Category `extraction_instructions` + Two-Stage Workflow Execution**:
     - Every `Collection` stores a free-text `extraction_instructions` field (e.g., for `Politics`: *"Focus on core policy topic, neutral summary of claims/arguments, general themes, and cited primary sources"*; for `Woodworking`: *"List tools, wood species/materials, joinery techniques, and key steps"*).
     - During Stage 1 (Fetch & Extract): If the user pre-selected a collection, the orchestrator uses that collection's workflow settings (comment limit, transcription mode, backend/model override, instructions) immediately. Otherwise, it runs with the global default fetch workflow and injects all existing collections' descriptions and concise `extraction_instructions` into the extraction prompt. If an extracted item lands in a collection with a specialized `two_pass_extract = true` workflow or custom `model_override`, the orchestrator runs a focused refinement pass using that collection's workflow.
     - During Stage 2 (Per-Item Downstream Routing): Each extracted item executes its assigned collection's workflow rules (`source_resolution_mode`, `search_providers`, `auto_approve_threshold`, `auto_sync_notion`) — so even a single mixed-topic video can route a coding item to GitHub search and a political item to theme/primary-source extraction independently.
  3. **Controlled Auto-Category Creation + Merge**:
     - Controlled by a configurable policy (`auto_create_categories`: `enabled` | `review_required` | `disabled`, default `enabled`).
     - The `ExtractionResult` schema allows an item to reference an existing `collection_slug` OR emit `proposed_collection: {slug, name, icon, description, suggested_instructions}` when no existing collection fits well.
     - Before creating a new collection, the orchestrator normalizes the slug and checks exact/fuzzy similarity against existing slugs/names to prevent fragmentation; newly created collections inherit the `default-general` workflow, are tagged `auto_created = true` in the sidebar, and can be edited, assigned a different workflow, or merged into another collection (`POST /api/v1/collections/{id}/merge`) in one click.
- **Rationale**:
  - Makes the system genuinely adaptable to any future interest without writing code, while avoiding the common pitfall of uncontrolled LLM category sprawl.
  - Dual UI + YAML configuration serves both quick interactive tweaking and reproducible dotfiles/version control.
- **Alternatives considered**:
  - *YAML-only config without DB persistence*: Forces server restarts or file edits for quick prompt tweaks and breaks UI inline editing of auto-created categories.
  - *Hardcoded Python classes per category*: Violates extensibility — auto-created categories couldn't be customized without editing Python source code.
  - *Full visual DAG workflow builder (Node-RED / n8n style)*: Massive UI complexity for a linear 5-stage pipeline; declarative stage options + custom instructions deliver 95% of the power at 10% of the complexity.
