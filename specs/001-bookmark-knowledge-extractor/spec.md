# Feature Specification: Centralized Bookmark & Video Knowledge Extractor

**Feature Branch**: `001-bookmark-knowledge-extractor`

**Created**: 2026-12-08

**Status**: Draft

**Input**: User description: "Centralized ingestion, AI-powered extraction, local knowledge database, and optional Notion sync for interesting posts and videos bookmarked across X, Bluesky, Instagram, and YouTube — extracting structured items with top-level categorization (politics, coding libraries, tech utilities, magic/card tricks, woodworking, conceptual/interesting) and sub-tags, including topic, what it's talking about / does, general themes, transcripts, comments, summaries, and resolved source URLs (e.g., GitHub repositories or cited primary sources)."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Capture & Queue Bookmarked Posts and Videos (Priority: P1)

As a user browsing X, Bluesky, Instagram, or YouTube, I want to quickly submit a URL (or batch of URLs) to a single personal inbox so that my bookmarks are no longer trapped across separate platforms and are queued reliably for background processing even if extraction takes time or encounters transient failures.

**Why this priority**: Ingestion and durable queueing are the foundation of the entire system; without a single frictionless inbox that tracks submission state, retries, and deduplication, nothing else can be extracted or browsed.

**Independent Test**: Submit one URL from each supported platform (X, Bluesky, Instagram, YouTube), verify each creates a tracked ingestion job in the local database with deduplication on repeat URLs, progresses through queued/fetching/extracting/completed (or failed with retry) states, and preserves raw fetched metadata/text/transcripts.

**Acceptance Scenarios**:

1. **Given** a user pastes a valid X, Bluesky, Instagram, or YouTube URL (with optional user note or suggested collection), **When** they submit it for ingestion, **Then** the system immediately records an ingestion job in `queued` state, returns confirmation within 2 seconds, and processes it asynchronously in the background.
2. **Given** a URL that has already been ingested, **When** the user submits the same canonical URL again, **Then** the system detects the duplicate and surfaces the existing record rather than creating duplicate items (while offering an explicit re-process option).
3. **Given** an ingestion job fails due to a transient platform rate limit, timeout, or missing authentication cookie, **When** processing stops, **Then** the job records a clear actionable failure reason and stage, preserves any already-fetched artifacts, and allows one-click retry without re-submitting the URL.

---

### User Story 2 - Multi-Item AI Extraction from Posts, Transcripts, and Comments (Priority: P1)

As a user who saves rich videos and threads (e.g., "5 great Claude Code libraries" on YouTube or an Instagram Reel whose useful link is pinned in the comments), I want the system to pull the post text, video transcript, and relevant comments, and automatically split the post into 1 or more structured knowledge items with concise summaries, categories, and tags.

**Why this priority**: The primary value proposition over plain bookmarking or Notion web-clipping is turning dense videos and raw social posts into clean, atomic, searchable knowledge entries automatically.

**Independent Test**: Process a YouTube video transcript mentioning 3 distinct coding libraries and an Instagram post with extra details in the caption/comments; verify the system fans out 1 source post into multiple distinct extracted items, each with a clean title, "what it does" & "what it's good for" summary, assigned collection/type, tags, and link back to the original post.

**Acceptance Scenarios**:

1. **Given** a video post (YouTube or Instagram) mentioning 5 distinct tools or libraries, **When** extraction completes, **Then** the system creates 5 linked extracted items referencing the single source post, each with its own title, short description of what it does and what it is good for, category/collection, and tags.
2. **Given** a YouTube or Instagram video where key context, tool names, or URLs appear in top/author comments rather than the main description, **When** content fetching runs, **Then** the system collects caption/description, transcript (captions or speech-to-text), and top/pinned comments so the extractor can synthesize all three signals.
3. **Given** a non-coding bookmark such as a magic/card trick tutorial or woodworking project video, **When** extraction runs, **Then** the system classifies it into the matching top-level collection (e.g., `Magic Tricks`, `Woodworking`), generates a concise summary of the technique/project and key steps or materials mentioned, assigns relevant sub-tags (e.g., `card-tricks`, `sleight-of-hand`, `joinery`), and keeps the original video URL without forcing a fake code repository URL.
4. **Given** a political post, thread, or video (e.g., commentary on policy, elections, economics, or news), **When** extraction runs, **Then** the system classifies it under `Politics`, extracts the core **topic**, a neutral concise summary of **what it is talking about** and key takeaway/argument, **general themes** (e.g., housing policy, media framing, constitutional law), category-relevant **sub-tags**, and expands any explicitly linked primary sources/articles without running code-repository search.
5. **Given** a post where comments or captions are unavailable from the source platform, **When** content fetching runs, **Then** the system degrades gracefully using whatever content is available (e.g., audio transcription fallback or post text) and records partial-fetch provenance rather than failing completely.

