import { useState } from "react";
import {
  Activity,
  ExternalLink,
  FileText,
  GitBranch,
  RefreshCw,
  RotateCcw,
  Search,
} from "lucide-react";
import { api, isHttpUrl, SourceSummary } from "../api/client";

interface Props {
  sources: SourceSummary[];
  totalCount?: number;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  platform: string;
  onPlatformChange: (p: string) => void;
  onOpenItem: (itemId: string) => void;
  onInspectJob: (jobId: string) => void;
  onRefresh: () => void;
}

const JOB_STATUS_BADGE: Record<string, string> = {
  completed: "bg-emerald-100 text-emerald-800",
  needs_review: "bg-amber-100 text-amber-800",
  partial: "bg-amber-100 text-amber-800",
  failed: "bg-rose-100 text-rose-800",
  queued: "bg-slate-100 text-slate-700",
  fetching: "bg-sky-100 text-sky-800",
  transcribing: "bg-sky-100 text-sky-800",
  extracting: "bg-violet-100 text-violet-800",
  resolving: "bg-indigo-100 text-indigo-800",
};

export function SourcesView({
  sources,
  totalCount,
  searchQuery,
  onSearchChange,
  platform,
  onPlatformChange,
  onOpenItem,
  onInspectJob,
  onRefresh,
}: Props) {
  const [onlyEmpty, setOnlyEmpty] = useState(false);
  const [onlyFailed, setOnlyFailed] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);

  const visibleSources = sources.filter((src) => {
    if (onlyEmpty && src.item_count > 0) return false;
    if (onlyFailed && src.latest_job?.status !== "failed") return false;
    return true;
  });

  async function handleRetryOrReExtract(src: SourceSummary) {
    setBusyId(src.id);
    try {
      if (src.latest_job && src.latest_job.status === "failed") {
        await api.retryJob(src.latest_job.id);
      } else {
        await api.reExtractSource(src.id);
      }
      onRefresh();
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-slate-900">By Source URL</h1>
          <p className="mt-0.5 text-xs text-slate-500">
            Validate parsing per captured post/video/email, inspect every extracted item, or jump to
            its ingestion job to retry.
          </p>
        </div>
        <button
          type="button"
          onClick={onRefresh}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Refresh
        </button>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[220px] max-w-sm flex-1">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
          <input
            type="text"
            placeholder="Filter by source URL, title, or author..."
            value={searchQuery}
            onChange={(e) => onSearchChange(e.target.value)}
            className="w-full rounded-lg border border-slate-200 bg-white py-1.5 pl-8 pr-3 text-xs focus:border-slate-400 focus:outline-none"
          />
        </div>

        <select
          value={platform}
          onChange={(e) => onPlatformChange(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
        >
          <option value="">All Platforms</option>
          <option value="youtube">YouTube</option>
          <option value="x">X / Twitter</option>
          <option value="bluesky">Bluesky</option>
          <option value="instagram">Instagram</option>
          <option value="web">Web / GitHub</option>
          <option value="email">Email</option>
          <option value="newsletter">Newsletter</option>
          <option value="note">Note</option>
          <option value="text">Text / Content</option>
        </select>

        <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700">
          <input
            type="checkbox"
            checked={onlyEmpty}
            onChange={(e) => setOnlyEmpty(e.target.checked)}
          />
          0 items
        </label>

        <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700">
          <input
            type="checkbox"
            checked={onlyFailed}
            onChange={(e) => setOnlyFailed(e.target.checked)}
          />
          Failed only
        </label>

        <span className="ml-auto text-xs text-slate-500">
          {totalCount != null && totalCount > sources.length
            ? onlyEmpty || onlyFailed
              ? `${visibleSources.length} matching (${sources.length} of ${totalCount} loaded)`
              : `${sources.length} of ${totalCount} sources`
            : `${visibleSources.length} of ${sources.length} sources`}
        </span>
      </div>

      {visibleSources.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
          No source URLs match the current filters.
        </div>
      ) : (
        <div className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white shadow-sm">
          {visibleSources.map((src) => {
            const job = src.latest_job;
            const hasHttpUrl = isHttpUrl(src.canonical_url);
            return (
              <div key={src.id} className="p-4 space-y-2.5">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-slate-600">
                        {src.platform}
                      </span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-xs font-semibold ${
                          src.item_count > 0
                            ? "bg-emerald-50 text-emerald-700 border border-emerald-200"
                            : "bg-amber-50 text-amber-800 border border-amber-200"
                        }`}
                      >
                        {src.item_count} {src.item_count === 1 ? "item" : "items"}
                      </span>
                      {job && (
                        <span
                          className={`rounded px-2 py-0.5 text-[11px] font-semibold ${
                            JOB_STATUS_BADGE[job.status] || "bg-slate-100 text-slate-700"
                          }`}
                        >
                          {job.status}
                        </span>
                      )}
                      {hasHttpUrl && src.title && (
                        <span className="truncate text-xs font-medium text-slate-700">
                          {src.title}
                        </span>
                      )}
                    </div>

                    {hasHttpUrl ? (
                      <a
                        href={src.canonical_url}
                        target="_blank"
                        rel="noreferrer"
                        className="inline-flex max-w-full items-center gap-1 text-sm font-medium text-sky-700 hover:underline"
                      >
                        <span className="truncate">{src.canonical_url}</span>
                        <ExternalLink className="h-3.5 w-3.5 shrink-0" />
                      </a>
                    ) : (
                      <div className="flex flex-wrap items-center gap-2 text-sm font-medium text-slate-800">
                        <span className="truncate">{src.title || src.canonical_url}</span>
                        {src.author_handle && (
                          <span className="text-xs font-normal text-slate-500">
                            from {src.author_handle}
                          </span>
                        )}
                      </div>
                    )}

                    {job?.error_message && (
                      <p className="text-xs text-rose-700">
                        [{job.error_code || "error"}] {job.error_message}
                      </p>
                    )}
                  </div>

                  <div className="flex shrink-0 items-center gap-2">
                    {job && (
                      <button
                        type="button"
                        onClick={() => onInspectJob(job.id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
                      >
                        <Activity className="h-3.5 w-3.5" /> View Job
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={busyId === src.id}
                      onClick={() => handleRetryOrReExtract(src)}
                      className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      {job?.status === "failed" ? "Retry" : "Re-extract"}
                    </button>
                  </div>
                </div>

                {src.items.length > 0 && (
                  <div className="flex flex-wrap gap-1.5 pt-1">
                    {src.items.map((it) => (
                      <div
                        key={it.id}
                        className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 text-xs"
                      >
                        <button
                          type="button"
                          onClick={() => onOpenItem(it.id)}
                          className="inline-flex items-center gap-1.5 px-2.5 py-1 font-medium text-slate-800 hover:text-sky-700"
                        >
                          <FileText className="h-3.5 w-3.5 text-slate-400" />
                          <span>{it.title}</span>
                          {it.collection_slug && (
                            <span className="text-[10px] text-slate-400">
                              ({it.collection_slug})
                            </span>
                          )}
                        </button>
                        {it.source_url && (
                          <a
                            href={it.source_url}
                            target="_blank"
                            rel="noreferrer"
                            title={it.source_url}
                            className="border-l border-slate-200 px-1.5 py-1 text-sky-700 hover:bg-slate-100"
                          >
                            <GitBranch className="h-3 w-3" />
                          </a>
                        )}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
