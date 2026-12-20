# Quickstart & End-to-End Validation Guide

**Feature**: `001-bookmark-knowledge-extractor`

This guide documents how to set up, run, and validate the Centralized Bookmark & Video Knowledge Extractor end-to-end once implemented. Refer to [data-model.md](./data-model.md) for entity definitions and [contracts/](./contracts/) for API/CLI schemas.

---

## Prerequisites

- **Python 3.12+** and **`uv`** (already installed at `/home/matt/.local/bin/uv`)
- **Node.js 20+** and **`npm`** (for building/running the React frontend)
- **`ffmpeg`** (already installed at `/usr/bin/ffmpeg`; required for Instagram/video audio extraction)
- **One AI extraction backend**:
  - *Option A (Direct API)*: `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` (+ optional `BRAVE_SEARCH_API_KEY` or `TAVILY_API_KEY`, optional `GITHUB_TOKEN`)
  - *Option B (Local CLI Agent Harness)*: Authenticated `claude` CLI (already installed at `/home/matt/.local/bin/claude`) with `LIFEORG_EXTRACTOR_BACKEND=cli_agent`
- **Optional**:
  - `OPENAI_API_KEY` or `GROQ_API_KEY` for API audio transcription (or `uv sync --extra local-whisper` for offline `faster-whisper`)
  - `NOTION_API_KEY` for optional Notion database sync
  - Netscape `cookies.txt` path (`LIFEORG_INSTAGRAM_COOKIES_FILE`) for authenticated Instagram Reels/comment fetching
  - Optional `agent-reach` CLI (installed from `https://github.com/Panniantong/agent-reach`, **not** PyPI) with `LIFEORG_ENABLE_AGENT_REACH=true` for authenticated X thread/reply fallback and extra platforms (Reddit, LinkedIn, etc.)

---

## Setup Commands

```bash
# 1. Install backend dependencies and initialize database
uv sync
uv run lifeorg init

# 2. Install & build frontend static bundle
cd frontend && npm install && npm run build && cd ..

# 3. Configure environment (.env)
cp .env.example .env
# Set either ANTHROPIC_API_KEY / OPENAI_API_KEY OR LIFEORG_EXTRACTOR_BACKEND=cli_agent
```

---

## Running Locally

```bash
# Single-command production-style local server (FastAPI + React UI + background worker)
uv run lifeorg serve
# Open http://127.0.0.1:8765

# Development mode (hot-reload API + Vite dev server in separate terminals)
uv run uvicorn lifeorganizer.api.app:create_app --factory --reload --port 8765
cd frontend && npm run dev
```

---

## End-to-End Validation Scenarios

### Scenario 1 — Multi-Item YouTube Video Extraction & Repo Discovery (US1, US2, US3)
1. Submit a YouTube video mentioning multiple coding libraries/tools without pasting every GitHub link in the description:
   ```bash
   uv run lifeorg add "https://www.youtube.com/watch?v=<video_id>" --wait --json
   ```
2. **Expected outcome**:
   - Job transitions `queued → fetching → extracting → resolving → completed` (or `needs_review` if any repo is ambiguous).
   - `source_artifacts` stores both `transcript` and `comments`.
   - `knowledge_items` contains multiple distinct items linked to the single `source_post`, each populated with `title`, `summary_what`, `summary_good_for`, `tags`, `provenance_timestamp_sec`, and resolved `source_url` (e.g., `https://github.com/<owner>/<repo>`).
   - Re-submitting the exact same URL returns `"duplicate": true` without creating duplicate items.

### Scenario 2 — Bluesky & X Post Ingestion with Link Expansion (US1, US2, US3)
1. Submit one public Bluesky post URL (`https://bsky.app/profile/.../post/...`) and one X post URL (`https://x.com/.../status/...`) via the Web UI quick-capture bar or `POST /api/v1/ingest`.
2. **Expected outcome**:
   - Response returns HTTP `202` in <2s.
   - Shortened links (`t.co/...`) are expanded and canonicalized (tracking params stripped).
   - Thread replies (for Bluesky) and quote/embedded link context are preserved in `source_artifacts`.

