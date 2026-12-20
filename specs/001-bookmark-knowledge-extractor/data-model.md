# Data Model: Centralized Bookmark & Video Knowledge Extractor

**Feature**: `001-bookmark-knowledge-extractor`
**Storage Engine**: SQLite 3 (WAL mode, foreign keys enforced, `FTS5` virtual table for full-text search)

---

## Entity Relationship Overview

```text
feed_sources (1) ──────< (0..N) source_posts (1) ──────< (1..N) ingestion_jobs
                                      │
                                      │ (1..N)
                                      ▼
                               source_artifacts
                                      │
                                      │ (provenance)
parsing_workflows (1) ─< collections (1) ──< (0..N) knowledge_items (M) >──< (N) tags
                              │                           │          (via knowledge_item_tags)
                              │ (0..1)                    │ (0..N)
                              ▼                           ▼
                     notion_sync_bindings        notion_sync_states
```

---

## Entities & Fields

### 0. `parsing_workflows`
Declarative, reusable parsing workflow configurations editable from the Web UI, HTTP API, or YAML import/export (`config/workflows.yaml`). Each `Collection` points to a workflow (falling back to the default workflow).

| Field | Type | Constraints / Default | Notes |
|---|---|---|---|
| `id` | TEXT (UUID) | PK | |
| `slug` | TEXT | UNIQUE, NOT NULL | e.g., `code-discovery`, `commentary-themes`, `tutorial-howto`, `default-general` |
| `name` | TEXT | NOT NULL | Display name |
| `description` | TEXT | NULL | Human-readable purpose |
| `is_default` | BOOLEAN | NOT NULL, DEFAULT false | Exactly one workflow serves as fallback for unassigned & auto-created collections |
| `fetch_comments` | BOOLEAN | NOT NULL, DEFAULT true | Whether to scrape top/pinned comments when platform supports it |
| `max_comments` | INTEGER | NOT NULL, DEFAULT 40 | Comment cap to bound fetch latency |
| `transcribe_audio` | TEXT | NOT NULL, DEFAULT `'auto'` | `'auto'` (only if captions missing) \| `'always'` \| `'never'` |
| `extractor_backend` | TEXT | NOT NULL, DEFAULT `'default'` | `'default'` \| `'pydantic_ai'` \| `'cli_agent'` |
| `model_override` | TEXT | NULL | Optional specific model slug for this workflow (e.g., `anthropic:claude-sonnet-4-5`, `openai:gpt-4.1-mini`) |
| `max_agent_turns` | INTEGER | NOT NULL, DEFAULT 10 | Upper bound on multi-turn agent requests (`UsageLimits.request_limit`) |
| `max_tool_calls` | INTEGER | NOT NULL, DEFAULT 15 | Upper bound on tool invocations per job (`UsageLimits.tool_calls_limit`) |
| `allow_multi_item_split` | BOOLEAN | NOT NULL, DEFAULT true | Allow fanning out 1 source post into `1..N` atomic items |
| `two_pass_extract` | BOOLEAN | NOT NULL, DEFAULT false | If true, run a focused refinement extraction pass after initial categorization |
| `system_prompt_addendum` | TEXT | NULL | Workflow-level prompt instructions applied across collections using this workflow |
| `focus_fields_json` | TEXT (JSON) | NOT NULL, DEFAULT `'[]'` | Emphasized fields (e.g., `["title","summary_what","summary_good_for","source_url"]` or `["title","topic","themes","summary_what"]`) |
| `source_resolution_mode` | TEXT | NOT NULL, DEFAULT `'explicit_only'` | `'code_repo'` \| `'explicit_only'` \| `'none'` |
| `search_providers_json` | TEXT (JSON) | NOT NULL, DEFAULT `'["github","web"]'` | Enabled discovery providers when `source_resolution_mode == 'code_repo'` |
| `auto_approve_threshold` | TEXT | NOT NULL, DEFAULT `'never'` | `'never'` \| `'verified_only'` \| `'always'` |
| `auto_sync_notion` | BOOLEAN | NOT NULL, DEFAULT false | Trigger Notion sync automatically upon approval/completion if collection is bound |
| `created_at` | DATETIME | NOT NULL | UTC ISO-8601 |
| `updated_at` | DATETIME | NOT NULL | UTC ISO-8601 |

