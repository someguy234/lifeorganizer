import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, AskChatTurn, KnowledgeItem, ObsidianVault } from "../api/client";
import { CollectionSidebar, NavSection } from "../components/CollectionSidebar";
import { EvaluationsView } from "../components/EvaluationsView";
import { FolderManagerModal } from "../components/FolderManagerModal";
import { InfiniteScrollFooter } from "../components/InfiniteScrollFooter";
import { QuickCaptureBar } from "../components/QuickCaptureBar";
import { FilterToolbar } from "../components/FilterToolbar";
import { ItemsTableView } from "../components/ItemsTableView";
import { ItemsGalleryView } from "../components/ItemsGalleryView";
import { ItemDetailDrawer } from "../components/ItemDetailDrawer";
import { JobsQueueView } from "../components/JobsQueueView";
import { SourcesView } from "../components/SourcesView";
import { WorkflowsAndCategoriesSettings } from "../components/WorkflowsAndCategoriesSettings";
import { NotionSyncSettings } from "../components/NotionSyncSettings";
import { FeedSourcesSettings } from "../components/FeedSourcesSettings";
import { VaultsSettings } from "../components/VaultsSettings";
import { AskChatMessage, AskSearchPanel } from "../components/AskSearchPanel";

const MOBILE_SIDEBAR_QUERY = "(max-width: 767px)";
const SIDEBAR_COLLAPSED_KEY = "lifeorg.sidebarCollapsed";
export const HEALTH_ACTIVE_POLL_MS = 4000;
export const ITEMS_PAGE_SIZE = 50;
export const SOURCES_PAGE_SIZE = 100;
export const JOBS_PAGE_SIZE = 100;

function dedupeById<T extends { id: string }>(pages: Array<{ items: T[] }> | undefined): T[] {
  if (!pages) return [];
  const seen = new Set<string>();
  const out: T[] = [];
  for (const page of pages) {
    for (const item of page.items) {
      if (!seen.has(item.id)) {
        seen.add(item.id);
        out.push(item);
      }
    }
  }
  return out;
}

function getNextOffsetPageParam<T>(
  lastPage: { items: T[]; total: number },
  allPages: Array<{ items: T[]; total: number }>
): number | undefined {
  if (lastPage.items.length === 0) return undefined;
  const loaded = allPages.reduce((sum, page) => sum + page.items.length, 0);
  return loaded < lastPage.total ? loaded : undefined;
}

export function getHealthRefetchInterval(queuedJobs?: number): number | false {
  return (queuedJobs ?? 0) > 0 ? HEALTH_ACTIVE_POLL_MS : false;
}

function isMobileViewport() {
  return typeof window !== "undefined" && window.matchMedia(MOBILE_SIDEBAR_QUERY).matches;
}

function readDesktopCollapsed() {
  try {
    return localStorage.getItem(SIDEBAR_COLLAPSED_KEY) === "true";
  } catch {
    return false;
  }
}

function readInitialSidebarCollapsed() {
  if (isMobileViewport()) return true;
  return readDesktopCollapsed();
}

