import {
  Activity,
  AlertCircle,
  BookOpen,
  Layers,
  Link2,
  LogOut,
  Microscope,
  Rss,
  Settings,
  Share2,
} from "lucide-react";
import { Collection } from "../api/client";

export type NavSection =
  | { kind: "all" }
  | { kind: "review" }
  | { kind: "sources" }
  | { kind: "collection"; slug: string }
  | { kind: "jobs" }
  | { kind: "evaluations" }
  | { kind: "workflows" }
  | { kind: "notion" }
  | { kind: "feeds" };

interface Props {
  collections: Collection[];
  queuedCount: number;
  active: NavSection;
  onSelect: (nav: NavSection) => void;
  authRequired?: boolean;
  onLogout?: () => void;
}

export function CollectionSidebar({
  collections,
  queuedCount,
  active,
  onSelect,
  authRequired = false,
  onLogout,
}: Props) {
  const isSelected = (kind: NavSection["kind"], slug?: string) => {
    if (active.kind !== kind) return false;
    if (kind === "collection" && active.kind === "collection") {
      return active.slug === slug;
    }
    return true;
  };

  const navBtn = (selected: boolean) =>
    `flex w-full items-center justify-between rounded-lg px-2.5 py-1.5 text-left text-sm transition ${
      selected
        ? "bg-slate-200/80 font-medium text-slate-900"
        : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
    }`;

  return (
    <aside className="flex h-full w-64 shrink-0 flex-col overflow-hidden border-r border-slate-200 bg-slate-50/70 p-3">
      <div className="mb-4 flex shrink-0 items-center gap-2 px-2">
        <BookOpen className="h-5 w-5 text-slate-900" />
        <span className="text-base font-semibold tracking-tight text-slate-900">
          LifeOrganizer
        </span>
      </div>

      <div className="shrink-0 space-y-0.5">
        <button
          type="button"
          className={navBtn(isSelected("all"))}
          onClick={() => onSelect({ kind: "all" })}
        >
          <span className="flex items-center gap-2">
            <Layers className="h-4 w-4" /> All Knowledge
          </span>
        </button>
        <button
          type="button"
          className={navBtn(isSelected("review"))}
          onClick={() => onSelect({ kind: "review" })}
        >
          <span className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 text-amber-600" /> Needs Review
          </span>
        </button>
        <button
          type="button"
          className={navBtn(isSelected("sources"))}
          onClick={() => onSelect({ kind: "sources" })}
        >
          <span className="flex items-center gap-2">
            <Link2 className="h-4 w-4" /> By Source URL
          </span>
        </button>
      </div>

      <div className="mt-5 flex min-h-0 flex-1 flex-col">
        <div className="mb-1.5 shrink-0 px-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Collections
        </div>
        <div className="flex-1 space-y-0.5 overflow-y-auto pr-1">
          {collections.map((col) => (
            <button
              key={col.id}
              type="button"
              className={navBtn(isSelected("collection", col.slug))}
              onClick={() => onSelect({ kind: "collection", slug: col.slug })}
            >
              <span className="flex items-center gap-2 truncate">
                <span>{col.icon || "📁"}</span>
                <span className="truncate">{col.name}</span>
                {col.auto_created && (
                  <span className="rounded bg-amber-100 px-1 py-0.5 text-[10px] font-medium text-amber-800">
                    auto
                  </span>
                )}
              </span>
              <span className="text-xs text-slate-400">{col.item_count}</span>
            </button>
          ))}
        </div>
      </div>

      <div className="mt-3 shrink-0 space-y-0.5 border-t border-slate-200 pt-3">
        <button
          type="button"
          className={navBtn(isSelected("jobs"))}
          onClick={() => onSelect({ kind: "jobs" })}
        >
          <span className="flex items-center gap-2">
            <Activity className="h-4 w-4" /> Ingestion Queue
          </span>
          <span
            aria-label="Queued jobs count"
            className={`text-xs ${
              queuedCount > 0
                ? "rounded-full bg-sky-100 px-1.5 py-0.5 font-semibold text-sky-800"
                : "text-slate-400"
            }`}
          >
            {queuedCount}
          </span>
        </button>
        <button
          type="button"
          className={navBtn(isSelected("evaluations"))}
          onClick={() => onSelect({ kind: "evaluations" })}
        >
          <span className="flex items-center gap-2">
            <Microscope className="h-4 w-4 text-indigo-600" /> Evaluator Insights
          </span>
        </button>
        <button
          type="button"
          className={navBtn(isSelected("workflows"))}
          onClick={() => onSelect({ kind: "workflows" })}
        >
          <span className="flex items-center gap-2">
            <Settings className="h-4 w-4" /> Workflows & Categories
          </span>
        </button>
        <button
          type="button"
          className={navBtn(isSelected("notion"))}
          onClick={() => onSelect({ kind: "notion" })}
        >
          <span className="flex items-center gap-2">
            <Share2 className="h-4 w-4" /> Notion Sync
          </span>
        </button>
        <button
          type="button"
          className={navBtn(isSelected("feeds"))}
          onClick={() => onSelect({ kind: "feeds" })}
        >
          <span className="flex items-center gap-2">
            <Rss className="h-4 w-4" /> Feed Sync & Import
          </span>
        </button>
        {authRequired && onLogout && (
          <button type="button" className={navBtn(false)} onClick={onLogout}>
            <span className="flex items-center gap-2">
              <LogOut className="h-4 w-4" /> Sign out
            </span>
          </button>
        )}
      </div>
    </aside>
  );
}