### Scenario 3 — Instagram Reel Transcription & Non-Coding / Political Categorization (US2)
1. Submit a woodworking or magic/card trick Instagram Reel URL (with optional cookies configured if required by IG), plus a political commentary post or video from X/Bluesky/YouTube.
2. **Expected outcome**:
   - Audio is extracted via `yt-dlp` + `ffmpeg` and transcribed; comments are captured best-effort (with `comments_unavailable` warning if blocked rather than crashing).
   - The magic/woodworking Reel is categorized under `Magic Tricks` or `Woodworking` with sub-tags (e.g., `card-tricks`, `joinery`) and `source_url_confidence: "none"`.
   - The political post/video is categorized under `Politics` with extracted `topic`, neutral `summary_what` (what it is talking about), `summary_good_for` (key takeaway/argument), `themes` (general themes), category-relevant sub-tags, and any explicitly cited article/report expanded cleanly without triggering GitHub repo search.

### Scenario 4 — Switch AI Agent Backend (`pydantic_ai` ↔ `cli_agent`) & Inspect Agent Trace (US2)
1. Re-extract an existing `source_post` using the alternate backend without re-scraping:
   ```bash
   curl -X POST http://127.0.0.1:8765/api/v1/sources/<source_id>/re-extract \
     -H "Content-Type: application/json" \
     -d '{"extractor_backend": "cli_agent"}'
   ```
2. Inspect the completed job via `GET /api/v1/jobs/<job_id>` (or the UI Jobs drawer).
3. **Expected outcome**:
   - Uses saved `source_artifacts` (no outbound platform scrape).
   - Produces schema-valid `KnowledgeItem` records identical in shape to the `pydantic_ai` agent backend.
   - `pydantic_ai` runs record the full tool-call trace (`agent_trace`), token counts, and estimated cost on the job record.

### Scenario 5 — Notion-Style Browsing, Filtering, Search & Inline Curation (US4)
1. Open `http://127.0.0.1:8765` in a browser.
2. Switch between **Table** and **Gallery** views inside the `Coding` collection.
3. Combine collection filter + 2 tag pills + FTS5 keyword search.
4. Edit an item's summary and confirm a `needs_review` candidate GitHub URL inline.
5. **Expected outcome**:
   - Search & filter update in <500ms; edits persist across page reload; item transitions to `approved`.

### Scenario 6 — Optional Idempotent Notion Sync (US5)
1. Configure a binding from the local `Coding` collection to a Notion database (with `Name`, `Tags`, `Date`, `URL` columns matching the existing Notion schema) via `POST /api/v1/notion/bindings`.
2. Run a dry run followed by a real sync, then re-run immediately:
   ```bash
   uv run lifeorg sync notion --collection coding --dry-run --json
   uv run lifeorg sync notion --collection coding --json
   uv run lifeorg sync notion --collection coding --json
   ```
3. **Expected outcome**:
   - First real run creates Notion pages with properties + rich summary/URL page body blocks.
   - Second run reports `created: 0, updated: 0, skipped: N` (zero duplicates).
   - Editing one item locally and re-running sync updates only that single Notion page in place (`updated: 1`).

### Scenario 7 — Custom Category Instructions, Auto-Created Categories & Configurable Workflows (US7)
1. Add custom extraction instructions to `Woodworking` via UI Settings or CLI:
   ```bash
   uv run lifeorg collections instruct woodworking \
     --text "Always list wood species, joinery method, required tools, and key steps in details_markdown."
   ```
2. Export declarative workflows, customize a stage parameter, and re-import:
   ```bash
   uv run lifeorg workflows export --output config/workflows.yaml
   uv run lifeorg workflows import config/workflows.yaml
   ```
3. Submit a URL from an entirely new domain not in the default 6 collections (e.g., a sourdough baking tutorial or personal finance breakdown).
4. **Expected outcome**:
   - Re-extracting or ingesting a woodworking post applies the new custom instructions immediately with zero restart.
   - The novel-domain post automatically creates a new normalized top-level collection (`auto_created: true`, assigned the `default-general` workflow) and files the extracted item under it.
   - Merging an unwanted auto-created category via `lifeorg collections merge <src> <dst>` or UI moves its items cleanly without data loss.

---

## Automated Test Suite Verification

```bash
# Backend unit, contract, and integration tests (all external platforms/LLM/Notion mocked via fixtures)
uv run pytest

# Frontend typecheck, unit, and build verification
cd frontend && npm run typecheck && npm run test && npm run build
```
