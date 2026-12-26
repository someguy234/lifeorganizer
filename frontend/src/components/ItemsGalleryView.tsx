import { Clock, ExternalLink, Flame, GitBranch, Star, Utensils, Wine } from "lucide-react";
import { isHttpUrl, KnowledgeItem, TAG_COLOR_CLASSES } from "../api/client";
import { formatMinutes } from "../utils/recipeUnits";

interface Props {
  items: KnowledgeItem[];
  onSelect: (item: KnowledgeItem) => void;
  onToggleFavorite?: (item: KnowledgeItem) => void;
}

export function ItemsGalleryView({ items, onSelect, onToggleFavorite }: Props) {
  if (items.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
        No extracted items match the current filters.
      </div>
    );
  }

  return (
    <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => (
        <div
          key={item.id}
          onClick={() => onSelect(item)}
          className="relative flex cursor-pointer flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm transition hover:border-slate-300 hover:shadow"
        >
          {onToggleFavorite && (
            <button
              type="button"
              aria-label={item.is_favorite ? "Remove from favorites" : "Add to favorites"}
              aria-pressed={Boolean(item.is_favorite)}
              title={item.is_favorite ? "Remove from favorites" : "Add to favorites"}
              onClick={(e) => {
                e.stopPropagation();
                onToggleFavorite(item);
              }}
              className="absolute right-2 top-2 z-10 rounded-full bg-white/90 p-1.5 shadow-sm backdrop-blur-sm transition hover:bg-white"
            >
              <Star
                className={`h-4 w-4 ${
                  item.is_favorite
                    ? "fill-amber-400 text-amber-500"
                    : "text-slate-400 hover:text-amber-500"
                }`}
              />
            </button>
          )}
          {item.thumbnail_url ? (
            <img
              src={item.thumbnail_url}
              alt={item.title}
              className="h-36 w-full object-cover"
            />
          ) : (
            <div className="flex h-20 items-center justify-between bg-gradient-to-br from-slate-100 to-slate-200/70 px-4">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                {item.platform}
              </span>
              <span className="rounded bg-white/80 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                {item.item_type}
              </span>
            </div>
          )}

          <div className="flex flex-1 flex-col p-3.5">
            <div className="flex items-start justify-between gap-2">
              <h3 className="text-sm font-semibold text-slate-900 line-clamp-2">{item.title}</h3>
              {item.review_status === "needs_review" && (
                <span
                  title={item.review_reason || "Needs review"}
                  className="shrink-0 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800"
                >
                  Review
                </span>
              )}
            </div>
            {item.review_status === "needs_review" && item.review_reason && (
              <p className="mt-1 rounded-md border border-amber-200 bg-amber-50 px-2 py-1 text-[11px] leading-snug text-amber-800">
                {item.review_reason}
              </p>
            )}
            {item.topic && (
              <p className="mt-0.5 text-xs font-medium text-indigo-700">{item.topic}</p>
            )}
            <p className="mt-1.5 line-clamp-3 text-xs text-slate-600">{item.summary_what}</p>

            {item.recipe && (
              <div className="mt-2.5 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-600">
                {item.recipe.base_spirit && (
                  <span className="inline-flex items-center gap-1 rounded bg-purple-50 px-1.5 py-0.5 font-medium text-purple-800">
                    <Wine className="h-3 w-3" />
                    {item.recipe.base_spirit}
                  </span>
                )}
                {item.recipe.method && (
                  <span className="rounded bg-indigo-50 px-1.5 py-0.5 font-medium text-indigo-800">
                    {item.recipe.method}
                  </span>
                )}
                {item.recipe.glassware && (
                  <span className="rounded bg-teal-50 px-1.5 py-0.5 font-medium text-teal-800">
                    {item.recipe.glassware}
                  </span>
                )}
                {(item.recipe.total_time_minutes ||
                  item.recipe.prep_time_minutes ||
                  item.recipe.cook_time_minutes) && (
                  <span className="inline-flex items-center gap-1 rounded bg-slate-100 px-1.5 py-0.5 font-medium">
                    <Clock className="h-3 w-3 text-slate-400" />
                    {formatMinutes(
                      item.recipe.total_time_minutes ||
                        (item.recipe.prep_time_minutes || 0) + (item.recipe.cook_time_minutes || 0)
                    )}
                  </span>
                )}
                {item.recipe.ingredients.length > 0 && (
                  <span className="inline-flex items-center gap-1 rounded bg-emerald-50 px-1.5 py-0.5 font-medium text-emerald-800">
                    <Utensils className="h-3 w-3" />
                    {item.recipe.ingredients.length} ingredients
                  </span>
                )}
                {item.recipe.nutrition?.calories != null && (
                  <span className="inline-flex items-center gap-0.5 rounded bg-orange-50 px-1.5 py-0.5 font-medium text-orange-800">
                    <Flame className="h-3 w-3" />
                    {item.recipe.nutrition.calories} kcal
                    {item.recipe.nutrition.estimated !== false ? " est." : ""}
                  </span>
                )}
              </div>
            )}

            <div className="mt-3 flex flex-wrap gap-1">
              {item.tags.slice(0, 5).map((t) => (
                <span
                  key={t.id}
                  className={`rounded border px-1.5 py-0.5 text-[10px] ${
                    TAG_COLOR_CLASSES[t.color] || TAG_COLOR_CLASSES.gray
                  }`}
                >
                  {t.name}
                </span>
              ))}
            </div>

            <div className="mt-auto flex items-center justify-between gap-2 border-t border-slate-100 pt-2.5 text-xs">
              {item.source_url ? (
                <a
                  href={item.source_url}
                  target="_blank"
                  rel="noreferrer"
                  onClick={(e) => e.stopPropagation()}
                  className="inline-flex items-center gap-1 font-medium text-sky-700 hover:underline truncate"
                >
                  <GitBranch className="h-3.5 w-3.5 shrink-0" /> Source
                </a>
              ) : (
                <span className="text-slate-400">{item.collection_slug}</span>
              )}
              {isHttpUrl(item.original_post_url) ? (
                <a
                  href={item.original_post_url}
                  target="_blank"
                  rel="noreferrer"
                  onClick={(e) => e.stopPropagation()}
                  className="inline-flex items-center gap-1 text-slate-500 hover:text-slate-800"
                >
                  <ExternalLink className="h-3 w-3" /> Post
                </a>
              ) : (
                <span className="truncate text-slate-500">{item.source_title || item.platform}</span>
              )}
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}
