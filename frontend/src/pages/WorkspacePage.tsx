import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, AskChatTurn, KnowledgeItem, ObsidianVault } from "../api/client";
import { CollectionSidebar, NavSection } from "../components/CollectionSidebar";
import { EvaluationsView } from "../components/EvaluationsView";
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
  const [sourceSearchQuery, setSourceSearchQuery] = useState("");
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [platform, setPlatform] = useState("");
  const [sourcePlatform, setSourcePlatform] = useState("");
  const [viewMode, setViewMode] = useState<"table" | "gallery">("table");
  const [selectedItem, setSelectedItem] = useState<KnowledgeItem | null>(null);
  const [focusedJobId, setFocusedJobId] = useState<string | null>(null);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(readInitialSidebarCollapsed);
  const [isMobile, setIsMobile] = useState(isMobileViewport);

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
    refetchInterval: 4000,
  });

  const collectionsQuery = useQuery({
    queryKey: ["collections"],
    queryFn: api.listCollections,
  });
  const collections = collectionsQuery.data || [];

  const activeCollectionSlug = nav.kind === "collection" ? nav.slug : undefined;
  const activeReviewStatus = nav.kind === "review" ? "needs_review" : undefined;

  const tagsQuery = useQuery({
    queryKey: ["tags", activeCollectionSlug],
    queryFn: () => api.listTags(activeCollectionSlug),
  });

  const itemsQuery = useQuery({
    queryKey: [
      "items",
      activeCollectionSlug,
      activeReviewStatus,
      selectedTags,
      searchQuery,
      searchMode,
      platform,
    ],
    queryFn: () =>
      api.listItems({
        collection: activeCollectionSlug,
        review_status: activeReviewStatus,
        tags: selectedTags,
        q: searchMode === "keyword" ? searchQuery || undefined : undefined,
        platform: platform || undefined,
      }),
    enabled: nav.kind === "all" || nav.kind === "review" || nav.kind === "collection",
  });

  const sourcesQuery = useQuery({
    queryKey: ["sources", sourceSearchQuery, sourcePlatform],
    queryFn: () =>
      api.listSources({
        q: sourceSearchQuery || undefined,
        platform: sourcePlatform || undefined,
      }),
    enabled: nav.kind === "sources",
    refetchInterval: nav.kind === "sources" ? 5000 : false,
  });

  const vaultsQuery = useQuery({
    queryKey: ["vaults"],
    queryFn: api.listVaults,
    enabled: searchMode === "ask" || nav.kind === "vaults",
  });
  const vaults: ObsidianVault[] = vaultsQuery.data || [];

  const jobsQuery = useQuery({
    queryKey: ["jobs"],
    queryFn: () => api.listJobs(),
    refetchInterval: nav.kind === "jobs" ? 4000 : false,
  });

  function refreshAll() {
    qc.invalidateQueries({ queryKey: ["health"] });
    qc.invalidateQueries({ queryKey: ["collections"] });
    qc.invalidateQueries({ queryKey: ["items"] });
    qc.invalidateQueries({ queryKey: ["tags"] });
    qc.invalidateQueries({ queryKey: ["sources"] });
    qc.invalidateQueries({ queryKey: ["jobs"] });
    qc.invalidateQueries({ queryKey: ["vaults"] });
  }

  async function handleAskSearch() {
    const query = askDraft.trim();
    if (!query || askLoading) return;
    const history: AskChatTurn[] = askMessages.map((message) => ({
      role: message.role,
      content: message.content,
    }));
    const userMessage: AskChatMessage = {
      id: crypto.randomUUID(),
      role: "user",
      content: query,
    };
    setAskMessages((prev) => [...prev, userMessage]);
    setAskDraft("");
    setAskLoading(true);
    setAskError(null);
    try {
      const result = await api.askSearch({
        query,
        vault_id: askVaultId || undefined,
        collection: activeCollectionSlug,
        history,
      });
      setAskMessages((prev) => [
        ...prev,
        {
          id: crypto.randomUUID(),
          role: "assistant",
          content: result.answer,
          hits: result.hits,
          mode: result.mode,
          llm_error: result.llm_error,
          vault_name: result.vault_name,
        },
      ]);
    } catch (err) {
      setAskError((err as Error).message);
    } finally {
      setAskLoading(false);
    }
  }

  function handleNewAskChat() {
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

  function handleInspectJob(jobId: string) {
    setFocusedJobId(jobId);
    setNav({ kind: "jobs" });
  }

  const activeCollection =
    nav.kind === "collection" ? collections.find((c) => c.slug === nav.slug) : null;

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
        queuedCount={healthQuery.data?.queued_jobs ?? 0}
        authRequired={authRequired}
        onLogout={onLogout}
        active={nav}
        collapsed={sidebarCollapsed}
        overlay={isMobile}
        onToggleCollapsed={toggleSidebar}
        onSelect={(next) => {
          setNav(next);
          setSelectedTags([]);
          if (next.kind !== "jobs") setFocusedJobId(null);
          if (isMobile) setSidebarCollapsed(true);
        }}
      />

      <main className="min-w-0 flex-1 overflow-y-auto p-4 sm:p-6">
        <div className="mx-auto max-w-6xl space-y-5">
          <QuickCaptureBar collections={collections} onCaptured={refreshAll} />

          {(nav.kind === "all" || nav.kind === "review" || nav.kind === "collection") && (
            <>
              <div className="flex items-baseline justify-between">
                <div>
                  <h1 className="text-2xl font-bold tracking-tight text-slate-900">
                    {nav.kind === "all"
                      ? "All Knowledge"
                      : nav.kind === "review"
                      ? "Needs Review Inbox"
                      : `${activeCollection?.icon || ""} ${activeCollection?.name || nav.slug}`}
                  </h1>
                  {activeCollection?.description && (
                    <p className="mt-0.5 text-xs text-slate-500">{activeCollection.description}</p>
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
                viewMode={viewMode}
                onViewModeChange={setViewMode}
                total={itemsQuery.data?.total ?? 0}
              />

              {searchMode === "ask" && (
                <AskSearchPanel
                  query={askDraft}
                  onQueryChange={setAskDraft}
                  vaults={vaults}
                  vaultId={askVaultId}
                  onVaultIdChange={setAskVaultId}
                  loading={askLoading}
                  messages={askMessages}
                  error={askError}
                  onAsk={handleAskSearch}
                  onNewChat={handleNewAskChat}
                  onOpenItem={handleOpenItemById}
                />
              )}

              {searchMode === "ask" ? null : viewMode === "table" ? (
                <ItemsTableView
                  items={itemsQuery.data?.items || []}
                  onSelect={setSelectedItem}
                />
              ) : (
                <ItemsGalleryView
                  items={itemsQuery.data?.items || []}
                  onSelect={setSelectedItem}
                />
              )}
            </>
          )}

          {nav.kind === "sources" && (
            <SourcesView
              sources={sourcesQuery.data?.items || []}
              searchQuery={sourceSearchQuery}
              onSearchChange={setSourceSearchQuery}
              platform={sourcePlatform}
              onPlatformChange={setSourcePlatform}
              onOpenItem={handleOpenItemById}
              onInspectJob={handleInspectJob}
              onRefresh={refreshAll}
            />
          )}

          {nav.kind === "jobs" && (
            <JobsQueueView
              jobs={jobsQuery.data?.items || []}
              focusedJobId={focusedJobId}
              onRefresh={refreshAll}
            />
          )}

          {nav.kind === "evaluations" && (
            <EvaluationsView onOpenItem={handleOpenItemById} />
          )}

          {nav.kind === "workflows" && (
            <WorkflowsAndCategoriesSettings collections={collections} onChanged={refreshAll} />
          )}

          {nav.kind === "notion" && <NotionSyncSettings collections={collections} />}

          {nav.kind === "vaults" && <VaultsSettings collections={collections} />}

          {nav.kind === "feeds" && <FeedSourcesSettings onEnqueued={refreshAll} />}
        </div>
      </main>

      <ItemDetailDrawer
        item={selectedItem}
        collections={collections}
        onClose={() => setSelectedItem(null)}
        onUpdated={refreshAll}
      />
    </div>
  );
}
