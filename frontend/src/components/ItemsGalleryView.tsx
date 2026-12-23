import { ExternalLink, GitBranch } from "lucide-react";
import { isHttpUrl, KnowledgeItem, TAG_COLOR_CLASSES } from "../api/client";

interface Props {
  items: KnowledgeItem[];
  onSelect: (item: KnowledgeItem) => void;
}

export function ItemsGalleryView({ items, onSelect }: Props) {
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
          className="flex cursor-pointer flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-sm transition hover:border-slate-300 hover:shadow"
        >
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
                <span className="shrink-0 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                  Review
                </span>
              )}
            </div>
            {item.topic && (
              <p className="mt-0.5 text-xs font-medium text-indigo-700">{item.topic}</p>
            )}
            <p className="mt-1.5 line-clamp-3 text-xs text-slate-600">{item.summary_what}</p>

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