**Built-in Preset Workflows**:
1. `code-discovery` — comments on, multi-item split on, `source_resolution_mode='code_repo'`, GitHub + web search enabled (assigned to `Coding`, `Tech Utilities`)
2. `commentary-themes` — comments on, emphasizes `topic`, `themes`, neutral argument summary, `source_resolution_mode='explicit_only'` (assigned to `Politics`, `Conceptual - Interesting`)
3. `tutorial-howto` — comments on, audio transcription `auto`, emphasizes techniques/materials/steps in `details_markdown`, `source_resolution_mode='explicit_only'` (assigned to `Magic Tricks`, `Woodworking`)
4. `default-general` (`is_default=true`) — balanced defaults assigned to auto-created and newly added collections unless overridden

---

### 1. `collections`
Top-level categorization buckets matching user knowledge domains (seeded with built-in defaults, user-customizable, and optionally auto-created during parsing).

| Field | Type | Constraints / Default | Notes |
|---|---|---|---|
| `id` | TEXT (UUID) | PK | |
| `slug` | TEXT | UNIQUE, NOT NULL | e.g., `coding`, `tech-utilities`, `politics`, `magic-tricks`, `woodworking`, `conceptual-interesting` |
| `name` | TEXT | NOT NULL | Display name (e.g., `Coding`, `Politics`, `Magic Tricks`, `Conceptual - Interesting`) |
| `icon` | TEXT | NULL | Emoji or icon token (e.g., `🧑‍💻`, `🛠️`, `🏛️`, `🃏`, `🪵`, `🧠`) |
| `description` | TEXT | NULL | Short domain description shown in UI & AI classification prompt |
| `extraction_instructions` | TEXT | NULL | Custom per-category natural-language instructions injected into AI extraction prompts (e.g., what details, tone, fields, or sub-tags to prioritize) |
| `workflow_id` | TEXT (UUID) | FK → `parsing_workflows.id` ON DELETE SET NULL, NULL | Assigned parsing workflow; `NULL` resolves to the `is_default=true` workflow |
| `source_resolution_mode` | TEXT | NULL | Optional per-collection override of workflow's `source_resolution_mode` (`'code_repo'` \| `'explicit_only'` \| `'none'`); `NULL` inherits from workflow |
| `auto_created` | BOOLEAN | NOT NULL, DEFAULT false | True when created automatically by the parser on a novel topic (surfaced with badge for easy review/merge) |
| `is_builtin` | BOOLEAN | NOT NULL, DEFAULT false | Marks initial seeded collections (still fully editable) |
| `default_view` | TEXT | NOT NULL, DEFAULT `'table'` | `'table'` \| `'gallery'` |
| `sort_order` | INTEGER | NOT NULL, DEFAULT 0 | Sidebar ordering |
| `created_at` | DATETIME | NOT NULL | UTC ISO-8601 |
| `updated_at` | DATETIME | NOT NULL | UTC ISO-8601 |

**Default Seed Collections**:
1. `coding` (`🧑‍💻 Coding`, workflow=`code-discovery`) — coding libraries, frameworks, SDKs, agent tools
2. `tech-utilities` (`🛠️ Tech Utilities`, workflow=`code-discovery`) — CLI utilities, apps, developer/productivity tools
3. `politics` (`🏛️ Politics`, workflow=`commentary-themes`) — policy, elections, economics, law, governance, media & political commentary
4. `magic-tricks` (`🃏 Magic Tricks`, workflow=`tutorial-howto`) — card tricks, sleight of hand, flourishes, magic tutorials
5. `woodworking` (`🪵 Woodworking`, workflow=`tutorial-howto`) — woodworking projects, jigs, joinery, finishing, shop tips
6. `conceptual-interesting` (`🧠 Conceptual - Interesting`, workflow=`commentary-themes`) — broad essays, mental models, industry trends, miscellaneous saves

---

### 2. `source_posts`
Canonical record of an ingested post, video, thread, or article. One `source_post` may yield `1..N` `knowledge_items`.