---

### User Story 3 - Automated Source URL & Repository Resolution (Priority: P2)

As a user saving coding libraries and tech utilities where the creator mentions a project by name without pasting the full link, I want the system to automatically search the web and resolve the canonical source URL (such as the official GitHub repository or project homepage) with confidence scoring and verification.

**Why this priority**: Videos and social posts frequently omit full GitHub URLs or bury them behind link shorteners (`t.co`, `bit.ly`); resolving the real source repository eliminates the tedious manual hunting that currently prevents the user from revisiting saved coding posts.

**Independent Test**: Extract a coding item where the transcript only mentions a library name and brief context (no URL in post text); verify the resolver expands any shortened links, performs contextual web/repository search, validates candidate URLs, and attaches the canonical GitHub/project URL along with a confidence level and alternative candidates if ambiguous.

**Acceptance Scenarios**:

1. **Given** an extracted coding library or tech utility with an explicit shortened or redirected link in the post/comments (e.g., `t.co/...`), **When** URL resolution runs, **Then** the system resolves redirects, strips tracking parameters, and stores the canonical destination URL.
2. **Given** an extracted coding library mentioned only by name and context in a video transcript (e.g., "FastUI by Samuel Colvin"), **When** URL resolution runs, **Then** the system searches using the name and surrounding context, verifies candidate repositories/pages, and attaches the verified canonical URL (e.g., `https://github.com/pydantic/FastUI`) with a confidence rating.
3. **Given** an ambiguous tool name where multiple plausible repositories match, **When** URL resolution runs, **Then** the system flags the item as `needs_review`, stores top candidate URLs with brief evidence, and lets the user confirm or edit the URL in one click.

---

### User Story 4 - Browse, Filter, Search, and Curate the Local Knowledge Database (Priority: P2)

As a user revisiting my saved knowledge, I want a clean Notion-like local interface with Table and Gallery views organized by top-level collection (Coding, Tech Utilities, Politics, Magic Tricks, Woodworking, Conceptual - Interesting, plus custom collections), category-aware sub-tag and theme filtering, full-text search, and quick inline editing so I can actually find and use what I saved.

**Why this priority**: Local persistence is only useful if retrieval is fast, visually scannable, and matches the familiar multi-view workflow the user liked in Notion.

**Independent Test**: Seed the local database with extracted items across all built-in categories (including Politics and Magic Tricks); verify Table and Gallery views render title/topic, summary, themes, sub-tags, date, source URL, and original post URL; verify filtering by top-level collection + multiple sub-tags/themes + keyword search returns matching items accurately and edits persist locally.

**Acceptance Scenarios**:

1. **Given** extracted items across multiple top-level collections (`Coding`, `Tech Utilities`, `Politics`, `Magic Tricks`, `Woodworking`, `Conceptual - Interesting`), **When** the user opens a collection view, **Then** they can switch between Table and Gallery layouts showing Name, Topic/Themes, Summary, Sub-tags, Date, Source URL, and Original Post URL.
2. **Given** a user wants to find a specific saved resource, **When** they combine collection selection, one or more tag filters, and a full-text search query (matching title, summary, notes, or original transcript), **Then** matching items appear in under 1 second.
3. **Given** an extracted item has an imprecise summary, missing tag, or `needs_review` source URL, **When** the user edits fields inline or approves/dismisses an item from the review inbox, **Then** changes persist immediately in the local database and mark the item eligible for Notion sync.

