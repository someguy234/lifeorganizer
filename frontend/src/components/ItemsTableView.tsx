import { ExternalLink, FileText, GitBranch, Star } from "lucide-react";
import { isHttpUrl, KnowledgeItem, TAG_COLOR_CLASSES } from "../api/client";

interface Props {
  items: KnowledgeItem[];
  onSelect: (item: KnowledgeItem) => void;
  onToggleFavorite?: (item: KnowledgeItem) => void;
}

function formatDate(iso: string) {
  try {
    return new Date(iso).toLocaleDateString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
    });
  } catch {
    return iso;
  }
}

function shortUrl(url: string) {
  return url.replace(/^https?:\/\/(www\.)?/, "").slice(0, 38);
}

export function ItemsTableView({ items, onSelect, onToggleFavorite }: Props) {
  if (items.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center text-sm text-slate-500">
        No extracted items match the current filters yet. Paste a link above to capture something!
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-sm">
      <table className="w-full border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50/70 text-xs font-medium text-slate-500">
            <th className="px-3 py-2.5">Name & Summary</th>
            <th className="px-3 py-2.5">Sub-tags & Themes</th>
            <th className="px-3 py-2.5 whitespace-nowrap">Date</th>
            <th className="px-3 py-2.5">Source / Post URL</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {items.map((item) => (
            <tr
              key={item.id}
              onClick={() => onSelect(item)}
              className="cursor-pointer transition hover:bg-slate-50/80"
            >
              <td className="max-w-md px-3 py-3 align-top">
                <div className="flex items-start gap-2">
                  {onToggleFavorite ? (
                    <button
                      type="button"
                      aria-label={item.is_favorite ? "Remove from favorites" : "Add to favorites"}
                      aria-pressed={Boolean(item.is_favorite)}
                      title={item.is_favorite ? "Remove from favorites" : "Add to favorites"}
                      onClick={(e) => {
                        e.stopPropagation();
                        onToggleFavorite(item);
                      }}
                      className="mt-0.5 shrink-0 rounded p-0.5 text-slate-400 transition hover:bg-amber-50 hover:text-amber-500"
                    >
                      <Star
                        className={`h-4 w-4 ${
                          item.is_favorite
                            ? "fill-amber-400 text-amber-500"
                            : "text-slate-300 hover:text-amber-500"
                        }`}
                      />
                    </button>
                  ) : (
                    <FileText className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                  )}
                  <div>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-medium text-slate-900">{item.title}</span>
                      {item.review_status === "needs_review" && (
                        <span
                          title={item.review_reason || "Needs review"}
                          className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800"
                        >
                          Review
                        </span>
                      )}
                    </div>
                    {item.review_status === "needs_review" && item.review_reason && (
                      <div className="mt-0.5 text-[11px] font-medium text-amber-700">
                        Needs review: {item.review_reason}
                      </div>
                    )}
                    {item.topic && (
                      <div className="mt-0.5 text-xs font-medium text-indigo-700">
                        Topic: {item.topic}
                      </div>
                    )}
                    <p className="mt-1 line-clamp-2 text-xs text-slate-600">{item.summary_what}</p>
                  </div>
                </div>
              </td>
              <td className="max-w-xs px-3 py-3 align-top">
                <div className="flex flex-wrap gap-1">
                  {item.tags.map((t) => (
                    <span
                      key={t.id}
                      className={`rounded border px-1.5 py-0.5 text-[11px] ${
                        TAG_COLOR_CLASSES[t.color] || TAG_COLOR_CLASSES.gray
                      }`}
                    >
                      {t.name}
                    </span>
                  ))}
                  {item.themes.map((th) => (
                    <span
                      key={th}
                      className="rounded border border-indigo-200 bg-indigo-50 px-1.5 py-0.5 text-[11px] text-indigo-700"
                    >
                      #{th}
                    </span>
                  ))}
                </div>
              </td>
              <td className="whitespace-nowrap px-3 py-3 align-top text-xs text-slate-500">
                {formatDate(item.item_date)}
              </td>
              <td className="px-3 py-3 align-top text-xs">
                <div className="space-y-1">
                  {item.source_url && (
                    <a
                      href={item.source_url}
                      target="_blank"
                      rel="noreferrer"
                      onClick={(e) => e.stopPropagation()}
                      className="flex items-center gap-1 font-medium text-sky-700 hover:underline"
                    >
                      <GitBranch className="h-3.5 w-3.5 shrink-0" />
                      <span className="truncate">{shortUrl(item.source_url)}</span>
                    </a>
                  )}
                  {isHttpUrl(item.original_post_url) ? (
                    <a
                      href={item.original_post_url}
                      target="_blank"
                      rel="noreferrer"
                      onClick={(e) => e.stopPropagation()}
                      className="flex items-center gap-1 text-slate-500 hover:text-slate-800 hover:underline"
                    >
                      <ExternalLink className="h-3 w-3 shrink-0" />
                      <span className="truncate">{shortUrl(item.original_post_url)}</span>
                    </a>
                  ) : (
                    <span className="flex items-center gap-1 text-slate-500">
                      <FileText className="h-3 w-3 shrink-0" />
                      <span className="truncate">
                        {item.source_title || item.platform}
                      </span>
                    </span>
                  )}
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