| Field | Type | Constraints / Default | Notes |
|---|---|---|---|
| `id` | TEXT (UUID) | PK | |
| `canonical_url` | TEXT | UNIQUE, NOT NULL | Normalized URL (tracking params stripped, `twitter.com` → `x.com`, `youtu.be` → `youtube.com/watch?v=...`) |
| `submitted_url` | TEXT | NOT NULL | Original raw URL provided by user/feed |
| `platform` | TEXT | NOT NULL | `'x'` \| `'bluesky'` \| `'instagram'` \| `'youtube'` \| `'web'` |
| `external_id` | TEXT | NULL | Platform-native post/video ID (e.g., YouTube video ID, tweet ID, AT URI) |
| `feed_source_id` | TEXT (UUID) | FK → `feed_sources.id` ON DELETE SET NULL, NULL | Populated when discovered via automated feed sync |
| `author_handle` | TEXT | NULL | e.g., `@LangChainAI`, `samuelcolvin.bsky.social` |
| `author_name` | TEXT | NULL | Display name |
| `title` | TEXT | NULL | Video title or post headline |
| `caption_text` | TEXT | NULL | Main post text / video description |
| `thumbnail_url` | TEXT | NULL | Remote or locally cached thumbnail path |
| `duration_seconds` | INTEGER | NULL | Video duration when applicable |
| `published_at` | DATETIME | NULL | Original publication date on source platform |
| `fetch_warnings_json` | TEXT (JSON) | NOT NULL, DEFAULT `'[]'` | Non-fatal warnings (e.g., `["comments_unavailable"]`) |
| `created_at` | DATETIME | NOT NULL | First captured timestamp |
| `updated_at` | DATETIME | NOT NULL | Last metadata update |

**Indexes**: `UNIQUE(canonical_url)`, `INDEX(platform, external_id)`, `INDEX(created_at DESC)`.

---

### 3. `source_artifacts`
Stores preserved raw text artifacts fetched from a `source_post` so extraction can be audited or re-run with different prompts/models without re-scraping the source platform.

| Field | Type | Constraints / Default | Notes |
|---|---|---|---|
| `id` | TEXT (UUID) | PK | |
| `source_post_id` | TEXT (UUID) | FK → `source_posts.id` ON DELETE CASCADE, NOT NULL | |
| `artifact_type` | TEXT | NOT NULL | `'transcript'` \| `'comments'` \| `'thread_replies'` \| `'article_body'` \| `'readme'` \| `'raw_metadata'` \| `'user_pasted_text'` |
| `content_text` | TEXT | NOT NULL | Plain text or Markdown content |
| `structured_json` | TEXT (JSON) | NULL | Optional timestamped transcript segments, comment list `{author, text, likes, is_pinned}`, or extracted URLs |
| `source_method` | TEXT | NOT NULL | e.g., `'youtube_captions'`, `'whisper_api'`, `'faster_whisper'`, `'yt_dlp_comments'`, `'atproto'`, `'fxtwitter'`, `'manual'` |
| `created_at` | DATETIME | NOT NULL | |

**Indexes**: `INDEX(source_post_id, artifact_type)`.

---

### 4. `ingestion_jobs`
Durable SQLite-backed processing queue and execution log for ingesting or re-extracting a `source_post`.

