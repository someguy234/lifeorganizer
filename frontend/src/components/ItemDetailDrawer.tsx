import { useEffect, useState } from "react";
import { AlertTriangle, Check, ChefHat, ExternalLink, Loader2, Microscope, RefreshCw, Star, Trash2, X } from "lucide-react";
import {
  api,
  Collection,
  CollectionFolder,
  ExtractionEvaluation,
  isHttpUrl,
  KnowledgeItem,
  RecipeData,
} from "../api/client";
import { RecipeDetailSection } from "./RecipeDetailSection";
import { renderGroupedCollectionOptions } from "../utils/collectionGrouping";

interface Props {
  item: KnowledgeItem | null;
  collections: Collection[];
  folders?: CollectionFolder[];
  onClose: () => void;
  onUpdated: () => void;
}

const REEXTRACT_MODEL_PRESETS = [
  "google:gemini-helium",
  "google:gemini-3.5-flash-lite",
  "google:gemini-4-neon",
  "google:gemini-4-carbon",
  "openai:gpt-6-luna",
  "anthropic:claude-sonnet-4-5",
];

export function ItemDetailDrawer({ item, collections, folders = [], onClose, onUpdated }: Props) {
  const [detail, setDetail] = useState<KnowledgeItem | null>(item);
  const [title, setTitle] = useState("");
  const [topic, setTopic] = useState("");
  const [collectionId, setCollectionId] = useState("");
  const [summaryWhat, setSummaryWhat] = useState("");
  const [summaryGoodFor, setSummaryGoodFor] = useState("");
  const [sourceUrl, setSourceUrl] = useState("");
  const [tagsText, setTagsText] = useState("");
  const [themesText, setThemesText] = useState("");
  const [userNotes, setUserNotes] = useState("");
  const [reExtractModel, setReExtractModel] = useState("");
  const [saving, setSaving] = useState(false);
  const [evaluations, setEvaluations] = useState<ExtractionEvaluation[]>([]);

  useEffect(() => {
    if (!item) {
      setDetail(null);
      setEvaluations([]);
      return;
    }
    setDetail(item);
    setTitle(item.title);
    setTopic(item.topic || "");
    setCollectionId(item.collection_id);
    setSummaryWhat(item.summary_what);
    setSummaryGoodFor(item.summary_good_for);
    setSourceUrl(item.source_url || "");
    setTagsText(item.tags.map((t) => t.name).join(", "));
    setThemesText((item.themes || []).join(", "));
    setUserNotes(item.user_notes || "");
    setReExtractModel("");
    api.getItem(item.id).then(setDetail).catch(() => {});
    api.listEvaluations({ knowledge_item_id: item.id, limit: 5 }).then(setEvaluations).catch(() => {});
  }, [item]);

  useEffect(() => {
    if (!detail || !evaluations.some((e) => e.status === "running")) return;
    const t = setInterval(() => {
      api
        .listEvaluations({ knowledge_item_id: detail.id, limit: 5 })
        .then(setEvaluations)
        .catch(() => {});
    }, 2000);
    return () => clearInterval(t);
  }, [detail, evaluations]);

  if (!detail) return null;

  async function savePatch(extra: Record<string, unknown> = {}) {
    if (!detail) return;
    setSaving(true);
    try {
      const updated = await api.updateItem(detail.id, {
        title,
        topic: topic.trim() || null,
        collection_id: collectionId,
        summary_what: summaryWhat,
        summary_good_for: summaryGoodFor,
        source_url: sourceUrl.trim() || null,
        tags: tagsText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        themes: themesText
          .split(",")
          .map((s) => s.trim())
          .filter(Boolean),
        user_notes: userNotes.trim() || null,
        ...extra,
      });
      setDetail(updated);
      onUpdated();
      api.listEvaluations({ knowledge_item_id: detail.id, limit: 5 }).then(setEvaluations).catch(() => {});
    } finally {
      setSaving(false);
    }
  }

  async function handleToggleFavorite() {
    if (!detail) return;
    const nextVal = !detail.is_favorite;
    setDetail({ ...detail, is_favorite: nextVal });
    try {
      const updated = await api.updateItem(detail.id, { is_favorite: nextVal });
      setDetail(updated);
      onUpdated();
    } catch {
      setDetail({ ...detail, is_favorite: !nextVal });
    }
  }

  async function handleRunEvaluator() {
    if (!detail) return;
    const ev = await api.triggerItemEvaluation(detail.id);
    setEvaluations((prev) => [ev, ...prev]);
  }

  async function handleDelete() {
    if (!detail) return;
    await api.deleteItem(detail.id);
    onUpdated();
    onClose();
  }

  async function handleReExtract() {
    if (!detail) return;
    await api.reExtractSource(
      detail.source_post_id,
      "default",
      reExtractModel.trim() || undefined
    );
    onUpdated();
  }

  const isCocktailContext =
    Boolean(detail.recipe?.is_cocktail) ||
    detail.item_type === "cocktail" ||
    detail.collection_slug === "cocktails";

  async function handleSaveRecipe(updatedRecipe: RecipeData) {
    if (!detail) return;
    const isDrink = Boolean(updatedRecipe.is_cocktail || isCocktailContext);
    await savePatch({
      recipe: isDrink ? { ...updatedRecipe, is_cocktail: true } : updatedRecipe,
      item_type: isDrink ? "cocktail" : "recipe",
    });
  }

  const isRecipeContext =
    Boolean(detail.recipe) ||
    isCocktailContext ||
    detail.item_type === "recipe" ||
    detail.collection_slug === "recipes";

  const deepPostUrl =
    detail.provenance_timestamp_sec && detail.platform === "youtube"
      ? `${detail.original_post_url}${detail.original_post_url.includes("?") ? "&" : "?"}t=${detail.provenance_timestamp_sec}`
      : detail.original_post_url;

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/30">
      <div
        className={`flex h-full w-full flex-col bg-white shadow-xl ${
          isRecipeContext ? "max-w-2xl" : "max-w-xl"
        }`}
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleToggleFavorite}
              aria-label={detail.is_favorite ? "Remove from favorites" : "Add to favorites"}
              aria-pressed={Boolean(detail.is_favorite)}
              title={detail.is_favorite ? "Remove from favorites" : "Add to favorites"}
              className="rounded-lg p-1 text-slate-400 transition hover:bg-amber-50 hover:text-amber-500"
            >
              <Star
                className={`h-5 w-5 ${
                  detail.is_favorite ? "fill-amber-400 text-amber-500" : "text-slate-400"
                }`}
              />
            </button>
            <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
              {detail.review_status}
            </span>
            {detail.extractor_model && (
              <span
                title="Model used to extract this item"
                className="rounded bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-700"
              >
                {detail.extractor_model}
              </span>
            )}
            {detail.notion_sync_status && (
              <span className="rounded bg-emerald-50 px-2 py-0.5 text-xs text-emerald-700">
                Notion: {detail.notion_sync_status}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 space-y-4 overflow-y-auto p-5 text-sm">
          {detail.review_status === "needs_review" && (
            <div
              role="alert"
              className="flex items-start justify-between gap-3 rounded-xl border border-amber-300 bg-amber-50 p-3 text-xs text-amber-950"
            >
              <div className="flex items-start gap-2">
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                <div>
                  <div className="font-semibold text-amber-900">Why this needs review</div>
                  <p className="mt-0.5 leading-relaxed text-amber-800">
                    {detail.review_reason ||
                      "Source URL or extracted details need confirmation. Update if needed, or click Save & Approve."}
                  </p>
                </div>
              </div>
              <button
                type="button"
                disabled={saving}
                onClick={() =>
                  savePatch({
                    review_status: "approved",
                    source_url_confidence: sourceUrl ? "verified" : detail.source_url_confidence,
                  })
                }
                className="shrink-0 rounded-lg bg-amber-900 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-amber-800 disabled:opacity-50"
              >
                Approve
              </button>
            </div>
          )}

          <div>
            <label className="text-xs font-medium text-slate-500">Title</label>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-1.5 font-medium"
            />
          </div>

          {detail.recipe ? (
            <RecipeDetailSection
              title={title || detail.title}
              recipe={detail.recipe}
              isCocktail={isCocktailContext}
              thumbnailUrl={detail.thumbnail_url}
              originalPostUrl={detail.original_post_url}
              platform={detail.platform}
              saving={saving}
              onSaveRecipe={handleSaveRecipe}
            />
          ) : isRecipeContext ? (
            <div className="flex items-center justify-between rounded-xl border border-dashed border-slate-300 bg-slate-50 p-3.5 text-xs text-slate-600">
              <span>No structured ingredients or steps extracted yet.</span>
              <button
                type="button"
                onClick={() =>
                  handleSaveRecipe({
                    is_cocktail: isCocktailContext,
                    servings: isCocktailContext ? 1 : 4,
                    servings_unit: isCocktailContext ? "cocktail" : "servings",
                    ingredient_source: "manual",
                    ingredients: [],
                    instructions: [],
                    notes: [],
                  })
                }
                className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 font-medium text-white hover:bg-slate-800"
              >
                <ChefHat className="h-3.5 w-3.5" />{" "}
                {isCocktailContext ? "Add Structured Cocktail" : "Add Structured Recipe"}
              </button>
            </div>
          ) : null}

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-xs font-medium text-slate-500">Top-Level Collection</label>
              <select
                value={collectionId}
                onChange={(e) => setCollectionId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
              >
                {renderGroupedCollectionOptions(collections, folders)}
              </select>
            </div>
            <div>
              <label className="text-xs font-medium text-slate-500">Topic (Politics / Subject)</label>
              <input
                value={topic}
                onChange={(e) => setTopic(e.target.value)}
                placeholder="Core topic or issue..."
                className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
              />
            </div>
          </div>

          <div>
            <label className="text-xs font-medium text-slate-500">
              What it does / What it&apos;s talking about
            </label>
            <textarea
              rows={3}
              value={summaryWhat}
              onChange={(e) => setSummaryWhat(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-1.5 text-xs"
            />
          </div>

          <div>
            <label className="text-xs font-medium text-slate-500">
              What it&apos;s good for / Key takeaway
            </label>
            <textarea
              rows={2}
              value={summaryGoodFor}
              onChange={(e) => setSummaryGoodFor(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-1.5 text-xs"
            />
          </div>

          <div>
            <label className="text-xs font-medium text-slate-500">
              Source URL ({detail.source_url_confidence})
            </label>
            <input
              value={sourceUrl}
              onChange={(e) => setSourceUrl(e.target.value)}
              placeholder="https://github.com/..."
              className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-1.5 text-xs"
            />
            {detail.candidate_urls.length > 0 && (
              <div className="mt-2 space-y-1 rounded-lg border border-amber-200 bg-amber-50 p-2">
                <div className="text-[11px] font-semibold text-amber-800">
                  Candidate URLs (click to select):
                </div>
                {detail.candidate_urls.map((c) => (
                  <button
                    key={c.url}
                    type="button"
                    onClick={() => setSourceUrl(c.url)}
                    className="block w-full truncate rounded px-2 py-1 text-left text-xs text-sky-800 hover:bg-amber-100"
                  >
                    {c.url} — {c.reason || c.title}
                  </button>
                ))}
              </div>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-xs font-medium text-slate-500">Sub-tags (comma separated)</label>
              <input
                value={tagsText}
                onChange={(e) => setTagsText(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
              />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-500">General Themes</label>
              <input
                value={themesText}
                onChange={(e) => setThemesText(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
              />
            </div>
          </div>

          <div>
            <label className="text-xs font-medium text-slate-500">Personal Notes</label>
            <textarea
              rows={2}
              value={userNotes}
              onChange={(e) => setUserNotes(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-200 px-3 py-1.5 text-xs"
            />
          </div>

          <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 text-xs space-y-1">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-slate-700">Original Source ({detail.platform})</span>
              {isHttpUrl(deepPostUrl) ? (
                <a
                  href={deepPostUrl}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-sky-700 hover:underline"
                >
                  Open <ExternalLink className="h-3 w-3" />
                </a>
              ) : (
                detail.author_handle && (
                  <span className="truncate text-slate-500">from {detail.author_handle}</span>
                )
              )}
            </div>
            {!isHttpUrl(deepPostUrl) && detail.source_title && (
              <p className="font-medium text-slate-800">{detail.source_title}</p>
            )}
            {detail.provenance_quote && (
              <p className="italic text-slate-600">&ldquo;{detail.provenance_quote}&rdquo;</p>
            )}
            {detail.details_markdown && !detail.recipe && (
              <pre className="mt-2 whitespace-pre-wrap font-sans text-slate-700">
                {detail.details_markdown}
              </pre>
            )}
            {!isHttpUrl(deepPostUrl) && detail.source_caption && (
              <details className="pt-1">
                <summary className="cursor-pointer font-medium text-slate-600 hover:text-slate-900">
                  View submitted content
                </summary>
                <pre className="mt-1.5 max-h-48 overflow-y-auto whitespace-pre-wrap rounded border border-slate-200 bg-white p-2 font-sans text-[11px] text-slate-700">
                  {detail.source_caption}
                </pre>
              </details>
            )}
            <div className="flex flex-wrap items-center gap-2 border-t border-slate-200 pt-2">
              <span className="text-[11px] text-slate-500">
                Extracted with:{" "}
                <span className="font-mono text-slate-700">
                  {detail.extractor_model || "unknown"}
                </span>
              </span>
              <input
                type="text"
                aria-label="Re-extract model override"
                list="lifeorg-item-model-presets"
                value={reExtractModel}
                onChange={(e) => setReExtractModel(e.target.value)}
                placeholder="Re-extract model override (optional)"
                className="ml-auto w-56 rounded border border-slate-200 bg-white px-2 py-0.5 font-mono text-[11px] text-slate-700"
              />
              <datalist id="lifeorg-item-model-presets">
                {REEXTRACT_MODEL_PRESETS.map((model) => (
                  <option key={model} value={model} />
                ))}
              </datalist>
            </div>
          </div>

          {evaluations.length > 0 && (
            <div className="space-y-2 rounded-lg border border-indigo-200 bg-indigo-50/40 p-3 text-xs">
              <div className="flex items-center justify-between">
                <span className="inline-flex items-center gap-1.5 font-semibold text-indigo-900">
                  <Microscope className="h-3.5 w-3.5" /> Evaluator Diagnosis
                </span>
                {evaluations[0].status === "running" ? (
                  <span className="inline-flex items-center gap-1 text-[11px] text-indigo-700">
                    <Loader2 className="h-3 w-3 animate-spin" /> Analyzing miss…
                  </span>
                ) : evaluations[0].root_cause_category ? (
                  <span className="rounded-full bg-indigo-100 px-2 py-0.5 font-mono text-[10px] font-medium text-indigo-800">
                    {evaluations[0].root_cause_category}
                  </span>
                ) : null}
              </div>
              {evaluations[0].error_message && (
                <p className="text-rose-700">{evaluations[0].error_message}</p>
              )}
              {evaluations[0].summary && (
                <p className="font-medium text-slate-800">{evaluations[0].summary}</p>
              )}
              {evaluations[0].diagnosis_markdown && (
                <pre className="whitespace-pre-wrap rounded bg-white/80 p-2 font-sans text-[11px] text-slate-700">
                  {evaluations[0].diagnosis_markdown}
                </pre>
              )}
              {evaluations[0].suggested_prompt_fix && (
                <div className="rounded border border-sky-200 bg-sky-50 p-2 text-[11px] text-sky-950">
                  <strong className="block text-sky-900">Prompt / Instructions Fix:</strong>
                  {evaluations[0].suggested_prompt_fix}
                </div>
              )}
              {evaluations[0].suggested_tool_fix && (
                <div className="rounded border border-amber-200 bg-amber-50 p-2 text-[11px] text-amber-950">
                  <strong className="block text-amber-900">Tool / Config Fix:</strong>
                  {evaluations[0].suggested_tool_fix}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 px-5 py-3">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleDelete}
              className="inline-flex items-center gap-1 rounded-lg border border-rose-200 px-2.5 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-50"
            >
              <Trash2 className="h-3.5 w-3.5" /> Delete
            </button>
            <button
              type="button"
              onClick={handleReExtract}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Re-extract
            </button>
            <button
              type="button"
              onClick={handleRunEvaluator}
              title="Run evaluator agent to diagnose why initial extraction missed or misclassified this item"
              className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 px-2.5 py-1.5 text-xs font-medium text-indigo-700 hover:bg-indigo-50"
            >
              <Microscope className="h-3.5 w-3.5" /> Diagnose
            </button>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={saving}
              onClick={() => savePatch()}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-800 hover:bg-slate-50"
            >
              Save
            </button>
            <button
              type="button"
              disabled={saving}
              onClick={() =>
                savePatch({ review_status: "approved", source_url_confidence: sourceUrl ? "verified" : detail.source_url_confidence })
              }
              className="inline-flex items-center gap-1 rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700"
            >
              <Check className="h-3.5 w-3.5" /> Save & Approve
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
