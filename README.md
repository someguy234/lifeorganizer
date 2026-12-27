# LifeOrganizer

Local-first bookmark and video knowledge extractor. Paste links from **X, Bluesky, Instagram, YouTube, and the web**; LifeOrganizer fetches content, runs a bounded AI agent to extract structured knowledge items, stores everything in SQLite, and lets you browse/curate in a Notion-style UI. Optional Notion sync is available but not required.

---

## Prerequisites

- **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/)
- **Node.js 20+** and `npm` (frontend build)
- **`ffmpeg`** (Instagram / video audio extraction)
- **One AI backend**:
  - API keys: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, and/or `GOOGLE_API_KEY` (or `GEMINI_API_KEY`), **or**
  - Local CLI: authenticated `claude` CLI with `LIFEORG_EXTRACTOR_BACKEND=cli_agent`

Optional:

- `GITHUB_TOKEN`, `BRAVE_SEARCH_API_KEY` / `TAVILY_API_KEY` (better repo / web discovery)
- `OPENAI_API_KEY` or `GROQ_API_KEY` for Whisper transcription (or `uv sync --extra local-whisper`)
- `NOTION_API_KEY` for Local → Notion publishing
- Instagram / X `cookies.txt` for login-walled posts
- [`agent-reach`](https://github.com/Panniantong/agent-reach) CLI for authenticated X threads and extra platforms

---

## Quick start

```bash
# 1. Install Python deps
uv sync

# 2. Configure environment
cp .env.example .env
# Edit .env — set ANTHROPIC_API_KEY, OPENAI_API_KEY, or GOOGLE_API_KEY
# (and LIFEORG_AI_MODEL, e.g. google:gemini-helium or google:gemini-3.5-flash-lite — or LIFEORG_EXTRACTOR_BACKEND=cli_agent)

# 3. Initialize SQLite DB + seed default collections/workflows
uv run lifeorg init

# 4. Build the React UI
cd frontend && npm install && npm run build && cd ..

# 5. Run API + UI + background worker
uv run lifeorg serve
# Open http://127.0.0.1:8765
```

Capture a URL from the web UI paste bar, or from the CLI:

```bash
uv run lifeorg add "https://www.youtube.com/watch?v=VIDEO_ID" --wait --json
```

---

## How it works

```text
URL paste / feed / import
        │
        ▼
  Canonicalize + dedupe  ──► source_posts (one row per unique URL)
        │
        ▼
  Durable job queue      ──► ingestion_jobs (queued → fetching → …)
        │
        ├─ Platform adapters (YouTube, Instagram, Bluesky, X, Web)
        │     save caption / transcript / comments → source_artifacts
        │
        ├─ Optional Whisper transcription (captionless video)
        │
        ├─ Bounded AI agent (pydantic-ai or `claude -p`)
        │     tools: transcript/comments, GitHub search, web search, fetch_url
        │     output: 1..N KnowledgeItems (title, summaries, tags, themes, …)
        │
        └─ Deterministic URL verification
              resolve GitHub/project URLs, skip library duplicates,
              route ambiguous links → needs_review
```

### Core ideas

| Concept | Behavior |
|---|---|
| **Local-first** | SQLite WAL + FTS5 is the source of truth. Notion sync is optional and idempotent. |
| **Post URL dedupe** | Re-pasting the same (or tracking-param-equivalent) URL is skipped. |
| **Library URL dedupe** | Two posts that resolve to the same GitHub repo create **one** knowledge item. |
| **Multi-item extraction** | One video/post can yield many atomic items (e.g. “11 GitHub repos”). |
| **Bounded agent** | Turn/tool budgets (`LIFEORG_MAX_AGENT_TURNS` / `LIFEORG_MAX_TOOL_CALLS`) cap cost. |
| **Collections + workflows** | Top-level categories (`coding`, `politics`, …) have per-category instructions and a linked parsing workflow (comments, transcription, search mode, agent budgets). |
| **Review inbox** | Ambiguous / missing repo URLs land in **Needs Review** for 1-click confirmation. |

### Default collections

`coding`, `tech-utilities`, `politics`, `magic-tricks`, `woodworking`, `conceptual-interesting` — plus controlled auto-created categories when the agent encounters a new domain.

### Web UI surfaces

- **All Knowledge / Collections** — Table & Gallery views, FTS5 keyword search, Ask chat over notes with follow-up questions, tag filters
- **By Source URL** — per-post item counts, jump to extracted items or the ingestion job
- **Ingestion Queue** — live status, agent tool traces, token/cost, retry
- **Workflows & Categories** — edit instructions, agent budgets, YAML import/export
- **Notion Sync / Feeds** — optional publishing and playlist / Bluesky polling
- **Obsidian Vaults** — generate downloadable vaults from selected collections/tags; auto-sync as items are added

---

## Configuration (environment variables)

Copy `.env.example` → `.env`. Values can also be set in the shell. Settings are loaded from the current working directory’s `.env`, falling back to the repo root.

### Storage & server

| Variable | Default | Description |
|---|---|---|
| `LIFEORG_DB_PATH` | `data/lifeorganizer.db` | SQLite database path |
| `LIFEORG_CACHE_DIR` | `data/cache` | Temp audio / download cache |
| `LIFEORG_VAULTS_DIR` | `data/vaults` | Generated Obsidian vault folders |
| `LIFEORG_HOST` | `127.0.0.1` | Bind host for `lifeorg serve` |
| `LIFEORG_PORT` | `8765` | Bind port |
| `LIFEORG_API_TOKEN` | _(empty)_ | Shared password / bearer token. When set, the web UI requires login and API calls need the session cookie or `Authorization: Bearer …` |
| `LIFEORG_SESSION_DAYS` | `30` | How long a browser login cookie stays valid |

### AI extraction agent

| Variable | Default | Description |
|---|---|---|
| `LIFEORG_EXTRACTOR_BACKEND` | `pydantic_ai` | `pydantic_ai` or `cli_agent` |
| `LIFEORG_AI_MODEL` | `anthropic:claude-sonnet-4-5` | pydantic-ai model string (`anthropic:…`, `openai:…`, `google:…`, etc.; defaults to `google:gemini-helium` when only `GOOGLE_API_KEY`/`GEMINI_API_KEY` is set) |
| `LIFEORG_ASK_MODEL` | *(falls back to `LIFEORG_AI_MODEL`)* | Optional separate model string specifically for AI Ask search |
| `ANTHROPIC_API_KEY` | — | Anthropic API key |
| `OPENAI_API_KEY` | — | OpenAI API key (extraction and/or Whisper) |
| `GOOGLE_API_KEY` | — | Google Gemini API key (`GEMINI_API_KEY` also accepted as an alias) |
| `LIFEORG_CLI_AGENT_CMD` | `claude` | CLI binary when using `cli_agent` |
| `LIFEORG_CLI_AGENT_TIMEOUT` | `180` | CLI agent subprocess timeout (seconds) |
| `LIFEORG_MAX_AGENT_TURNS` | `20` | Max model request turns per job (floor vs workflow setting) |
| `LIFEORG_MAX_TOOL_CALLS` | `40` | Max tool calls per job (raise for long multi-repo roundups) |

### Categories & discovery

| Variable | Default | Description |
|---|---|---|
| `LIFEORG_AUTO_CREATE_CATEGORIES` | `enabled` | `enabled` \| `review_required` \| `disabled` |
| `GITHUB_TOKEN` | — | Higher GitHub Search / repo API rate limits |
| `BRAVE_SEARCH_API_KEY` | — | Preferred web search (else Tavily, else DuckDuckGo HTML) |
| `TAVILY_API_KEY` | — | Alternate web search provider |

### Transcription & platforms

| Variable | Default | Description |
|---|---|---|
| `LIFEORG_TRANSCRIPTION_BACKEND` | `auto` | `auto` \| `api` \| `local` \| `disabled` |
| `GROQ_API_KEY` | — | Groq Whisper API (when using API transcription) |
| `LIFEORG_INSTAGRAM_COOKIES_FILE` | — | Netscape `cookies.txt` for Instagram |
| `LIFEORG_X_COOKIES_FILE` | — | Netscape `cookies.txt` for X video audio |
| `LIFEORG_ENABLE_AGENT_REACH` | `false` | Use `agent-reach` CLI fallback when installed |

### Feeds, Notion, worker

| Variable | Default | Description |
|---|---|---|
| `LIFEORG_BLUESKY_HANDLE` | — | Bluesky handle for likes/bookmarks feed sync |
| `LIFEORG_BLUESKY_APP_PASSWORD` | — | Bluesky app password |
| `NOTION_API_KEY` | — | Notion integration token |
| `LIFEORG_WORKER_CONCURRENCY` | `2` | Parallel job workers |
| `LIFEORG_WORKER_POLL_INTERVAL` | `1.5` | Seconds between queue polls when idle |

### Automatic backups

Docker enables backups by default. The app writes a consistent SQLite snapshot on startup and then on `LIFEORG_BACKUP_INTERVAL_HOURS`. You do not need to copy the live `.db` / `-wal` files yourself.

| Variable | Default | Description |
|---|---|---|
| `LIFEORG_BACKUP_ENABLED` | `false` (`true` in Docker) | Run the background backup scheduler |
| `LIFEORG_BACKUP_DIR` | `data/backups` | Local archive directory |
| `LIFEORG_BACKUP_INTERVAL_HOURS` | `24` | Hours between automatic backups |
| `LIFEORG_BACKUP_KEEP` | `14` | How many archives to retain locally and on Drive |
| `LIFEORG_BACKUP_ON_START` | `true` | Snapshot immediately when the server starts |
| `LIFEORG_BACKUP_MIRROR_DIR` | — | Optional second directory, e.g. a Synology share already handled by Cloud Sync |
| `LIFEORG_GDRIVE_FOLDER_ID` | — | Google Drive folder ID that should receive archives |
| `LIFEORG_GDRIVE_CLIENT_ID` | — | Desktop OAuth client ID for a personal Google account |
| `LIFEORG_GDRIVE_CLIENT_SECRET` | — | Desktop OAuth client secret |
| `LIFEORG_GDRIVE_REFRESH_TOKEN` | — | Token printed by `lifeorg gdrive-auth` |
| `LIFEORG_GDRIVE_SERVICE_ACCOUNT_FILE` | — | Service-account JSON path, for a Google Workspace Shared Drive |

A Google **API key** cannot upload files to Drive. For a personal Gmail account, use the OAuth refresh-token flow below. After that one-time setup, uploads run automatically.

---

## CLI reference

All commands are invoked as `uv run lifeorg <command>`.

### Day-to-day

```bash
uv run lifeorg init                          # create/seed DB
uv run lifeorg serve --host 127.0.0.1 --port 8765
uv run lifeorg backup --json
uv run lifeorg gdrive-auth
uv run lifeorg serve --no-worker             # API/UI only; run worker separately
uv run lifeorg worker --concurrency 2
uv run lifeorg worker --once                 # drain queue and exit

uv run lifeorg add URL [--collection coding] [--hint "..."] [--backend default|pydantic_ai|cli_agent] [--wait] [--json]
uv run lifeorg add-content [TEXT | --file body.html] [--title "..."] [--author "..."] [--source-type email|newsletter|note|text] [--collection coding] [--wait] [--json]
uv run lifeorg import bookmarks.json [--collection coding] [--json]
uv run lifeorg jobs [--status queued] [--limit 20] [--json]
uv run lifeorg retry JOB_ID [--refetch] [--backend pydantic_ai|cli_agent] [--json]
uv run lifeorg search "token economizer" [--collection coding] [--tag python] [--limit 25] [--json]
uv run lifeorg ask "which python packaging tools did I save?" [--vault coding-notes] [--json]
```

### Catalog export & cleanup

```bash
# Markdown catalog (default: coding + tech-utilities)
uv run lifeorg export-markdown
uv run lifeorg export-markdown -o ~/stack.md -c coding -c tech-utilities
uv run lifeorg export-markdown --all -o data/exports/all.md
uv run lifeorg export-markdown --include-without-source --include-archived --stdout

# Obsidian vaults (selected collections/tags, auto-synced, downloadable)
uv run lifeorg vaults create "Coding notes" -c coding -c tech-utilities
uv run lifeorg vaults list
uv run lifeorg vaults rebuild coding-notes
uv run lifeorg vaults download coding-notes -o ~/Downloads

# Merge KnowledgeItems that share the same library/source URL
uv run lifeorg dedupe-items --dry-run
uv run lifeorg dedupe-items
```

### Workflows, collections, sync, feeds

```bash
uv run lifeorg workflows list [--json]
uv run lifeorg workflows export -o config/workflows.yaml
uv run lifeorg workflows import config/workflows.yaml

uv run lifeorg collections instruct coding --set "Prefer official GitHub repos…"
uv run lifeorg collections merge SOURCE_SLUG --into coding

uv run lifeorg sync notion [--collection coding] [--dry-run] [--json]
uv run lifeorg feeds poll [--json]
```

---

## HTTP API & Swagger / OpenAPI

When `lifeorg serve` is running (default `http://127.0.0.1:8765`), interactive API docs and machine-readable OpenAPI specifications are exposed for browsing or importing into external utilities (Postman, Insomnia, Bruno, OpenAPI Generator, n8n, custom scripts):

| Endpoint | Format | Purpose |
|---|---|---|
| `/swagger` (or `/docs`, `/api/v1/swagger`, `/api/v1/docs`) | HTML | Interactive Swagger UI with **Authorize** support for Bearer tokens |
| `/redoc` | HTML | Alternative ReDoc API reference |
| `/openapi.json` (or `/api/v1/openapi.json`) | JSON | OpenAPI 3.1 schema for external utilities & SDK generators |
| `/openapi.yaml` (or `/api/v1/openapi.yaml`) | YAML | YAML OpenAPI 3.1 schema |

When `LIFEORG_API_TOKEN` is set, click **Authorize** in Swagger UI and paste your token (or send `Authorization: Bearer $LIFEORG_API_TOKEN` from external clients).

---

## Deploy with Docker (Synology or any host)

Full Synology + Tailscale steps, including moving an existing database and Instagram cookies, are in [HOSTING.md](HOSTING.md).

The container serves the API, web UI, background worker, and automatic backups. Persist `/data` so the SQLite database, cookies, cache, and backup archives survive restarts.

### 1. Configure `.env`

```bash
cp .env.example .env
```

Set at least:

- `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `GOOGLE_API_KEY` (with matching `LIFEORG_AI_MODEL`, e.g. `google:gemini-helium` or `google:gemini-3.5-flash-lite`)
- `LIFEORG_API_TOKEN` to a long random password

Generate a token:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32))"
```

If you use Instagram cookies, put the Netscape file at `data/instagram_cookies.txt`. The container reads `/data/instagram_cookies.txt`.

### 2. Build and start

```bash
docker compose up -d --build
```

Open `http://<nas-or-host>:8765` and sign in with `LIFEORG_API_TOKEN`.

Useful commands:

```bash
docker compose logs -f
docker compose ps
docker compose down
```

On Synology, follow [HOSTING.md](HOSTING.md): rsync this repo to the mounted `docker` share, place your DB and cookies in `data/`, then start Compose. Keep the service on LAN or Tailscale. Do not publish port 8765 to the public internet.

To save links from an Android phone, open the Tailscale HTTPS address, install LifeOrganizer as an app, then use the system Share sheet. Details are in [HOSTING.md](HOSTING.md).

CLI and mobile shortcuts can keep using the same token:

```bash
curl -H "Authorization: Bearer $LIFEORG_API_TOKEN" http://127.0.0.1:8765/api/v1/health
```

`/api/v1/health` stays unauthenticated so Docker health checks work. All other API routes require the login cookie or bearer token when `LIFEORG_API_TOKEN` is set.

### 3. Automatic offsite backup to Google Drive

1. In Google Cloud Console, create a project and enable the **Google Drive API**.
2. Configure the OAuth consent screen for your account.
3. Create an OAuth client of type **Desktop app**.
4. Put the client ID and secret in `.env`:

```bash
LIFEORG_GDRIVE_FOLDER_ID=your-drive-folder-id
LIFEORG_GDRIVE_CLIENT_ID=....apps.googleusercontent.com
LIFEORG_GDRIVE_CLIENT_SECRET=...
```

The folder ID is the last part of the Drive folder URL.

5. On a machine with a browser, run the one-time consent flow:

```bash
uv sync --extra gdrive
uv run lifeorg gdrive-auth
```

6. Copy the printed `LIFEORG_GDRIVE_REFRESH_TOKEN` into the NAS `.env`, then restart:

```bash
docker compose up -d
```

The container image already includes the Google Drive client libraries. After restart, each automatic backup is written under `data/backups/` and uploaded to that Drive folder. Older archives beyond `LIFEORG_BACKUP_KEEP` are pruned locally and on Drive.

If you prefer not to use the Drive API, set `LIFEORG_BACKUP_MIRROR_DIR` to a folder that Synology Cloud Sync already copies to Google Drive.

Manual snapshot, if you ever want one:

```bash
docker compose exec lifeorganizer uv run lifeorg backup --json
```

### Restore

Stop the container, extract `lifeorganizer.db` from a `lifeorganizer-backup-*.tar.gz` archive into `data/`, then start the container again. Cookie files, if present, are stored under `cookies/` inside the archive.

---

## Development

```bash
# Backend tests + lint
uv sync --extra dev
uv run pytest
uv run ruff check src tests

# Frontend
cd frontend
npm install
npm run typecheck
npm run test
npm run build

# Hot-reload API (separate terminal for Vite)
uv run uvicorn lifeorganizer.api.app:create_app --factory --reload --port 8765
cd frontend && npm run dev
```

Optional local Whisper:

```bash
uv sync --extra local-whisper
# then set LIFEORG_TRANSCRIPTION_BACKEND=local
```

---

## Project layout

```text
src/lifeorganizer/
  adapters/       # YouTube, Instagram, Bluesky, X, Web, agent-reach
  api/            # FastAPI routes + SPA mount
  cli/            # `lifeorg` Typer CLI
  db/             # SQLAlchemy models, FTS5, seed, dedupe
  extraction/     # pydantic-ai agent, CLI agent, prompts, tools
  export/         # Markdown catalog export
  vaults/         # Obsidian vault generation and sync
  search/         # LLM-assisted comprehensive search
  pipeline/       # Job queue, orchestrator, worker
  resolution/     # SSRF-safe HTTP, search, URL verifier
  sync/           # Notion + feed pollers
  transcription/  # Whisper API / local
  workflows/      # Parsing workflow schemas + YAML service
frontend/         # React + Vite + Tailwind UI
config/           # Default workflows.yaml
data/             # Local DB, cache, exports (gitignored)
specs/            # Spec Kit feature docs
```

---

## Tips

- **Bulk paste**: The capture bar accepts plain URLs, rich HTML clipboard links, and raw `<a href>` markup (up to 500 URLs per batch). Already-imported post URLs are skipped.
- **Agent budget errors**: Raise `LIFEORG_MAX_TOOL_CALLS` (e.g. `60`) for long “N GitHub repos” roundup videos, then restart `lifeorg serve`.
- **Re-extract without re-scraping**: Open an item → **Re-extract**, or use **By Source URL** → **Retry / Re-extract**.
- **Offline stack reference**: `uv run lifeorg export-markdown` refreshes `data/exports/coding-stack.md` for use as a skill / planning reference.
