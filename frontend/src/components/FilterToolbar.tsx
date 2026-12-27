import {
  CalendarArrowDown,
  CalendarArrowUp,
  LayoutGrid,
  Search,
  Sparkles,
  Star,
  Table2,
} from "lucide-react";
import { Tag, TAG_COLOR_CLASSES } from "../api/client";

interface Props {
  searchQuery: string;
  onSearchChange: (q: string) => void;
  searchMode: "keyword" | "ask";
  onSearchModeChange: (mode: "keyword" | "ask") => void;
  tags: Tag[];
  selectedTags: string[];
  onToggleTag: (slug: string) => void;
  platform: string;
  onPlatformChange: (p: string) => void;
  sortOrder?: "date_desc" | "date_asc";
  onToggleSortOrder?: () => void;
  favoritesOnly?: boolean;
  onToggleFavoritesOnly?: () => void;
  viewMode: "table" | "gallery";
  onViewModeChange: (v: "table" | "gallery") => void;
  total: number;
}

export function FilterToolbar({
  searchQuery,
  onSearchChange,
  searchMode,
  onSearchModeChange,
  tags,
  selectedTags,
  onToggleTag,
  platform,
  onPlatformChange,
  sortOrder = "date_desc",
  onToggleSortOrder,
  favoritesOnly = false,
  onToggleFavoritesOnly,
  viewMode,
  onViewModeChange,
  total,
}: Props) {
  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1 rounded-lg border border-slate-200 bg-white p-0.5">
          <button
            type="button"
            onClick={() => onViewModeChange("table")}
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ${
              viewMode === "table" ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <Table2 className="h-3.5 w-3.5" /> Table
          </button>
          <button
            type="button"
            onClick={() => onViewModeChange("gallery")}
            className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ${
              viewMode === "gallery"
                ? "bg-slate-900 text-white"
                : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            <LayoutGrid className="h-3.5 w-3.5" /> Gallery
          </button>
        </div>

        <div className="flex flex-1 flex-wrap items-center justify-end gap-2">
          <div className="flex items-center gap-1 rounded-lg border border-slate-200 bg-white p-0.5">
            <button
              type="button"
              onClick={() => onSearchModeChange("keyword")}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ${
                searchMode === "keyword" ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              <Search className="h-3.5 w-3.5" /> Keyword
            </button>
            <button
              type="button"
              onClick={() => onSearchModeChange("ask")}
              className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs font-medium ${
                searchMode === "ask" ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              <Sparkles className="h-3.5 w-3.5" /> Ask
            </button>
          </div>
          {searchMode === "keyword" && (
          <div className="relative min-w-[200px] max-w-xs flex-1">
            <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              placeholder="Search titles, topics, themes, transcripts..."
              value={searchQuery}
              onChange={(e) => onSearchChange(e.target.value)}
              className="w-full rounded-lg border border-slate-200 bg-white py-1.5 pl-8 pr-3 text-xs focus:border-slate-400 focus:outline-none"
            />
          </div>
          )}

          {onToggleFavoritesOnly && (
            <button
              type="button"
              onClick={onToggleFavoritesOnly}
              aria-pressed={favoritesOnly}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-medium transition ${
                favoritesOnly
                  ? "border-amber-300 bg-amber-50 text-amber-800"
                  : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
              }`}
            >
              <Star
                className={`h-3.5 w-3.5 ${
                  favoritesOnly ? "fill-amber-400 text-amber-500" : "text-slate-400"
                }`}
              />
              Favorites
            </button>
          )}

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

          {onToggleSortOrder && (
            <button
              type="button"
              onClick={onToggleSortOrder}
              aria-label={
                sortOrder === "date_asc"
                  ? "Sort by date: oldest first"
                  : "Sort by date: newest first"
              }
              title={
                sortOrder === "date_asc"
                  ? "Date: oldest first (click to sort newest first)"
                  : "Date: newest first (click to sort oldest first)"
              }
              className={`inline-flex items-center justify-center rounded-lg border p-1.5 text-xs transition ${
                sortOrder === "date_asc"
                  ? "border-slate-400 bg-slate-100 text-slate-900"
                  : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
              }`}
            >
              {sortOrder === "date_asc" ? (
                <CalendarArrowUp className="h-4 w-4" />
              ) : (
                <CalendarArrowDown className="h-4 w-4" />
              )}
            </button>
          )}

          <span className="text-xs text-slate-500">{total} items</span>
        </div>
      </div>

      {tags.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5">
          {tags.slice(0, 24).map((t) => {
            const active = selectedTags.includes(t.slug);
            const palette = TAG_COLOR_CLASSES[t.color] || TAG_COLOR_CLASSES.gray;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => onToggleTag(t.slug)}
                className={`rounded-md border px-2 py-0.5 text-xs transition ${
                  active ? "ring-2 ring-slate-900 font-semibold " + palette : palette + " opacity-85 hover:opacity-100"
                }`}
              >
                {t.name}
                {typeof t.item_count === "number" ? ` (${t.item_count})` : ""}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