export function WorkspacePage({
  authRequired = false,
  onLogout,
}: {
  authRequired?: boolean;
  onLogout?: () => void;
}) {
  const qc = useQueryClient();
  const [nav, setNav] = useState<NavSection>({ kind: "all" });
  const [searchQuery, setSearchQuery] = useState("");
  const [searchMode, setSearchMode] = useState<"keyword" | "ask">("keyword");
  const [askVaultId, setAskVaultId] = useState("");
  const [askDraft, setAskDraft] = useState("");
  const [askLoading, setAskLoading] = useState(false);
  const [askMessages, setAskMessages] = useState<AskChatMessage[]>([]);
  const [askError, setAskError] = useState<string | null>(null);
  const askAbortRef = useRef<AbortController | null>(null);
  const [sourceSearchQuery, setSourceSearchQuery] = useState("");
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [platform, setPlatform] = useState("");
  const [sortOrder, setSortOrder] = useState<"date_desc" | "date_asc">("date_desc");
  const [favoritesOnly, setFavoritesOnly] = useState(false);
  const [sourcePlatform, setSourcePlatform] = useState("");
  const [viewMode, setViewMode] = useState<"table" | "gallery">("table");
  const [selectedItem, setSelectedItem] = useState<KnowledgeItem | null>(null);
  const [focusedJobId, setFocusedJobId] = useState<string | null>(null);
  const [showFolderManager, setShowFolderManager] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(readInitialSidebarCollapsed);
  const [isMobile, setIsMobile] = useState(isMobileViewport);
  const [scrollContainer, setScrollContainer] = useState<HTMLElement | null>(null);

  useEffect(() => {
    const media = window.matchMedia(MOBILE_SIDEBAR_QUERY);
    function onViewportChange() {
      const mobile = media.matches;
      setIsMobile(mobile);
      setSidebarCollapsed(mobile ? true : readDesktopCollapsed());
    }
    media.addEventListener("change", onViewportChange);
    return () => media.removeEventListener("change", onViewportChange);
  }, []);

  function toggleSidebar() {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      if (!isMobileViewport()) {
        try {
          localStorage.setItem(SIDEBAR_COLLAPSED_KEY, String(next));
        } catch {
          // ignore quota / private mode
        }
      }
      return next;
    });
  }

  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: api.getHealth,
    refetchInterval: (query) => getHealthRefetchInterval(query.state.data?.queued_jobs),
  });

  const foldersQuery = useQuery({
    queryKey: ["folders"],
    queryFn: api.listFolders,
  });
  const folders = foldersQuery.data || [];

  const collectionsQuery = useQuery({
    queryKey: ["collections"],
    queryFn: api.listCollections,
  });
  const collections = collectionsQuery.data || [];

  const activeCollectionSlug = nav.kind === "collection" ? nav.slug : undefined;
  const activeFolderSlug = nav.kind === "folder" ? nav.slug : undefined;
  const activeReviewStatus = nav.kind === "review" ? "needs_review" : undefined;
  const effectiveFavoriteFilter = nav.kind === "favorites" || favoritesOnly ? true : undefined;

  const tagsQuery = useQuery({
    queryKey: ["tags", activeCollectionSlug, activeFolderSlug],
    queryFn: () => api.listTags(activeCollectionSlug, activeFolderSlug),
  });

  const itemsQuery = useInfiniteQuery({
    queryKey: [
      "items",
      activeCollectionSlug,
      activeFolderSlug,
      activeReviewStatus,
      effectiveFavoriteFilter,
      selectedTags,
      searchQuery,
      searchMode,
      platform,
      sortOrder,
    ],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      api.listItems({
        collection: activeCollectionSlug,
        folder: activeFolderSlug,
        review_status: activeReviewStatus,
        favorite: effectiveFavoriteFilter,
        tags: selectedTags,
        q: searchMode === "keyword" ? searchQuery || undefined : undefined,
        platform: platform || undefined,
        sort: sortOrder,
        limit: ITEMS_PAGE_SIZE,
        offset: pageParam,
      }),
    getNextPageParam: getNextOffsetPageParam,
    enabled:
      nav.kind === "all" ||
      nav.kind === "favorites" ||
      nav.kind === "review" ||
      nav.kind === "folder" ||
      nav.kind === "collection",
  });

  const items = useMemo(() => dedupeById(itemsQuery.data?.pages), [itemsQuery.data?.pages]);
  const itemsTotal = itemsQuery.data?.pages[itemsQuery.data.pages.length - 1]?.total ?? 0;
  const fetchMoreItems = useCallback(() => {
    if (itemsQuery.hasNextPage && !itemsQuery.isFetchingNextPage) {
      void itemsQuery.fetchNextPage();
    }
  }, [itemsQuery.hasNextPage, itemsQuery.isFetchingNextPage, itemsQuery.fetchNextPage]);

  const sourcesQuery = useInfiniteQuery({
    queryKey: ["sources", sourceSearchQuery, sourcePlatform],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      api.listSources({
        q: sourceSearchQuery || undefined,
        platform: sourcePlatform || undefined,
        limit: SOURCES_PAGE_SIZE,
        offset: pageParam,
      }),
    getNextPageParam: getNextOffsetPageParam,
    enabled: nav.kind === "sources",
    refetchInterval: nav.kind === "sources" ? 5000 : false,
  });

  const sources = useMemo(() => dedupeById(sourcesQuery.data?.pages), [sourcesQuery.data?.pages]);
  const sourcesTotal = sourcesQuery.data?.pages[sourcesQuery.data.pages.length - 1]?.total ?? 0;
  const fetchMoreSources = useCallback(() => {
    if (sourcesQuery.hasNextPage && !sourcesQuery.isFetchingNextPage) {
      void sourcesQuery.fetchNextPage();
    }
  }, [sourcesQuery.hasNextPage, sourcesQuery.isFetchingNextPage, sourcesQuery.fetchNextPage]);

  const vaultsQuery = useQuery({
    queryKey: ["vaults"],
    queryFn: api.listVaults,
    enabled: searchMode === "ask" || nav.kind === "vaults",
  });
  const vaults: ObsidianVault[] = vaultsQuery.data || [];

  const jobsQuery = useInfiniteQuery({
    queryKey: ["jobs"],
    initialPageParam: 0,
    queryFn: ({ pageParam }) =>
      api.listJobs({
        limit: JOBS_PAGE_SIZE,
        offset: pageParam,
      }),
    getNextPageParam: getNextOffsetPageParam,
    enabled: nav.kind === "jobs",
    refetchInterval: nav.kind === "jobs" ? 4000 : false,
  });

  const jobs = useMemo(() => dedupeById(jobsQuery.data?.pages), [jobsQuery.data?.pages]);
  const jobsTotal = jobsQuery.data?.pages[jobsQuery.data.pages.length - 1]?.total ?? 0;
  const fetchMoreJobs = useCallback(() => {
    if (jobsQuery.hasNextPage && !jobsQuery.isFetchingNextPage) {
      void jobsQuery.fetchNextPage();
    }
  }, [jobsQuery.hasNextPage, jobsQuery.isFetchingNextPage, jobsQuery.fetchNextPage]);

  function refreshAll() {
    qc.invalidateQueries({ queryKey: ["health"] });
    qc.invalidateQueries({ queryKey: ["folders"] });
    qc.invalidateQueries({ queryKey: ["collections"] });
    qc.invalidateQueries({ queryKey: ["items"] });
    qc.invalidateQueries({ queryKey: ["tags"] });
    qc.invalidateQueries({ queryKey: ["sources"] });
    qc.invalidateQueries({ queryKey: ["jobs"] });
    qc.invalidateQueries({ queryKey: ["vaults"] });
  }

  async function handleMoveCollectionToFolder(collectionId: string, folderId: string | null) {
    try {
      await api.updateCollection(collectionId, { folder_id: folderId });
      refreshAll();
    } catch {
      // ignore transient error
    }
  }

  useEffect(() => {
    return () => {
      askAbortRef.current?.abort();
    };
  }, []);

  async function handleAskSearch() {
    const query = askDraft.trim();
    if (!query || askLoading) return;
    const history: AskChatTurn[] = askMessages
      .filter((message) => !message.streaming && message.content.trim().length > 0)
      .map((message) => ({
        role: message.role,
        content: message.content,
      }));
    const userMessage: AskChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content: query,
    };
    const assistantId = crypto.randomUUID();
    const initialModel = healthQuery.data?.ask_model ?? null;
    const assistantPlaceholder: AskChatMessage = {
      id: assistantId,
      role: "assistant",
      content: "",
      model: initialModel,
      trace: [],
      statusText: "Starting search…",
      streaming: true,
    };

    askAbortRef.current?.abort();
    const controller = new AbortController();
    askAbortRef.current = controller;

    setAskMessages((prev) => [...prev, userMessage, assistantPlaceholder]);
    setAskDraft("");
    setAskLoading(true);
    setAskError(null);

    const updateAssistant = (updater: (msg: AskChatMessage) => AskChatMessage) => {
      setAskMessages((prev) =>
        prev.map((msg) => (msg.id === assistantId ? updater(msg) : msg))
      );
    };

    try {
      await api.askSearchStream(
        {
          query,
          vault_id: askVaultId || undefined,
          collection: activeCollectionSlug,
          history,
        },
        (event) => {
          if (event.type === "start") {
            updateAssistant((msg) => ({
              ...msg,
              model: event.model ?? msg.model,
              vault_name: event.vault_name ?? msg.vault_name,
            }));
          } else if (event.type === "status") {
            updateAssistant((msg) => ({
              ...msg,
              statusText: event.message,
            }));
          } else if (event.type === "step") {
            updateAssistant((msg) => ({
              ...msg,
              trace: [...(msg.trace || []), event.step],
            }));
          } else if (event.type === "delta") {
            updateAssistant((msg) => ({
              ...msg,
              statusText: "Writing answer…",
              content: msg.content + event.delta,
            }));
          } else if (event.type === "reset_answer") {
            updateAssistant((msg) => ({
              ...msg,
              content: "",
            }));
          } else if (event.type === "done") {
            const result = event.result;
            updateAssistant((msg) => ({
              ...msg,
              content: result.answer,
              hits: result.hits,
              mode: result.mode,
              model: result.model ?? msg.model,
              trace: result.trace ?? msg.trace,
              llm_error: result.llm_error,
              vault_name: result.vault_name,
              statusText: null,
              streaming: false,
            }));
          }
        },
        controller.signal
      );
    } catch (err) {
      if ((err as Error).name === "AbortError") {
        setAskMessages((prev) => prev.filter((msg) => msg.id !== assistantId));
      } else {
        setAskMessages((prev) =>
          prev.filter((msg) => msg.id !== assistantId || msg.content.trim().length > 0)
        );
        setAskError((err as Error).message);
      }
    } finally {
      if (askAbortRef.current === controller) {
        askAbortRef.current = null;
      }
      setAskLoading(false);
    }
  }

  function handleNewAskChat() {
    askAbortRef.current?.abort();
    askAbortRef.current = null;
    setAskLoading(false);
    setAskMessages([]);
    setAskDraft("");
    setAskError(null);
  }

  function toggleTag(slug: string) {
    setSelectedTags((prev) =>
      prev.includes(slug) ? prev.filter((s) => s !== slug) : [...prev, slug]
    );
  }

  async function handleOpenItemById(itemId: string) {
    try {
      const full = await api.getItem(itemId);
      setSelectedItem(full);
    } catch {
      // ignore if deleted
    }
  }

  async function handleToggleFavorite(item: KnowledgeItem) {
    const nextVal = !item.is_favorite;
    const updated = await api.updateItem(item.id, { is_favorite: nextVal });
    if (selectedItem?.id === item.id) {
      setSelectedItem(updated);
    }
    qc.invalidateQueries({ queryKey: ["items"] });
  }

  function handleInspectJob(jobId: string) {
    setFocusedJobId(jobId);
    setNav({ kind: "jobs" });
  }

  const activeCollection =
    nav.kind === "collection" ? collections.find((c) => c.slug === nav.slug) : null;
  const activeFolder =
    nav.kind === "folder" ? folders.find((f) => f.slug === nav.slug) : null;
  const activeFolderCollections = activeFolder
    ? collections.filter((c) => c.folder_id === activeFolder.id)
    : [];

  return (
    <div className="relative flex h-screen overflow-hidden bg-slate-50 text-slate-900">
      {isMobile && !sidebarCollapsed && (
        <button
          type="button"
          aria-label="Close sidebar"
          className="fixed inset-0 z-30 bg-slate-900/30"
          onClick={() => setSidebarCollapsed(true)}
        />
      )}
      {isMobile && !sidebarCollapsed && <div className="w-14 shrink-0" aria-hidden />}
      <CollectionSidebar
        collections={collections}
        folders={folders}
        queuedCount={healthQuery.data?.queued_jobs ?? 0}
        authRequired={authRequired}
        onLogout={onLogout}
        active={nav}
        collapsed={sidebarCollapsed}
        overlay={isMobile}
        onToggleCollapsed={toggleSidebar}
        onMoveCollectionToFolder={handleMoveCollectionToFolder}
        onManageFolders={() => setShowFolderManager(true)}
        onSelect={(next) => {
          setNav(next);
          setSelectedTags([]);
          if (next.kind === "favorites") {
            setFavoritesOnly(false);
          }
          if (next.kind === "collection") {
            const targetCol = collections.find((c) => c.slug === next.slug);
            if (targetCol?.default_view) {
              setViewMode(targetCol.default_view);
            }
          }
          if (next.kind !== "jobs") setFocusedJobId(null);
          if (isMobile) setSidebarCollapsed(true);
          if (scrollContainer && typeof scrollContainer.scrollTo === "function") {
            scrollContainer.scrollTo({ top: 0 });
          }
        }}
      />

      <main ref={setScrollContainer} className="min-w-0 flex-1 overflow-y-auto p-4 sm:p-6">
        <div className="mx-auto max-w-6xl space-y-5">
          <QuickCaptureBar
            collections={collections}
            folders={folders}
            onCaptured={refreshAll}
          />

          {(nav.kind === "all" ||
            nav.kind === "favorites" ||
            nav.kind === "review" ||
            nav.kind === "folder" ||
            nav.kind === "collection") && (
            <>
              <div className="flex items-baseline justify-between">
                <div>
                  <h1 className="text-2xl font-bold tracking-tight text-slate-900">
                    {nav.kind === "all"
                      ? "All Knowledge"
                      : nav.kind === "favorites"
                      ? "Favorites"
                      : nav.kind === "review"
                      ? "Needs Review Inbox"
                      : nav.kind === "folder"
                      ? `${activeFolder?.icon || "📁"} ${activeFolder?.name || nav.slug}`
                      : `${activeCollection?.icon || ""} ${activeCollection?.name || nav.slug}`}
                  </h1>
                  {nav.kind === "review" && (
                    <p className="mt-0.5 text-xs text-slate-500">
                      Items flagged for missing/unverified links, ambiguous URLs, or missing recipe
                      ingredients. Review each reason below and click Approve when resolved.
                    </p>
                  )}
                  {activeCollection?.description && (
                    <p className="mt-0.5 text-xs text-slate-500">{activeCollection.description}</p>
                  )}
                  {nav.kind === "folder" && (
                    <p className="mt-0.5 text-xs text-slate-500">
                      {activeFolderCollections.length > 0
                        ? `Showing all items across: ${activeFolderCollections.map((c) => c.name).join(", ")}`
                        : "No collections assigned to this folder yet."}
                    </p>
                  )}
                </div>
              </div>

              <FilterToolbar
                searchQuery={searchQuery}
                onSearchChange={setSearchQuery}
                searchMode={searchMode}
                onSearchModeChange={setSearchMode}
                tags={tagsQuery.data || []}
                selectedTags={selectedTags}
                onToggleTag={toggleTag}
                platform={platform}
                onPlatformChange={setPlatform}
                sortOrder={sortOrder}
                onToggleSortOrder={() =>
                  setSortOrder((prev) => (prev === "date_desc" ? "date_asc" : "date_desc"))
                }
                favoritesOnly={nav.kind === "favorites" ? true : favoritesOnly}
                onToggleFavoritesOnly={
                  nav.kind === "favorites" ? undefined : () => setFavoritesOnly((v) => !v)
                }
                viewMode={viewMode}
                onViewModeChange={setViewMode}
                total={itemsTotal}
              />

              {searchMode === "ask" && (
                <AskSearchPanel
                  query={askDraft}
                  onQueryChange={setAskDraft}
                  vaults={vaults}
                  vaultId={askVaultId}
                  onVaultIdChange={setAskVaultId}
                  askModel={healthQuery.data?.ask_model}
                  loading={askLoading}
                  messages={askMessages}
                  error={askError}
                  onAsk={handleAskSearch}
                  onNewChat={handleNewAskChat}
                  onOpenItem={handleOpenItemById}
                />
              )}

              {searchMode === "ask" ? null : (
                <>
                  {viewMode === "table" ? (
                    <ItemsTableView
                      items={items}
                      onSelect={setSelectedItem}
                      onToggleFavorite={handleToggleFavorite}
                    />
                  ) : (
                    <ItemsGalleryView
                      items={items}
                      onSelect={setSelectedItem}
                      onToggleFavorite={handleToggleFavorite}
                    />
                  )}
                  <InfiniteScrollFooter
                    loadedCount={items.length}
                    totalCount={itemsTotal}
                    hasNextPage={Boolean(itemsQuery.hasNextPage)}
                    isFetchingNextPage={itemsQuery.isFetchingNextPage}
                    onLoadMore={fetchMoreItems}
                    scrollRoot={scrollContainer}
                    itemLabel="items"
                    showEndSummary={(itemsQuery.data?.pages.length ?? 0) > 1}
                  />
                </>
              )}
            </>
          )}

          {nav.kind === "sources" && (
            <>
              <SourcesView
                sources={sources}
                totalCount={sourcesTotal}
                searchQuery={sourceSearchQuery}
                onSearchChange={setSourceSearchQuery}
                platform={sourcePlatform}
                onPlatformChange={setSourcePlatform}
                onOpenItem={handleOpenItemById}
                onInspectJob={handleInspectJob}
                onRefresh={refreshAll}
              />
              <InfiniteScrollFooter
                loadedCount={sources.length}
                totalCount={sourcesTotal}
                hasNextPage={Boolean(sourcesQuery.hasNextPage)}
                isFetchingNextPage={sourcesQuery.isFetchingNextPage}
                onLoadMore={fetchMoreSources}
                scrollRoot={scrollContainer}
                itemLabel="sources"
                showEndSummary={(sourcesQuery.data?.pages.length ?? 0) > 1}
              />
            </>
          )}

          {nav.kind === "jobs" && (
            <>
              <JobsQueueView
                jobs={jobs}
                focusedJobId={focusedJobId}
                onRefresh={refreshAll}
              />
              <InfiniteScrollFooter
                loadedCount={jobs.length}
                totalCount={jobsTotal}
                hasNextPage={Boolean(jobsQuery.hasNextPage)}
                isFetchingNextPage={jobsQuery.isFetchingNextPage}
                onLoadMore={fetchMoreJobs}
                scrollRoot={scrollContainer}
                itemLabel="jobs"
                showEndSummary={(jobsQuery.data?.pages.length ?? 0) > 1}
              />
            </>
          )}

          {nav.kind === "evaluations" && (
            <EvaluationsView onOpenItem={handleOpenItemById} />
          )}

          {nav.kind === "workflows" && (
            <WorkflowsAndCategoriesSettings
              collections={collections}
              folders={folders}
              onChanged={refreshAll}
            />
          )}

          {nav.kind === "notion" && <NotionSyncSettings collections={collections} />}

          {nav.kind === "vaults" && <VaultsSettings collections={collections} />}

          {nav.kind === "feeds" && <FeedSourcesSettings onEnqueued={refreshAll} />}
        </div>
      </main>

      <ItemDetailDrawer
        item={selectedItem}
        collections={collections}
        folders={folders}
        onClose={() => setSelectedItem(null)}
        onUpdated={refreshAll}
      />

      <FolderManagerModal
        open={showFolderManager}
        folders={folders}
        collections={collections}
        onClose={() => setShowFolderManager(false)}
        onChanged={refreshAll}
      />
    </div>
  );
}
