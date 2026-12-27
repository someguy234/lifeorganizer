export interface Tag {
  id: string;
  slug: string;
  name: string;
  collection_id?: string | null;
  color: string;
  item_count?: number;
}

export interface CandidateUrl {
  url: string;
  title: string;
  reason: string;
  score: number;
}

export type IngredientAisle =
  | "produce"
  | "meat_seafood"
  | "dairy_eggs"
  | "pantry"
  | "spices"
  | "bakery"
  | "frozen"
  | "beverages"
  | "condiments"
  | "spirits_bar"
  | "other";

export type IngredientSource =
  | "caption"
  | "comment"
  | "transcript"
  | "linked_url"
  | "mixed"
  | "manual";

export interface RecipeIngredient {
  group?: string | null;
  amount?: number | null;
  amount_max?: number | null;
  amount_text?: string | null;
  unit?: string | null;
  item: string;
  preparation?: string | null;
  optional?: boolean;
  aisle?: IngredientAisle;
  original_text?: string | null;
}

export interface RecipeStep {
  step: number;
  group?: string | null;
  text: string;
  timer_minutes?: number | null;
  timestamp_sec?: number | null;
}

export interface RecipeNutrition {
  calories?: number | null;
  protein_g?: number | null;
  carbs_g?: number | null;
  fat_g?: number | null;
  fiber_g?: number | null;
  sugar_g?: number | null;
  sodium_mg?: number | null;
  per_serving?: boolean;
  estimated?: boolean;
}

export interface RecipeData {
  is_cocktail?: boolean;
  servings?: number | null;
  servings_unit?: string | null;
  prep_time_minutes?: number | null;
  cook_time_minutes?: number | null;
  total_time_minutes?: number | null;
  cuisine?: string | null;
  course?: string | null;
  difficulty?: "easy" | "medium" | "hard" | null;
  base_spirit?: string | null;
  glassware?: string | null;
  ice?: string | null;
  method?: string | null;
  garnish?: string | null;
  abv_percent?: number | null;
  ingredient_source?: IngredientSource | null;
  ingredients: RecipeIngredient[];
  instructions: RecipeStep[];
  nutrition?: RecipeNutrition | null;
  notes?: string[];
}

export interface KnowledgeItem {
  id: string;
  source_post_id: string;
  collection_id: string;
  collection_slug: string;
  title: string;
  topic?: string | null;
  item_type: string;
  summary_what: string;
  summary_good_for: string;
  themes: string[];
  details_markdown?: string | null;
  recipe?: RecipeData | null;
  source_url?: string | null;
  source_url_confidence: "verified" | "likely" | "ambiguous" | "none";
  candidate_urls: CandidateUrl[];
  original_post_url: string;
  source_title?: string | null;
  platform: string;
  author_handle?: string | null;
  thumbnail_url?: string | null;
  provenance_timestamp_sec?: number | null;
  review_status: "pending_review" | "needs_review" | "approved" | "archived";
  review_reason?: string | null;
  extractor_model?: string | null;
  is_favorite?: boolean;
  user_notes?: string | null;
  tags: Tag[];
  notion_sync_status?: string | null;
  item_date: string;
  created_at: string;
  updated_at: string;
  provenance_quote?: string | null;
  source_url_metadata?: Record<string, unknown> | null;
  notion_page_url?: string | null;
  source_caption?: string | null;
}

export interface CollectionFolder {
  id: string;
  slug: string;
  name: string;
  icon?: string | null;
  sort_order: number;
  collection_count: number;
  item_count: number;
}

export interface Collection {
  id: string;
  slug: string;
  name: string;
  icon?: string | null;
  description?: string | null;
  extraction_instructions?: string | null;
  workflow_id?: string | null;
  workflow_slug?: string | null;
  folder_id?: string | null;
  folder_slug?: string | null;
  source_resolution_mode?: "code_repo" | "explicit_only" | "none" | null;
  effective_resolution_mode: "code_repo" | "explicit_only" | "none";
  auto_created: boolean;
  is_builtin: boolean;
  default_view: "table" | "gallery";
  sort_order?: number;
  item_count: number;
  notion_bound: boolean;
}

export interface AgentTraceStep {
  turn: number;
  tool: string;
  args_summary: string;
  result_summary: string;
  duration_ms: number;
}