---

### User Story 5 - Optional Sync to Notion Databases (Priority: P3)

As a user who already uses Notion for reference lists (such as `Coding` and `Conceptual - Interesting` databases), I want to optionally sync selected collections or curated items from my local database to configured Notion databases without creating duplicates or losing local ownership of data.

**Why this priority**: Local storage and queueing are the source of truth; Notion sync provides continuity with existing workflows and mobile/cross-device Notion reading without blocking local usage.

**Independent Test**: Configure a mapping from a local collection (e.g., `Coding`) to a target Notion database ID, trigger sync for 3 local items, verify corresponding Notion pages are created with Name, Tags, Date, Source URL, Original Post URL, and Summary; update 1 item locally and re-sync, verifying the existing Notion page is updated idempotently rather than duplicated.

**Acceptance Scenarios**:

1. **Given** a user has configured a Notion integration token and mapped a local collection to a Notion database, **When** they trigger a manual or automatic sync, **Then** each unsynced item is created in the mapped Notion database with Name, Tags, Date, Source URL, Original Post URL, and Summary populated.
2. **Given** a previously synced item is edited locally (e.g., updated summary, resolved GitHub URL, or added tag), **When** sync runs again, **Then** the existing Notion page is updated in place using its stored external Notion page ID without creating a duplicate row.
3. **Given** Notion sync is unconfigured or Notion is temporarily unreachable, **When** the user ingests and browses items locally, **Then** all local capture, extraction, and browsing workflows operate with zero degradation, and failed sync attempts are queued cleanly for retry.

---

### User Story 6 - Automated Bookmark Feed Sync for Open Platforms (Priority: P3)

As a user who still hits the native bookmark/like/save button inside platforms, I want optional periodic sync connectors for platforms that offer stable access (starting with Bluesky and YouTube playlists/likes, plus manual export import for X/Instagram) so newly saved posts flow into the ingestion queue automatically.

**Why this priority**: Reduces capture friction even further after manual URL capture is solid, while acknowledging platform API realities on X and Instagram.

**Independent Test**: Configure a YouTube playlist URL or Bluesky account connector, run a sync cycle, verify newly added entries are enqueued as deduplicated ingestion jobs while previously seen entries are skipped.

**Acceptance Scenarios**:

1. **Given** a configured YouTube playlist (or saved list) or Bluesky feed source, **When** a sync job runs, **Then** newly discovered post/video URLs are automatically added to the ingestion queue and deduplicated against previously ingested URLs.
2. **Given** a user exports bookmarks from X or Instagram (JSON/CSV/URL list), **When** they import the file, **Then** the system enqueues all new URLs with rate-limited background processing and reports skipped duplicates.

### User Story 7 - Per-Category Instructions, Auto-Created Categories & Configurable Parsing Workflows (Priority: P2)

As a user whose interests evolve over time, I want to attach custom extraction instructions to each category (e.g., telling Politics to stay neutral and extract cited bills/themes, or Woodworking to list tools and joinery), allow the system to automatically create a new top-level category when a bookmark doesn't fit existing ones, and configure the parsing workflow stages (fetching, transcription, model/backend, multi-item splitting, repo resolution, review/sync rules) per category from either the UI or a readable config file.

**Why this priority**: Hardcoding prompts and pipeline steps makes the tool brittle as new interests emerge; declarative workflows and editable per-category instructions make extraction accuracy continuously improvable without code changes.

**Independent Test**: Add custom extraction instructions to `Woodworking` ("always list wood species and tools used"), customize a parsing workflow via UI or YAML config, submit a bookmark from a completely new domain (e.g., Cooking/Sourdough), and verify the system creates the new category automatically with the default workflow, allows merging/editing it, and applies custom instructions to `Woodworking` extractions.

**Acceptance Scenarios**:

