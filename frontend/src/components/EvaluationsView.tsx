import { useEffect, useState } from "react";
import { Loader2, Microscope, RefreshCw, Trash2 } from "lucide-react";
import { api, ExtractionEvaluation } from "../api/client";

const CATEGORY_COLORS: Record<string, string> = {
  search_tool_failure: "bg-rose-100 text-rose-800",
  rate_limited: "bg-rose-100 text-rose-800",
  search_query_mismatch: "bg-amber-100 text-amber-800",
  missed_in_source_text: "bg-orange-100 text-orange-800",
  url_verification_rejected: "bg-purple-100 text-purple-800",
  prompt_gap: "bg-sky-100 text-sky-800",
  wrong_collection: "bg-indigo-100 text-indigo-800",
  other: "bg-slate-100 text-slate-700",
};

interface Props {
  onOpenItem: (itemId: string) => void;
}

export function EvaluationsView({ onOpenItem }: Props) {
  const [evaluations, setEvaluations] = useState<ExtractionEvaluation[]>([]);
  const [category, setCategory] = useState<string>("");
  const [loading, setLoading] = useState(true);

  async function load() {
    setLoading(true);
    try {
      const rows = await api.listEvaluations(category ? { category } : undefined);
      setEvaluations(rows);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    load().catch(() => {});
  }, [category]);

  useEffect(() => {
    if (!evaluations.some((e) => e.status === "running")) return;
    const t = setInterval(() => {
      api
        .listEvaluations(category ? { category } : undefined)
        .then(setEvaluations)
        .catch(() => {});
    }, 2500);
    return () => clearInterval(t);
  }, [evaluations, category]);

  async function handleDelete(id: string) {
    await api.deleteEvaluation(id);
    setEvaluations((prev) => prev.filter((e) => e.id !== id));
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight text-slate-900">
            <Microscope className="h-6 w-6 text-indigo-600" /> Evaluator Insights
          </h1>
          <p className="mt-0.5 text-xs text-slate-500">
            Automatic root-cause analyses triggered whenever you fix a Needs Review item, so you can harden prompts and tools.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={category}
            onChange={(e) => setCategory(e.target.value)}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
          >
            <option value="">All categories</option>
            <option value="search_tool_failure">search_tool_failure</option>
            <option value="search_query_mismatch">search_query_mismatch</option>
            <option value="rate_limited">rate_limited</option>
            <option value="missed_in_source_text">missed_in_source_text</option>
            <option value="url_verification_rejected">url_verification_rejected</option>
            <option value="prompt_gap">prompt_gap</option>
            <option value="wrong_collection">wrong_collection</option>
            <option value="other">other</option>
          </select>
          <button
            type="button"
            onClick={() => load()}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        </div>
      </div>

      {loading && evaluations.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
          Loading evaluations…
        </div>
      ) : evaluations.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-xs text-slate-500">
          No evaluations yet. Edit and save any item in <strong>Needs Review</strong> (or click{" "}
          <strong>Diagnose</strong> in an item drawer) to run the evaluator agent.
        </div>
      ) : (
        <div className="space-y-3">
          {evaluations.map((ev) => (
            <div
              key={ev.id}
              className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-2.5 text-xs"
            >
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <button
                      type="button"
                      onClick={() => onOpenItem(ev.knowledge_item_id)}
                      className="font-semibold text-slate-900 hover:text-indigo-600 hover:underline"
                    >
                      {ev.knowledge_item_title || ev.knowledge_item_id}
                    </button>
                    {ev.status === "running" ? (
                      <span className="inline-flex items-center gap-1 rounded-full bg-indigo-100 px-2 py-0.5 text-[11px] font-medium text-indigo-800">
                        <Loader2 className="h-3 w-3 animate-spin" /> Analyzing…
                      </span>
                    ) : ev.status === "failed" ? (
                      <span className="rounded-full bg-rose-100 px-2 py-0.5 text-[11px] font-medium text-rose-800">
                        failed
                      </span>
                    ) : (
                      ev.root_cause_category && (
                        <span
                          className={`rounded-full px-2 py-0.5 font-mono text-[11px] font-medium ${
                            CATEGORY_COLORS[ev.root_cause_category] || CATEGORY_COLORS.other
                          }`}
                        >
                          {ev.root_cause_category}
                        </span>
                      )
                    )}
                    <span className="text-[11px] text-slate-400">
                      {new Date(ev.created_at).toLocaleString()}
                    </span>
                  </div>

                  {Object.keys(ev.changes || {}).length > 0 && (
                    <div className="flex flex-wrap gap-1.5 text-[11px] text-slate-600">
                      {Object.entries(ev.changes).map(([field, diff]) => (
                        <span
                          key={field}
                          className="rounded bg-slate-100 px-1.5 py-0.5 font-mono"
                        >
                          {field}: {JSON.stringify(diff.before)} → {JSON.stringify(diff.after)}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  onClick={() => handleDelete(ev.id)}
                  title="Delete evaluation"
                  className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>

              {ev.error_message && (
                <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-rose-800">
                  {ev.error_message}
                </div>
              )}

              {ev.summary && <p className="font-medium text-slate-800">{ev.summary}</p>}

              {ev.diagnosis_markdown && (
                <pre className="whitespace-pre-wrap rounded-lg bg-slate-50 p-3 font-sans text-slate-700 leading-relaxed">
                  {ev.diagnosis_markdown}
                </pre>
              )}

              <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
                {ev.suggested_prompt_fix && (
                  <div className="rounded-lg border border-sky-200 bg-sky-50/70 p-2.5">
                    <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-sky-900">
                      Suggested Prompt / Instructions Fix
                    </div>
                    <p className="text-sky-950 whitespace-pre-wrap">{ev.suggested_prompt_fix}</p>
                  </div>
                )}
                {ev.suggested_tool_fix && (
                  <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-2.5">
                    <div className="mb-1 text-[11px] font-semibold uppercase tracking-wide text-amber-900">
                      Suggested Tool / Config Fix
                    </div>
                    <p className="text-amber-950 whitespace-pre-wrap">{ev.suggested_tool_fix}</p>
                  </div>
                )}
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
