import { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, RefreshCw } from "lucide-react";
import { api, IngestionJob, isHttpUrl } from "../api/client";

interface Props {
  jobs: IngestionJob[];
  focusedJobId?: string | null;
  onRefresh: () => void;
}

const STATUS_BADGE: Record<string, string> = {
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

const MODEL_PRESETS = [
  "google:gemini-helium",
  "google:gemini-3.5-flash-lite",
  "google:gemini-4-neon",
  "google:gemini-4-carbon",
  "openai:gpt-6-luna",
  "anthropic:claude-sonnet-4-5",
];

export function JobsQueueView({ jobs, focusedJobId, onRefresh }: Props) {
  const [expandedId, setExpandedId] = useState<string | null>(focusedJobId || null);
  const [detailMap, setDetailMap] = useState<Record<string, IngestionJob>>({});
  const [manualText, setManualText] = useState<Record<string, string>>({});
  const [retryModel, setRetryModel] = useState<Record<string, string>>({});

  useEffect(() => {
    if (!focusedJobId) return;
    setExpandedId(focusedJobId);
    api
      .getJob(focusedJobId)
      .then((full) => setDetailMap((prev) => ({ ...prev, [focusedJobId]: full })))
      .catch(() => {});
    const el = document.getElementById(`job-row-${focusedJobId}`);
    if (el && typeof el.scrollIntoView === "function") {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [focusedJobId]);

  async function toggleExpand(job: IngestionJob) {
    if (expandedId === job.id) {
      setExpandedId(null);
      return;
    }
    setExpandedId(job.id);
    try {
      const full = await api.getJob(job.id);
      setDetailMap((prev) => ({ ...prev, [job.id]: full }));
    } catch {
      // fallback to summary
    }
  }

  async function handleRetry(jobId: string) {
    const pasted = manualText[jobId]?.trim();
    const modelOverride = retryModel[jobId]?.trim();
    await api.retryJob(jobId, {
      manual_text: pasted || undefined,
      model_override: modelOverride || undefined,
    });
    onRefresh();
  }

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Ingestion Queue & Agent Traces</h2>
          <p className="text-xs text-slate-500">
            Track fetch, transcription, bounded tool-calling agent turns, and token/cost usage.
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

      {jobs.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-8 text-center text-sm text-slate-500">
          No ingestion jobs yet.
        </div>
      ) : (
        <div className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white shadow-sm">
          {jobs.map((job) => {
            const expanded = expandedId === job.id;
            const focused = focusedJobId === job.id;
            const detail = detailMap[job.id] || job;
            return (
              <div
                key={job.id}
                id={`job-row-${job.id}`}
                className={`p-3.5 ${focused ? "bg-sky-50/60" : ""}`}
              >
                <div className="flex items-center justify-between gap-3">
                  <button
                    type="button"
                    onClick={() => toggleExpand(job)}
                    className="flex min-w-0 flex-1 items-center gap-2 text-left"
                  >
                    {expanded ? (
                      <ChevronDown className="h-4 w-4 shrink-0 text-slate-400" />
                    ) : (
                      <ChevronRight className="h-4 w-4 shrink-0 text-slate-400" />
                    )}
                    <span
                      className={`shrink-0 rounded px-2 py-0.5 text-[11px] font-semibold ${
                        STATUS_BADGE[job.status] || "bg-slate-100 text-slate-700"
                      }`}
                    >
                      {job.status}
                    </span>
                    <span className="shrink-0 text-xs uppercase text-slate-400">{job.platform}</span>
                    {job.feed_source_name && (
                      <span
                        title={`From feed: ${job.feed_source_name}`}
                        className="shrink-0 rounded bg-indigo-50 px-1.5 py-0.5 text-[11px] font-medium text-indigo-700"
                      >
                        {job.feed_source_name}
                      </span>
                    )}
                    <span className="truncate text-sm font-medium text-slate-800">
                      {isHttpUrl(job.canonical_url)
                        ? job.canonical_url
                        : job.source_title || job.canonical_url}
                    </span>
                  </button>

                  <div className="flex shrink-0 items-center gap-3 text-xs text-slate-500">
                    <span
                      className="text-[11px] text-slate-400"
                      title={
                        job.completed_at
                          ? `Completed: ${new Date(job.completed_at).toLocaleString()} (Queued: ${new Date(job.created_at).toLocaleString()})`
                          : `Queued: ${new Date(job.created_at).toLocaleString()}`
                      }
                    >
                      {new Date(job.completed_at || job.created_at).toLocaleString([], {
                        month: "short",
                        day: "numeric",
                        hour: "numeric",
                        minute: "2-digit",
                      })}
                    </span>
                    <span>{job.items_extracted_count} items</span>
                    {job.extractor_model ? (
                      <span
                        title={`Model used: ${job.extractor_model} (backend: ${job.extractor_backend})`}
                        className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-700"
                      >
                        {job.extractor_model}
                      </span>
                    ) : job.model_override ? (
                      <span
                        title={`Queued with model override: ${job.model_override}`}
                        className="rounded bg-violet-50 px-1.5 py-0.5 font-mono text-[11px] text-violet-700"
                      >
                        {job.model_override}
                      </span>
                    ) : (
                      <span>{job.extractor_backend}</span>
                    )}
                    <button
                      type="button"
                      onClick={() => handleRetry(job.id)}
                      className="rounded border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
                    >
                      Retry
                    </button>
                  </div>
                </div>

                {job.error_message && (
                  <p className="mt-1.5 pl-6 text-xs text-rose-700">
                    [{job.error_code || "error"}] {job.error_message}
                  </p>
                )}

                {expanded && (
                  <div className="mt-3 space-y-2.5 border-t border-slate-100 pl-6 pt-3 text-xs">
                    <div className="flex flex-wrap gap-4 text-slate-600">
                      <span>Stage: {detail.last_stage_completed || "—"}</span>
                      <span>
                        Model:{" "}
                        <span className="font-mono text-slate-800">
                          {detail.extractor_model || detail.model_override || "—"}
                        </span>
                      </span>
                      <span>
                        Attempts: {detail.attempts}/{detail.max_attempts}
                      </span>
                      {detail.input_tokens != null && (
                        <span>
                          Tokens: {detail.input_tokens} in / {detail.output_tokens || 0} out
                        </span>
                      )}
                      {detail.estimated_cost_usd != null && (
                        <span>Est. Cost: ${detail.estimated_cost_usd.toFixed(4)}</span>
                      )}
                    </div>

                    {detail.agent_trace && detail.agent_trace.length > 0 && (
                      <div className="rounded-lg border border-slate-200 bg-slate-50 p-2.5">
                        <div className="mb-1.5 font-semibold text-slate-700">
                          Agent Tool Trace ({detail.agent_trace.length} calls)
                        </div>
                        <div className="space-y-1 font-mono text-[11px]">
                          {detail.agent_trace.map((step, idx) => (
                            <div key={idx} className="flex flex-wrap gap-2 text-slate-700">
                              <span className="font-semibold text-indigo-700">
                                #{step.turn} {step.tool}
                              </span>
                              <span className="text-slate-500">({step.args_summary})</span>
                              <span>→ {step.result_summary}</span>
                              <span className="text-slate-400">[{step.duration_ms}ms]</span>
                            </div>
                          ))}
                        </div>
                      </div>
                    )}

                    <div className="flex flex-wrap gap-2">
                      <input
                        type="text"
                        aria-label="Retry model override"
                        list="lifeorg-queue-model-presets"
                        placeholder="Model override (optional, e.g. google:gemini-4-neon)"
                        value={retryModel[job.id] || ""}
                        onChange={(e) =>
                          setRetryModel((prev) => ({ ...prev, [job.id]: e.target.value }))
                        }
                        className="w-64 rounded-lg border border-slate-200 px-2.5 py-1 font-mono text-xs"
                      />
                      <input
                        type="text"
                        placeholder="Optional fallback text to retry with..."
                        value={manualText[job.id] || ""}
                        onChange={(e) =>
                          setManualText((prev) => ({ ...prev, [job.id]: e.target.value }))
                        }
                        className="min-w-[200px] flex-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs"
                      />
                      <button
                        type="button"
                        onClick={() => handleRetry(job.id)}
                        className="rounded-lg bg-slate-900 px-3 py-1 text-xs font-medium text-white"
                      >
                        Retry Now
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
      <datalist id="lifeorg-queue-model-presets">
        {MODEL_PRESETS.map((model) => (
          <option key={model} value={model} />
        ))}
      </datalist>
    </div>
  );
}