1. **Given** a user adds custom `extraction_instructions` to a collection (e.g., `Politics` or `Woodworking`), **When** a post classified into that collection is extracted, **Then** the AI extractor incorporates those instructions into its prompt and structures the extracted details accordingly.
2. **Given** `auto_create_categories` is enabled and a submitted post belongs to a distinct topic not covered by existing collections (e.g., `Cooking` or `Personal Finance`), **When** extraction runs, **Then** the system creates a new normalized top-level collection (marked `auto_created`), attaches it to the default parsing workflow, assigns the extracted item(s) to it, and lets the user rename, customize, or merge it later.
3. **Given** a user defines or edits a parsing workflow (in the Web UI Settings or via `workflows.yaml` import/export) specifying fetch comments, transcription mode, AI backend/model override, multi-item splitting, source URL resolution mode, and auto-approve/Notion sync rules, **When** that workflow is assigned to a collection, **Then** subsequent ingestion jobs for that collection execute according to the configured workflow without code changes.

---

### Edge Cases

- **Deleted, private, or login-walled posts**: Instagram Reels or X posts may require authenticated session cookies or may be deleted/private; the system must fail gracefully with a clear diagnostic message (e.g., `auth_required` vs `not_found`) and allow the user to supply cookies or manually paste text/transcript to still run AI extraction.
- **No captions available on video**: Short-form Instagram Reels and some YouTube videos lack subtitle tracks; the system must fall back to audio download + speech-to-text transcription when enabled, or degrade to caption + comments extraction if transcription is disabled.
- **Single post with zero extractable items (noise/opinion only)**: A conceptual post or joke may not mention a concrete library or tool; the system should either produce a single `Conceptual - Interesting` insight item or allow marking the source as `archived/no-items` rather than hallucinating tools.
- **Very long YouTube videos (1–3 hours)**: Transcripts may exceed a single prompt window or cost budget; the system must chunk transcripts cleanly (preserving timestamps/chapter boundaries when present) and deduplicate repeated mentions of the same library across chunks.
- **Rate limits & API spend protection**: Batch imports of 50+ bookmarks must process through a bounded, rate-limited worker queue with configurable concurrency and retry backoff so neither source platforms nor AI/search APIs get throttled unexpectedly.
- **Link shorteners & dead links**: `t.co`, `youtu.be`, `bit.ly`, and archived repos must be resolved safely (SSRF-safe URL fetching, max redirect hops, timeout) and clearly flagged if unreachable.
- **Auto-category proliferation / near-duplicates**: Repeated auto-creation could spawn fragmented categories (e.g., `cooking` and `recipes`); the extractor must prefer existing categories first, normalize slugs, mark auto-created categories visibly for review, and support one-click merging of one collection into another.
- **Invalid workflow config edits**: Malformed YAML or unsupported workflow parameters imported by the user must be rejected with clear validation errors without corrupting active workflows in the local database.
- **Notion schema mismatch**: Target Notion databases may not have every optional column (e.g., missing `Source URL` or `Summary`); sync must validate schema mappings up front and either map into page body blocks or warn clearly before failing.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST accept URL submissions from `x.com`/`twitter.com`, `bsky.app`, `instagram.com`, `youtube.com`/`youtu.be`, and general web articles via web interface, HTTP API (suitable for mobile share shortcuts / bookmarklets), and CLI, supporting both single URLs and batch lists.
- **FR-002**: System MUST maintain a persistent local database managing ingestion jobs, job states (`queued`, `fetching`, `transcribing`, `extracting`, `resolving`, `completed`, `needs_review`, `failed`), retry counts, timestamps, and error diagnostics.
- **FR-003**: System MUST canonicalize submitted URLs and deduplicate repeat submissions against existing source records, offering an explicit user action to force re-extraction when desired.
- **FR-004**: System MUST fetch platform-appropriate source content using pluggable source adapters: post text/thread context for X and Bluesky; video metadata, captions/transcripts (with speech-to-text fallback when captions are absent), description, and top/pinned comments for YouTube and Instagram.
- **FR-005**: System MUST preserve fetched raw artifacts (post text, transcript, comments, author metadata, thumbnail reference) locally alongside the source record so extraction can be re-run or audited without re-scraping the source platform.
- **FR-006**: System MUST run a bounded, tool-using AI extraction agent over preserved source artifacts that splits a single source post/video into `1..N` atomic knowledge items, dynamically inspecting existing collections, per-category instructions, and sub-tags to extract for each item: concise `title`, `topic` (core subject/issue), `summary` (what it does / what it is talking about, plus why it is useful or key takeaway), `themes` (general recurring themes, especially for political/commentary/conceptual items), top-level `collection/category`, `sub-tags`, `item_type` (e.g., coding library, tech utility, politics, magic trick, woodworking, concept/article), optional timestamp/quote provenance, and verified source URLs.
- **FR-007**: System MUST support pluggable AI agent backends behind a single structured-output contract — defaulting to an in-process bounded multi-turn tool-calling agent (`pydantic-ai` with configurable LLM provider, turn/tool-call limits, and auditable tool trace logging) with an optional local CLI agent-harness runner (e.g., `claude -p` / Cursor CLI) — without changing ingestion, storage, or UI behavior.
- **FR-008**: System MUST equip the extraction agent with SSRF-safe research and verification tools tailored by workflow mode: expanding shortened/explicit links and traversing multi-hop link trails across all collections, and running iterative GitHub/web search + README/page inspection (recovering from phonetic transcript typos) when a collection's workflow enables `code_repo` discovery, recording a resolution confidence (`verified`, `likely`, `ambiguous`, `none`) plus candidate alternatives.
- **FR-009**: System MUST provide built-in top-level collections matching the user's primary domains (`Coding`, `Tech Utilities`, `Politics`, `Magic Tricks`, `Woodworking`, `Conceptual - Interesting`) with category-aware sub-tags, while allowing users to create, rename, and customize collections and sub-tag taxonomies.
- **FR-010**: System MUST provide a local web interface featuring Table and Gallery views per top-level collection (and across all items), multi-sub-tag and theme filtering, collection filtering, full-text search across titles, topics, themes, summaries, sub-tags, notes, and source transcripts, and inline editing/review workflows.
- **FR-011**: System MUST allow users to review, edit, merge, delete, or re-run extraction on items and manage failed/queued ingestion jobs directly from the UI and CLI.
- **FR-012**: System MUST provide an optional, idempotent Notion sync engine that maps local collections to user-specified Notion databases, creates/updates Notion pages with Name, Tags, Date, Source URL, Original Post URL, and Summary, tracks per-item sync status and external Notion page IDs locally, and never blocks local operations when Notion is disabled or unreachable.
- **FR-013**: System MUST support optional automated source-feed sync connectors (initially Bluesky likes/bookmarks and YouTube playlists, plus file import for X/Instagram bookmark exports) that feed newly discovered URLs into the same deduplicated ingestion queue.
- **FR-014**: System MUST protect against unsafe outbound network requests during link resolution and content fetching (enforcing HTTP/HTTPS schemes, timeouts, redirect limits, and blocking private/loopback network targets).
- **FR-015**: System MUST allow users to define and edit per-collection natural-language `extraction_instructions` that are injected into the AI extraction prompt whenever content for that category is parsed.
- **FR-016**: System MUST support configurable automatic creation of new top-level `Collection` entries during parsing when an extracted item does not fit any existing collection (controlled by an `auto_create_categories` policy: `enabled`, `review_required`, or `disabled`), marking auto-created categories visibly and supporting one-click merging into an existing collection.
- **FR-017**: System MUST provide declarative, configurable `ParsingWorkflow` definitions — editable through the Web UI, HTTP API, and YAML import/export (`config/workflows.yaml`) — controlling per-category parsing stages (comment fetching, audio transcription mode, AI backend/model override, multi-item splitting, source URL resolution mode, search providers, review thresholds, and Notion auto-sync).

