import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, KnowledgeItem } from "../api/client";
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
  const [sourceSearchQuery, setSourceSearchQuery] = useState("");
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [platform, setPlatform] = useState("");
  const [sourcePlatform, setSourcePlatform] = useState("");
  const [viewMode, setViewMode] = useState<"table" | "gallery">("table");
  const [selectedItem, setSelectedItem] = useState<KnowledgeItem | null>(null);
  const [focusedJobId, setFocusedJobId] = useState<string | null>(null);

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
      platform,
    ],
    queryFn: () =>
      api.listItems({
        collection: activeCollectionSlug,
        review_status: activeReviewStatus,
        tags: selectedTags,
        q: searchQuery || undefined,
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
    <div className="flex h-screen overflow-hidden bg-slate-50 text-slate-900">
      <CollectionSidebar
        collections={collections}
        queuedCount={healthQuery.data?.queued_jobs ?? 0}
        authRequired={authRequired}
        onLogout={onLogout}
        active={nav}
        onSelect={(next) => {
          setNav(next);
          setSelectedTags([]);
          if (next.kind !== "jobs") setFocusedJobId(null);
        }}
      />

      <main className="flex-1 overflow-y-auto p-6">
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
                tags={tagsQuery.data || []}
                selectedTags={selectedTags}
                onToggleTag={toggleTag}
                platform={platform}
                onPlatformChange={setPlatform}
                viewMode={viewMode}
                onViewModeChange={setViewMode}
                total={itemsQuery.data?.total ?? 0}
              />

              {viewMode === "table" ? (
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