export interface IngestionJob {
  id: string;
  source_post_id: string;
  canonical_url: string;
  platform: string;
  feed_source_id?: string | null;
  feed_source_name?: string | null;
  job_type: string;
  status: string;
  extractor_backend: string;
  extractor_model?: string | null;
  model_override?: string | null;
  attempts: number;
  max_attempts: number;
  last_stage_completed?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  items_extracted_count: number;
  created_at: string;
  completed_at?: string | null;
  source_title?: string | null;
  author_handle?: string | null;
  fetch_warnings?: string[];
  artifact_types?: string[];
  agent_trace?: AgentTraceStep[];
  input_tokens?: number | null;
  output_tokens?: number | null;
  estimated_cost_usd?: number | null;
}

export interface ParsingWorkflow {
  id: string;
  slug: string;
  name: string;
  description?: string | null;
  is_default: boolean;
  fetch_comments: boolean;
  max_comments: number;
  transcribe_audio: "auto" | "always" | "never";
  extractor_backend: "default" | "pydantic_ai" | "cli_agent";
  model_override?: string | null;
  max_agent_turns: number;
  max_tool_calls: number;
  allow_multi_item_split: boolean;
  two_pass_extract: boolean;
  system_prompt_addendum?: string | null;
  focus_fields: string[];
  source_resolution_mode: "code_repo" | "explicit_only" | "none";
  search_providers: string[];
  auto_approve_threshold: "never" | "verified_only" | "always";
  auto_sync_notion: boolean;
}

export interface NotionBinding {
  id: string;
  collection_id: string;
  notion_database_id: string;
  notion_database_name?: string | null;
  property_map: Record<string, string>;
  sync_mode: "manual" | "auto_on_approve" | "auto_all";
  enabled: boolean;
  schema_warnings: string[];
}

export interface ObsidianVault {
  id: string;
  slug: string;
  name: string;
  collection_ids: string[];
  tag_slugs: string[];
  include_archived: boolean;
  auto_sync: boolean;
  last_synced_at?: string | null;
  last_error?: string | null;
  note_count: number;
  path: string;
  created_at?: string | null;
  updated_at?: string | null;
}

export interface VaultNoteSummary {
  item_id?: string | null;
  path: string;
  title: string;
  collection: string;
}

export interface AskSearchHit {
  id: string;
  title: string;
  collection_slug: string;
  collection_name: string;
  summary_what: string;
  summary_good_for: string;
  source_url?: string | null;
  tags: string[];
  score: number;
  excerpt: string;
}

export interface AskChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface AskTraceStep {
  step: number;
  tool: string;
  label: string;
  detail?: string;
  count?: number | null;
  duration_ms?: number;
}

export interface AskSearchResult {
  query: string;
  mode: "llm" | "retrieval";
  answer: string;
  model?: string | null;
  llm_error?: string | null;
  vault_id?: string | null;
  vault_name?: string | null;
  hits: AskSearchHit[];
  trace?: AskTraceStep[];
  history?: AskChatTurn[];
}

export type AskStreamEvent =
  | { type: "start"; model?: string | null; vault_name?: string | null }
  | { type: "status"; message: string }
  | { type: "step"; step: AskTraceStep }
  | { type: "delta"; delta: string }
  | { type: "reset_answer" }
  | { type: "done"; result: AskSearchResult }
  | { type: "error"; detail: string };

export interface FeedSource {
  id: string;
  name: string;
  platform: "youtube_playlist" | "bluesky_likes" | "bluesky_bookmarks" | "instagram_saved";
  config: Record<string, unknown>;
  default_collection_id?: string | null;
  poll_interval_minutes: number;
  enabled: boolean;
  last_polled_at?: string | null;
  last_error?: string | null;
}

export interface ExtractionEvaluation {
  id: string;
  knowledge_item_id: string;
  knowledge_item_title?: string | null;
  source_post_id?: string | null;
  ingestion_job_id?: string | null;
  status: "running" | "completed" | "failed";
  changes: Record<string, { before: unknown; after: unknown }>;
  root_cause_category?: string | null;
  summary?: string | null;
  diagnosis_markdown?: string | null;
  suggested_prompt_fix?: string | null;
  suggested_tool_fix?: string | null;
  evidence: Array<Record<string, unknown>>;
  error_message?: string | null;
  created_at: string;
  completed_at?: string | null;
}