| Field | Type | Constraints / Default | Notes |
|---|---|---|---|
| `id` | TEXT (UUID) | PK | |
| `source_post_id` | TEXT (UUID) | FK → `source_posts.id` ON DELETE CASCADE, NOT NULL | |
| `job_type` | TEXT | NOT NULL, DEFAULT `'full_ingest'` | `'full_ingest'` \| `'re_extract'` \| `'re_resolve_urls'` |
| `status` | TEXT | NOT NULL, DEFAULT `'queued'` | `'queued'` \| `'fetching'` \| `'transcribing'` \| `'extracting'` \| `'resolving'` \| `'completed'` \| `'needs_review'` \| `'failed'` \| `'cancelled'` |
| `priority` | INTEGER | NOT NULL, DEFAULT 100 | Lower number = higher priority (manual UI submits = 50, batch/feed = 100) |
| `extractor_backend` | TEXT | NOT NULL, DEFAULT `'default'` | `'default'` \| `'pydantic_ai'` \| `'cli_agent'` |
| `user_hint` | TEXT | NULL | Optional user note (e.g., "focus on the 3rd library", "magic trick") |
| `suggested_collection_id` | TEXT (UUID) | FK → `collections.id` ON DELETE SET NULL, NULL | Optional user override/hint |
| `attempts` | INTEGER | NOT NULL, DEFAULT 0 | |
| `max_attempts` | INTEGER | NOT NULL, DEFAULT 3 | |
| `run_after` | DATETIME | NOT NULL | Supports exponential backoff scheduling |
| `locked_by` | TEXT | NULL | Worker instance ID holding lease |
| `locked_at` | DATETIME | NULL | Lease timestamp for stale-lock recovery (>10 min) |
| `last_stage_completed` | TEXT | NULL | Enables resuming from saved artifacts on retry (`'fetched'` \| `'transcribed'` \| `'extracted'`) |
| `error_code` | TEXT | NULL | Structured code: `'auth_required'`, `'platform_blocked'`, `'not_found'`, `'rate_limited'`, `'transcription_failed'`, `'extraction_schema_error'`, `'agent_budget_exceeded'`, `'network_error'` (`auth_required`, `platform_blocked`, `not_found` fail fast without auto-retry) |
| `error_message` | TEXT | NULL | Human-readable diagnostic message |
| `items_extracted_count` | INTEGER | NOT NULL, DEFAULT 0 | |
| `agent_trace_json` | TEXT (JSON) | NULL | Ordered tool-call audit log `[{turn, tool, args_summary, result_summary, duration_ms}]` |
| `input_tokens` | INTEGER | NULL | Total prompt/input tokens consumed by agent run |
| `output_tokens` | INTEGER | NULL | Total completion/output tokens consumed by agent run |
| `estimated_cost_usd` | REAL | NULL | Approximate API cost for observability |
| `started_at` | DATETIME | NULL | |
| `completed_at` | DATETIME | NULL | |
| `created_at` | DATETIME | NOT NULL | |
| `updated_at` | DATETIME | NOT NULL | |

**Indexes**: `INDEX(status, priority, run_after)`, `INDEX(source_post_id, created_at DESC)`.

**State Transitions**:
```text
queued ──► fetching ──► transcribing (optional) ──► extracting ──► resolving ──► completed
  ▲           │                 │                       │              │              │
  │           ▼                 ▼                       ▼              ▼              ▼
  └── (retry w/ backoff if attempts < max_attempts) ◄───┴──────────────┴──► needs_review (if ambiguous URLs)
                                                                            │
                                                                            ▼
                                                                          failed (terminal until manual retry)
```

---

### 5. `knowledge_items`
Atomic, curated knowledge records extracted from `source_posts`. This is what powers the Notion-like Table/Gallery views and optional Notion sync.