### Key Entities

- **ParsingWorkflow**: A named, reusable pipeline configuration defining how posts/videos are fetched, transcribed, extracted, URL-resolved, reviewed, and synced (editable in UI and YAML).
- **SourcePost**: Represents one ingested social post, video, or web page. Attributes include canonical URL, original submitted URL, platform (`x`, `bluesky`, `instagram`, `youtube`, `web`), external platform post ID, author handle/name, posted timestamp, title/caption, thumbnail URL, fetched text/transcript/comments artifacts, and ingestion metadata.
- **IngestionJob**: Tracks the durable background lifecycle of processing a `SourcePost` (or re-extracting it). Attributes include status, current pipeline stage, attempt count, error code/message, selected AI backend, user-supplied hint/notes, queued/started/completed timestamps.
- **Collection**: A top-level organizational category (e.g., `Coding`, `Tech Utilities`, `Politics`, `Magic Tricks`, `Woodworking`, `Conceptual - Interesting`, plus user-created or auto-created categories) with icon, description, custom `extraction_instructions`, assigned `ParsingWorkflow` reference, `auto_created` flag, and optional target Notion database mapping.
- **KnowledgeItem**: An atomic extracted entity produced from a `SourcePost` (`N:1` to `SourcePost`). Attributes include title, topic, general themes, item type, top-level collection reference, concise summary ("what it does / what it's talking about" and "what it's good for / key takeaway"), structured details/notes, source URL (e.g., GitHub repo or cited primary source), source URL confidence & candidate links, original post timestamp/excerpt provenance, review status (`pending_review`, `approved`, `archived`), created/updated timestamps.
- **Tag**: A normalized, reusable sub-tag (`M:N` with `KnowledgeItem`) optionally scoped to a top-level `Collection` (or global across collections), supporting faceted filtering, autocomplete, and optional color styling similar to Notion multi-select tags.
- **NotionSyncBinding**: Tracks the mapping between a local `Collection` and a Notion database (database ID, property mapping, sync mode) and per-`KnowledgeItem` sync state (`external_page_id`, `last_synced_hash`, `last_synced_at`, `sync_status`, `last_error`).
- **FeedSource**: Represents an optional recurring bookmark/playlist source (e.g., YouTube playlist URL, Bluesky handle) with cursor/last-polled timestamp and enabled state.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Users can capture a URL from any of the 4 target platforms and have it durably queued in under 2 seconds, with zero lost submissions across app restarts.
- **SC-002**: For single-post or multi-item video inputs (e.g., a "5 libraries" YouTube video), at least 90% of explicitly discussed tools/libraries are extracted as distinct, non-duplicate `KnowledgeItem` entries with accurate summaries and links back to the original post.
- **SC-003**: For coding libraries and tech utilities mentioned by name without an explicit URL in the post, automated repo/URL resolution locates the correct canonical repository or project homepage on at least 80% of test cases and flags uncertain cases for review rather than silently saving broken links.
- **SC-004**: Local filtering by collection + tags + full-text keyword search returns results in under 500ms for a library of 10,000 extracted items.
- **SC-005**: Re-syncing an already-synced collection to Notion produces 0 duplicate Notion pages and updates modified local items accurately.
- **SC-006**: Switching between direct LLM API extraction and local CLI agent-harness extraction requires only a configuration change and produces schema-valid `KnowledgeItem` records identically.
- **SC-007**: Users can customize a category's extraction instructions or assign a modified parsing workflow (via UI or YAML) and observe the new parsing behavior on the very next ingestion or re-extraction job with zero code edits or server restarts; novel topics automatically create a reusable top-level category without breaking the pipeline.

## Assumptions

- Single-user, local-first personal productivity deployment running on the user's Linux workstation or personal home server (multi-tenant auth and cloud SaaS billing are out of scope for v1).
- Users have internet access during ingestion/extraction/sync; browsing and searching already-extracted local items work offline.
- X and Instagram restrict unauthenticated automated access to private bookmarks and some media; v1 relies primarily on URL submission (plus optional user-provided browser cookie exports for authenticated media/comment access) rather than fragile headless login automation, while offering automated feed sync where open protocols/APIs exist (Bluesky, YouTube playlists).
- Users bring their own API keys (for LLM, web search, optional Whisper API, and optional Notion integration) or use an already-authenticated local CLI agent (`claude` / Cursor CLI) for AI extraction.
- The local web app will serve as the primary daily workbench, with Notion acting as an optional downstream publishing target (one-way local → Notion sync in v1; bi-directional Notion conflict resolution is deferred to a future iteration).