export interface HealthStatus {
  status: string;
  db_ok: boolean;
  worker_running: boolean;
  queued_jobs: number;
  active_extractor: string;
  ask_model?: string | null;
  agent_reach_available?: boolean;
}

export interface SourceItemSummary {
  id: string;
  title: string;
  collection_slug: string;
  source_url?: string | null;
  source_url_confidence: string;
  review_status: string;
}

export interface SourceLatestJob {
  id: string;
  status: string;
  extractor_model?: string | null;
  error_code?: string | null;
  error_message?: string | null;
  items_extracted_count: number;
  attempts: number;
  created_at?: string | null;
}

export interface SourceSummary {
  id: string;
  canonical_url: string;
  platform: string;
  title?: string | null;
  author_handle?: string | null;
  thumbnail_url?: string | null;
  created_at?: string | null;
  item_count: number;
  items: SourceItemSummary[];
  latest_job?: SourceLatestJob | null;
}

export function isHttpUrl(url?: string | null): boolean {
  return Boolean(url && /^https?:\/\//i.test(url.trim()));
}

const API_BASE = "/api/v1";

export class AuthError extends Error {
  constructor(message = "Authentication required") {
    super(message);
    this.name = "AuthError";
  }
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: "include",
    headers: {
      ...(init?.body instanceof FormData || typeof init?.body === "string" && path.includes("/workflows/import")
        ? {}
        : { "Content-Type": "application/json" }),
      ...(init?.headers || {}),
    },
  });
  if (res.status === 401) {
    if (path !== "/auth/login") {
      window.dispatchEvent(new Event("lifeorg:unauthorized"));
      throw new AuthError();
    }
  }
  if (!res.ok) {
    const text = await res.text();
    let msg = text;
    try {
      const parsed = JSON.parse(text);
      msg = parsed.detail || text;
    } catch {
      // keep raw text
    }
    throw new Error(msg || `HTTP ${res.status}`);
  }
  if (res.status === 204) {
    return undefined as T;
  }
  const ct = res.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    return res.json() as Promise<T>;
  }
  return (await res.text()) as unknown as T;
}

export interface SessionStatus {
  auth_required: boolean;
  authenticated: boolean;
}