| Field | Type | Constraints / Default | Notes |
|---|---|---|---|
| `id` | TEXT (UUID) | PK | |
| `source_post_id` | TEXT (UUID) | FK → `source_posts.id` ON DELETE CASCADE, NOT NULL | Links back to original post/video |
| `collection_id` | TEXT (UUID) | FK → `collections.id` ON DELETE RESTRICT, NOT NULL | Top-level category bucket |
| `title` | TEXT | NOT NULL | Clean, scannable name (e.g., `FastUI`, `Fed Rate Cut Debate`, `Double Lift Tutorial`) |
| `topic` | TEXT | NULL | Core subject/issue phrase (especially useful for Politics & commentary, e.g., `Municipal zoning reform`, `AI copyright law`) |
| `item_type` | TEXT | NOT NULL | `'coding_library'` \| `'tech_utility'` \| `'politics'` \| `'magic_trick'` \| `'woodworking'` \| `'concept'` \| `'article'` \| `'video_reference'` \| `'other'` |
| `summary_what` | TEXT | NOT NULL | Concise 1–2 sentences: what it does (code/tools) or what it is talking about (politics/commentary/concepts) |
| `summary_good_for` | TEXT | NOT NULL | Concise 1–2 sentences: what it is good for (tools/tutorials) or key takeaway / main argument (politics/commentary) |
| `themes_json` | TEXT (JSON) | NOT NULL, DEFAULT `'[]'` | Array of normalized general themes (e.g., `["housing-affordability", "institutional-trust", "local-governance"]`) |
| `details_markdown` | TEXT | NULL | Optional extended notes (e.g., setup notes, materials/tools for woodworking, key claims/evidence for politics, GitHub repo metadata) |
| `source_url` | TEXT | NULL | Resolved canonical URL (e.g., `https://github.com/pydantic/FastUI` or official docs); nullable for non-code items |
| `source_url_confidence` | TEXT | NOT NULL, DEFAULT `'none'` | `'verified'` \| `'likely'` \| `'ambiguous'` \| `'none'` |
| `candidate_urls_json` | TEXT (JSON) | NOT NULL, DEFAULT `'[]'` | Array of `{url, title, reason, score}` when resolution finds alternatives |
| `source_url_metadata_json` | TEXT (JSON) | NULL | Enriched metadata (e.g., GitHub `{stars, language, license, description, archived}`) |
| `provenance_quote` | TEXT | NULL | Short snippet from post/transcript/comment mentioning this item |
| `provenance_timestamp_sec` | INTEGER | NULL | Video timestamp in seconds where item is discussed (enables deep-linking `?t=142`) |
| `review_status` | TEXT | NOT NULL, DEFAULT `'pending_review'` | `'pending_review'` \| `'needs_review'` \| `'approved'` \| `'archived'` |
| `user_notes` | TEXT | NULL | Personal user annotations (never overwritten on re-extraction) |
| `item_date` | DATETIME | NOT NULL | Defaults to `source_post.published_at ?? created_at` (displayed in Date column) |
| `created_at` | DATETIME | NOT NULL | |
| `updated_at` | DATETIME | NOT NULL | |

**Validation Rules**:
- `title` MUST be non-empty, trimmed, max 200 chars.
- `source_url`, if non-null, MUST be a valid `http://` or `https://` URL.
- If `source_url_confidence == 'ambiguous'`, `review_status` MUST default to `'needs_review'`.
- Re-running extraction on a `source_post` MUST NOT silently destroy `approved` items or `user_notes` without explicit user confirmation (default: replace only unapproved items or create staged revision).

**Indexes**: `INDEX(collection_id, item_date DESC)`, `INDEX(source_post_id)`, `INDEX(review_status)`, `INDEX(source_url)`.

---

### 6. `tags` & `knowledge_item_tags`
Normalized many-to-many sub-tagging supporting Notion-style multi-select pills, category-scoped sub-tags (e.g., `Politics` → `economy`, `housing`, `foreign-policy`; `Magic Tricks` → `card-tricks`, `sleight-of-hand`; `Coding` → `claude-code`, `langchain`, `ui`), and global cross-cutting tags (`HowTo`, `Video`).

**`tags`**:
| Field | Type | Constraints / Default | Notes |
|---|---|---|---|
| `id` | TEXT (UUID) | PK | |
| `slug` | TEXT | UNIQUE, NOT NULL | Normalized lowercase key (e.g., `langchain`, `card-tricks`, `housing-policy`, `claude-code`) |
| `name` | TEXT | NOT NULL | Display label (e.g., `Langchain`, `CardTricks`, `HousingPolicy`, `ClaudeCode`) |
| `collection_id` | TEXT (UUID) | FK → `collections.id` ON DELETE SET NULL, NULL | Optional scope to a top-level collection for sub-tag grouping/suggestions; `NULL` = global tag |
| `color` | TEXT | NOT NULL, DEFAULT `'gray'` | Notion-compatible color token (`gray`, `brown`, `orange`, `yellow`, `green`, `blue`, `purple`, `pink`, `red`) |
| `created_at` | DATETIME | NOT NULL | |

**`knowledge_item_tags`**:
| Field | Type | Constraints / Default |
|---|---|---|
| `knowledge_item_id` | TEXT (UUID) | PK, FK → `knowledge_items.id` ON DELETE CASCADE |
| `tag_id` | TEXT (UUID) | PK, FK → `tags.id` ON DELETE CASCADE |

---