export const api = {
  getHealth: () => apiFetch<HealthStatus>("/health"),
  getSession: () => apiFetch<SessionStatus>("/auth/session"),
  login: (password: string) =>
    apiFetch<SessionStatus>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ password }),
    }),
  logout: () => apiFetch<SessionStatus>("/auth/logout", { method: "POST" }),

  listSources: (params?: { q?: string; platform?: string; limit?: number; offset?: number }) => {
    const sp = new URLSearchParams();
    if (params?.q) sp.set("q", params.q);
    if (params?.platform) sp.set("platform", params.platform);
    if (params?.limit !== undefined) sp.set("limit", String(params.limit));
    if (params?.offset !== undefined) sp.set("offset", String(params.offset));
    const qs = sp.toString();
    return apiFetch<{ items: SourceSummary[]; total: number }>(
      `/sources${qs ? `?${qs}` : ""}`
    );
  },

  listFolders: () => apiFetch<CollectionFolder[]>("/folders"),
  createFolder: (body: {
    name: string;
    slug?: string;
    icon?: string | null;
    sort_order?: number;
    collection_ids?: string[];
  }) => apiFetch<CollectionFolder>("/folders", { method: "POST", body: JSON.stringify(body) }),
  updateFolder: (
    id: string,
    body: {
      name?: string;
      icon?: string | null;
      sort_order?: number;
      collection_ids?: string[];
    }
  ) => apiFetch<CollectionFolder>(`/folders/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteFolder: (id: string) => apiFetch<void>(`/folders/${id}`, { method: "DELETE" }),

  listCollections: () => apiFetch<Collection[]>("/collections"),
  createCollection: (body: Partial<Collection> & { name: string }) =>
    apiFetch<Collection>("/collections", { method: "POST", body: JSON.stringify(body) }),
  updateCollection: (id: string, body: Partial<Collection>) =>
    apiFetch<Collection>(`/collections/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  mergeCollection: (sourceId: string, targetId: string) =>
    apiFetch<{ moved_items: number; merged_into_id: string }>(`/collections/${sourceId}/merge`, {
      method: "POST",
      body: JSON.stringify({ target_collection_id: targetId }),
    }),
  reExtractCollection: (collectionId: string) =>
    apiFetch<{
      collection_id: string;
      collection_slug: string;
      source_posts: number;
      queued: number;
      skipped_already_active: number;
    }>(`/collections/${collectionId}/re-extract`, {
      method: "POST",
      body: JSON.stringify({}),
    }),

  listTags: (collection?: string, folder?: string) => {
    const sp = new URLSearchParams();
    if (collection) sp.set("collection", collection);
    if (folder) sp.set("folder", folder);
    const qs = sp.toString();
    return apiFetch<Tag[]>(`/tags${qs ? `?${qs}` : ""}`);
  },

  listItems: (params: {
    collection?: string;
    folder?: string;
    tags?: string[];
    theme?: string;
    q?: string;
    platform?: string;
    review_status?: string;
    favorite?: boolean;
    sort?: string;
    limit?: number;
    offset?: number;
  }) => {
    const sp = new URLSearchParams();
    if (params.collection) sp.set("collection", params.collection);
    if (params.folder) sp.set("folder", params.folder);
    if (params.tags?.length) sp.set("tags", params.tags.join(","));
    if (params.theme) sp.set("theme", params.theme);
    if (params.q) sp.set("q", params.q);
    if (params.platform) sp.set("platform", params.platform);
    if (params.review_status) sp.set("review_status", params.review_status);
    if (params.favorite !== undefined) sp.set("favorite", String(params.favorite));
    if (params.sort) sp.set("sort", params.sort);
    if (params.limit !== undefined) sp.set("limit", String(params.limit));
    if (params.offset !== undefined) sp.set("offset", String(params.offset));
    const qs = sp.toString();
    return apiFetch<{ items: KnowledgeItem[]; total: number }>(`/items${qs ? `?${qs}` : ""}`);
  },
  getItem: (id: string) => apiFetch<KnowledgeItem>(`/items/${id}`),
  updateItem: (id: string, patch: Record<string, unknown>) =>
    apiFetch<KnowledgeItem>(`/items/${id}`, { method: "PATCH", body: JSON.stringify(patch) }),
  deleteItem: (id: string) => apiFetch<void>(`/items/${id}`, { method: "DELETE" }),

  ingestUrl: (body: {
    url: string;
    user_hint?: string;
    suggested_collection_id?: string;
    extractor_backend?: string;
    manual_text?: string;
    force_reprocess?: boolean;
  }) => apiFetch<{ job_id: string | null; duplicate: boolean; status: string }>("/ingest", {
    method: "POST",
    body: JSON.stringify(body),
  }),
  ingestContent: (body: {
    content: string;
    title?: string;
    author?: string;
    source_type?: "email" | "text" | "note" | "newsletter";
    content_type?: "auto" | "plain" | "markdown" | "html";
    source_url?: string;
    external_id?: string;
    published_at?: string;
    user_hint?: string;
    suggested_collection_id?: string;
    extractor_backend?: string;
    force_reprocess?: boolean;
  }) =>
    apiFetch<{
      job_id: string | null;
      source_post_id: string;
      canonical_url: string;
      platform: string;
      title?: string | null;
      duplicate: boolean;
      status: string;
    }>("/ingest/content", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  ingestBatch: (
    urls: string[],
    suggested_collection_id?: string,
    extractor_backend?: string
  ) =>
    apiFetch<{ enqueued_count: number; duplicate_count: number; invalid_count: number }>(
      "/ingest/batch",
      {
        method: "POST",
        body: JSON.stringify({
          urls,
          suggested_collection_id,
          extractor_backend: extractor_backend || "default",
        }),
      }
    ),
  importBookmarkFile: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return apiFetch<{ discovered: number; enqueued_count: number; duplicate_count: number }>(
      "/ingest/import-file",
      { method: "POST", body: form }
    );
  },

  listJobs: (params?: string | { status?: string; limit?: number; offset?: number }) => {
    const normalized = typeof params === "string" ? { status: params } : params;
    const sp = new URLSearchParams();
    if (normalized?.status) sp.set("status", normalized.status);
    if (normalized?.limit !== undefined) sp.set("limit", String(normalized.limit));
    if (normalized?.offset !== undefined) sp.set("offset", String(normalized.offset));
    const qs = sp.toString();
    return apiFetch<{ items: IngestionJob[]; total: number }>(
      `/jobs${qs ? `?${qs}` : ""}`
    );
  },
  getJob: (id: string) => apiFetch<IngestionJob>(`/jobs/${id}`),
  retryJob: (
    id: string,
    body?: {
      force_refetch?: boolean;
      manual_text?: string;
      extractor_backend?: string;
      model_override?: string;
    }
  ) =>
    apiFetch<IngestionJob>(`/jobs/${id}/retry`, {
      method: "POST",
      body: JSON.stringify(body || {}),
    }),
  reExtractSource: (
    sourceId: string,
    extractor_backend = "default",
    model_override?: string
  ) =>
    apiFetch<IngestionJob>(`/sources/${sourceId}/re-extract`, {
      method: "POST",
      body: JSON.stringify({
        extractor_backend,
        ...(model_override ? { model_override } : {}),
      }),
    }),

  listWorkflows: () => apiFetch<ParsingWorkflow[]>("/workflows"),
  createWorkflow: (body: Partial<ParsingWorkflow> & { name: string; slug: string }) =>
    apiFetch<ParsingWorkflow>("/workflows", { method: "POST", body: JSON.stringify(body) }),
  updateWorkflow: (id: string, body: Partial<ParsingWorkflow>) =>
    apiFetch<ParsingWorkflow>(`/workflows/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  exportWorkflowsYaml: () => apiFetch<string>("/workflows/export"),
  importWorkflowsYaml: (yamlText: string) =>
    apiFetch<{ workflows_upserted: number; collections_updated: number }>("/workflows/import", {
      method: "POST",
      headers: { "Content-Type": "application/yaml" },
      body: yamlText,
    }),

  listNotionBindings: () => apiFetch<NotionBinding[]>("/notion/bindings"),
  upsertNotionBinding: (body: {
    collection_id: string;
    notion_database_id: string;
    sync_mode: "manual" | "auto_on_approve" | "auto_all";
    enabled: boolean;
  }) => apiFetch<NotionBinding>("/notion/bindings", { method: "POST", body: JSON.stringify(body) }),
  triggerNotionSync: (body?: { collection_id?: string; dry_run?: boolean }) =>
    apiFetch<{
      created: number;
      updated: number;
      skipped: number;
      failed: number;
      errors: Array<{ item_id: string; message: string }>;
    }>("/notion/sync", { method: "POST", body: JSON.stringify(body || {}) }),

  listFeeds: () => apiFetch<FeedSource[]>("/feeds"),
  createFeed: (body: {
    name: string;
    platform: FeedSource["platform"];
    config: Record<string, unknown>;
    default_collection_id?: string;
    poll_interval_minutes?: number;
  }) => apiFetch<FeedSource>("/feeds", { method: "POST", body: JSON.stringify(body) }),
  pollFeed: (id: string) =>
    apiFetch<{ discovered: number; enqueued: number; duplicates: number }>(`/feeds/${id}/poll`, {
      method: "POST",
    }),
  deleteFeed: (id: string) => apiFetch<void>(`/feeds/${id}`, { method: "DELETE" }),

  listEvaluations: (params?: { knowledge_item_id?: string; category?: string; limit?: number }) => {
    const sp = new URLSearchParams();
    if (params?.knowledge_item_id) sp.set("knowledge_item_id", params.knowledge_item_id);
    if (params?.category) sp.set("category", params.category);
    if (params?.limit) sp.set("limit", String(params.limit));
    const q = sp.toString();
    return apiFetch<ExtractionEvaluation[]>(`/evaluations${q ? `?${q}` : ""}`);
  },
  triggerItemEvaluation: (itemId: string) =>
    apiFetch<ExtractionEvaluation>(`/items/${itemId}/evaluate`, { method: "POST" }),
  deleteEvaluation: (evalId: string) =>
    apiFetch<void>(`/evaluations/${evalId}`, { method: "DELETE" }),

  listVaults: () => apiFetch<ObsidianVault[]>("/vaults"),
  createVault: (body: {
    name: string;
    collection_ids: string[];
    tag_slugs?: string[];
    include_archived?: boolean;
    auto_sync?: boolean;
  }) => apiFetch<ObsidianVault>("/vaults", { method: "POST", body: JSON.stringify(body) }),
  updateVault: (
    id: string,
    body: Partial<{
      name: string;
      collection_ids: string[];
      tag_slugs: string[];
      include_archived: boolean;
      auto_sync: boolean;
    }>
  ) => apiFetch<ObsidianVault>(`/vaults/${id}`, { method: "PATCH", body: JSON.stringify(body) }),
  deleteVault: (id: string) => apiFetch<void>(`/vaults/${id}`, { method: "DELETE" }),
  rebuildVault: (id: string) =>
    apiFetch<ObsidianVault>(`/vaults/${id}/rebuild`, { method: "POST" }),
  listVaultNotes: (id: string) =>
    apiFetch<{ items: VaultNoteSummary[]; vault: ObsidianVault }>(`/vaults/${id}/notes`),
  getVaultNote: (id: string, path: string) =>
    apiFetch<{ path: string; content: string }>(
      `/vaults/${id}/notes/content?path=${encodeURIComponent(path)}`
    ),
  downloadVault: async (id: string, filename: string) => {
    const res = await fetch(`${API_BASE}/vaults/${id}/download`, { credentials: "include" });
    if (res.status === 401) {
      window.dispatchEvent(new Event("lifeorg:unauthorized"));
      throw new AuthError();
    }
    if (!res.ok) {
      throw new Error((await res.text()) || `HTTP ${res.status}`);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  },
  askSearch: (body: {
    query: string;
    vault_id?: string;
    collection?: string;
    limit?: number;
    history?: AskChatTurn[];
  }) => apiFetch<AskSearchResult>("/search/ask", { method: "POST", body: JSON.stringify(body) }),
  askSearchStream: async (
    body: {
      query: string;
      vault_id?: string;
      collection?: string;
      limit?: number;
      history?: AskChatTurn[];
    },
    onEvent: (event: AskStreamEvent) => void,
    signal?: AbortSignal
  ): Promise<AskSearchResult> => {
    const res = await fetch(`${API_BASE}/search/ask/stream`, {
      method: "POST",
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      body: JSON.stringify(body),
      signal,
    });
    if (res.status === 401) {
      window.dispatchEvent(new Event("lifeorg:unauthorized"));
      throw new AuthError();
    }
    if (!res.ok) {
      const text = await res.text();
      let detail = text || `HTTP ${res.status}`;
      try {
        const parsed = JSON.parse(text);
        if (parsed?.detail) detail = String(parsed.detail);
      } catch {
        // plain text error
      }
      throw new Error(detail);
    }
    if (!res.body) {
      throw new Error("Streaming response body unavailable");
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let finalResult: AskSearchResult | null = null;
    let streamError: string | null = null;

    function processBlock(block: string) {
      const dataLines: string[] = [];
      for (const rawLine of block.split(/\r?\n/)) {
        if (rawLine.startsWith("data:")) {
          dataLines.push(rawLine.slice(5).trimStart());
        }
      }
      if (dataLines.length === 0) return;
      const rawJson = dataLines.join("\n");
      let parsed: AskStreamEvent;
      try {
        parsed = JSON.parse(rawJson) as AskStreamEvent;
      } catch {
        return;
      }
      onEvent(parsed);
      if (parsed.type === "done") {
        finalResult = parsed.result;
      } else if (parsed.type === "error") {
        streamError = parsed.detail || "Search stream failed";
      }
    }

    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const parts = buffer.split(/\r?\n\r?\n/);
        buffer = parts.pop() ?? "";
        for (const part of parts) {
          if (part.trim()) processBlock(part);
        }
      }
      buffer += decoder.decode();
      if (buffer.trim()) {
        processBlock(buffer);
      }
    } finally {
      reader.releaseLock();
    }

    if (streamError) {
      throw new Error(streamError);
    }
    if (!finalResult) {
      throw new Error("Search stream ended before completing");
    }
    return finalResult;
  },
};

export const TAG_COLOR_CLASSES: Record<string, string> = {
  gray: "bg-slate-100 text-slate-700 border-slate-200",
  brown: "bg-amber-100 text-amber-800 border-amber-200",
  orange: "bg-orange-100 text-orange-800 border-orange-200",
  yellow: "bg-yellow-100 text-yellow-800 border-yellow-200",
  green: "bg-emerald-100 text-emerald-800 border-emerald-200",
  blue: "bg-sky-100 text-sky-800 border-sky-200",
  purple: "bg-violet-100 text-violet-800 border-violet-200",
  pink: "bg-pink-100 text-pink-800 border-pink-200",
  red: "bg-rose-100 text-rose-800 border-rose-200",
};