### 7. `knowledge_items_fts` (SQLite FTS5 Virtual Table)
External-content / trigger-synchronized full-text search index over:
- `knowledge_item_id` (UNINDEXED)
- `title`
- `topic`
- `themes_text` (denormalized space-separated general themes)
- `summary_what`
- `summary_good_for`
- `details_markdown`
- `user_notes`
- `tag_names` (denormalized space-separated sub-tag labels)
- `source_excerpt` (post title, author handle, and transcript/comment excerpt)

Supports sub-50ms ranked search (`bm25`) combined with SQL `WHERE` filters on `collection_id`, `review_status`, `platform`, and tag intersections.

---

### 8. `notion_sync_bindings` & `notion_sync_states`

**`notion_sync_bindings`** (1 per mapped Collection):
| Field | Type | Constraints / Default | Notes |
|---|---|---|---|
| `id` | TEXT (UUID) | PK | |
| `collection_id` | TEXT (UUID) | UNIQUE, FK → `collections.id` ON DELETE CASCADE, NOT NULL | |
| `notion_database_id` | TEXT | NOT NULL | Target Notion database UUID |
| `notion_database_name` | TEXT | NULL | Cached display title from schema inspection |
| `property_map_json` | TEXT (JSON) | NOT NULL | Maps logical fields (`title`, `tags`, `date`, `url`, `original_post_url`, `summary`, `item_type`) to Notion property names |
| `sync_mode` | TEXT | NOT NULL, DEFAULT `'manual'` | `'manual'` \| `'auto_on_approve'` \| `'auto_all'` |
| `enabled` | BOOLEAN | NOT NULL, DEFAULT true | |
| `last_schema_check_at` | DATETIME | NULL | |
| `created_at` | DATETIME | NOT NULL | |
| `updated_at` | DATETIME | NOT NULL | |

**`notion_sync_states`** (1 per synced `KnowledgeItem` × `NotionSyncBinding`):
| Field | Type | Constraints / Default | Notes |
|---|---|---|---|
| `id` | TEXT (UUID) | PK | |
| `knowledge_item_id` | TEXT (UUID) | FK → `knowledge_items.id` ON DELETE CASCADE, NOT NULL | |
| `binding_id` | TEXT (UUID) | FK → `notion_sync_bindings.id` ON DELETE CASCADE, NOT NULL | |
| `notion_page_id` | TEXT | NULL | Assigned once created in Notion; enables idempotent updates |
| `notion_page_url` | TEXT | NULL | Deep link to synced Notion page |
| `last_synced_hash` | TEXT | NULL | SHA-256 of canonical payload last written to Notion |
| `sync_status` | TEXT | NOT NULL, DEFAULT `'pending'` | `'pending'` \| `'synced'` \| `'dirty'` \| `'failed'` |
| `last_error` | TEXT | NULL | |
| `last_synced_at` | DATETIME | NULL | |
| `updated_at` | DATETIME | NOT NULL | |

**Constraints**: `UNIQUE(knowledge_item_id, binding_id)`.

---

### 9. `feed_sources`
Optional automated bookmark/playlist connectors.

| Field | Type | Constraints / Default | Notes |
|---|---|---|---|
| `id` | TEXT (UUID) | PK | |
| `name` | TEXT | NOT NULL | e.g., `"YouTube - Claude Code Watchlist"`, `"Bluesky Likes"` |
| `platform` | TEXT | NOT NULL | `'youtube_playlist'` \| `'bluesky_likes'` \| `'bluesky_bookmarks'` |
| `config_json` | TEXT (JSON) | NOT NULL | Non-secret locator (playlist URL, Bluesky handle; secrets stay in env/config) |
| `default_collection_id` | TEXT (UUID) | FK → `collections.id` ON DELETE SET NULL, NULL | |
| `poll_interval_minutes` | INTEGER | NOT NULL, DEFAULT 60 | |
| `cursor` | TEXT | NULL | Last seen item ID / ATProto cursor |
| `enabled` | BOOLEAN | NOT NULL, DEFAULT true | |
| `last_polled_at` | DATETIME | NULL | |
| `last_error` | TEXT | NULL | |
| `created_at` | DATETIME | NOT NULL | |
| `updated_at` | DATETIME | NOT NULL | |
