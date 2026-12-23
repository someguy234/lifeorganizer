import {
  Activity,
  AlertCircle,
  BookOpen,
  Layers,
  Link2,
  LogOut,
  Microscope,
  PanelLeftClose,
  PanelLeftOpen,
  Rss,
  Settings,
  Share2,
  Library,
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
  | { kind: "vaults" }
  | { kind: "feeds" };

interface Props {
  collections: Collection[];
  queuedCount: number;
  active: NavSection;
  onSelect: (nav: NavSection) => void;
  authRequired?: boolean;
  onLogout?: () => void;
  collapsed?: boolean;
  overlay?: boolean;
  onToggleCollapsed?: () => void;
}

export function CollectionSidebar({
  collections,
  queuedCount,
  active,
  onSelect,
  authRequired = false,
  onLogout,
  collapsed = false,
  overlay = false,
  onToggleCollapsed,
}: Props) {
  const isSelected = (kind: NavSection["kind"], slug?: string) => {
    if (active.kind !== kind) return false;
    if (kind === "collection" && active.kind === "collection") {
      return active.slug === slug;
    }
    return true;
  };

  const navBtn = (selected: boolean) =>
    `flex w-full items-center rounded-lg py-1.5 text-left text-sm transition ${
      collapsed ? "justify-center px-0" : "justify-between px-2.5"
    } ${
      selected
        ? "bg-slate-200/80 font-medium text-slate-900"
        : "text-slate-600 hover:bg-slate-100 hover:text-slate-900"
    }`;

  const labelClass = collapsed ? "sr-only" : "min-w-0 truncate opacity-100";

  const overlayExpanded = overlay && !collapsed;

  return (
    <aside
      data-collapsed={collapsed ? "true" : "false"}
      className={`flex h-full shrink-0 flex-col overflow-hidden border-r border-slate-200 bg-slate-50/70 transition-[width,padding,transform] duration-200 ease-out motion-reduce:transition-none ${
        overlayExpanded
          ? "fixed inset-y-0 left-0 z-40 w-64 p-3 shadow-xl"
          : collapsed
            ? "w-14 p-2"
            : "w-64 p-3"
      }`}
    >
      <div
        className={`mb-4 flex shrink-0 items-center ${
          collapsed ? "flex-col gap-2 px-0" : "gap-2 px-2"
        }`}
      >
        {onToggleCollapsed && collapsed && (
          <button
            type="button"
            onClick={onToggleCollapsed}
            aria-expanded={false}
            aria-label="Expand sidebar"
            className="rounded-lg p-1 text-slate-500 hover:bg-slate-200/80 hover:text-slate-900"
          >
            <PanelLeftOpen className="h-4 w-4" />
          </button>
        )}
        <BookOpen className="h-5 w-5 shrink-0 text-slate-900" />
        <span className={`text-base font-semibold tracking-tight text-slate-900 ${labelClass}`}>
          LifeOrganizer
        </span>
        {onToggleCollapsed && !collapsed && (
          <button
            type="button"
            onClick={onToggleCollapsed}
            aria-expanded={true}
            aria-label="Collapse sidebar"
            className="ml-auto rounded-lg p-1 text-slate-500 hover:bg-slate-200/80 hover:text-slate-900"
          >
            <PanelLeftClose className="h-4 w-4" />
          </button>
        )}
      </div>

      <div className="shrink-0 space-y-0.5">
        <button
          type="button"
          className={navBtn(isSelected("all"))}
          onClick={() => onSelect({ kind: "all" })}
          aria-label="All Knowledge"
          title={collapsed ? "All Knowledge" : undefined}
        >
          <span className={`flex items-center ${collapsed ? "" : "gap-2"}`}>
            <Layers className="h-4 w-4 shrink-0" />
            <span className={labelClass}>All Knowledge</span>
          </span>
        </button>
        <button
          type="button"
          className={navBtn(isSelected("review"))}
          onClick={() => onSelect({ kind: "review" })}
          aria-label="Needs Review"
          title={collapsed ? "Needs Review" : undefined}
        >
          <span className={`flex items-center ${collapsed ? "" : "gap-2"}`}>
            <AlertCircle className="h-4 w-4 shrink-0 text-amber-600" />
            <span className={labelClass}>Needs Review</span>
          </span>
        </button>
        <button
          type="button"
          className={navBtn(isSelected("sources"))}
          onClick={() => onSelect({ kind: "sources" })}
          aria-label="By Source URL"
          title={collapsed ? "By Source URL" : undefined}
        >
          <span className={`flex items-center ${collapsed ? "" : "gap-2"}`}>
            <Link2 className="h-4 w-4 shrink-0" />
            <span className={labelClass}>By Source URL</span>
          </span>
        </button>
      </div>

      <div className="mt-5 flex min-h-0 flex-1 flex-col">
        {!collapsed && (
          <div className="mb-1.5 shrink-0 px-2 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
            Collections
          </div>
        )}
        <div className={`flex-1 space-y-0.5 overflow-y-auto ${collapsed ? "" : "pr-1"}`}>
          {collections.map((col) => (
            <button
              key={col.id}
              type="button"
              className={navBtn(isSelected("collection", col.slug))}
              onClick={() => onSelect({ kind: "collection", slug: col.slug })}
              aria-label={col.name}
              title={collapsed ? col.name : undefined}
            >
              <span className={`flex items-center truncate ${collapsed ? "" : "gap-2"}`}>
                <span className="shrink-0">{col.icon || "📁"}</span>
                <span className={labelClass}>{col.name}</span>
                {col.auto_created && !collapsed && (
                  <span className="rounded bg-amber-100 px-1 py-0.5 text-[10px] font-medium text-amber-800">
                    auto
                  </span>
                )}
              </span>
              {!collapsed && <span className="text-xs text-slate-400">{col.item_count}</span>}
            </button>
          ))}
        </div>
      </div>

      <div className="mt-3 shrink-0 space-y-0.5 border-t border-slate-200 pt-3">
        <button
          type="button"
          className={`${navBtn(isSelected("jobs"))} relative`}
          onClick={() => onSelect({ kind: "jobs" })}
          aria-label="Ingestion Queue"
          title={collapsed ? "Ingestion Queue" : undefined}
        >
          <span className={`flex items-center ${collapsed ? "" : "gap-2"}`}>
            <Activity className="h-4 w-4 shrink-0" />
            <span className={labelClass}>Ingestion Queue</span>
          </span>
          <span
            aria-label="Queued jobs count"
            className={`text-xs ${
              collapsed
                ? queuedCount > 0
                  ? "absolute right-0.5 top-0.5 rounded-full bg-sky-100 px-1 text-[10px] font-semibold text-sky-800"
                  : "sr-only"
                : queuedCount > 0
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
          aria-label="Evaluator Insights"
          title={collapsed ? "Evaluator Insights" : undefined}
        >
          <span className={`flex items-center ${collapsed ? "" : "gap-2"}`}>
            <Microscope className="h-4 w-4 shrink-0 text-indigo-600" />
            <span className={labelClass}>Evaluator Insights</span>
          </span>
        </button>
        <button
          type="button"
          className={navBtn(isSelected("workflows"))}
          onClick={() => onSelect({ kind: "workflows" })}
          aria-label="Workflows & Categories"
          title={collapsed ? "Workflows & Categories" : undefined}
        >
          <span className={`flex items-center ${collapsed ? "" : "gap-2"}`}>
            <Settings className="h-4 w-4 shrink-0" />
            <span className={labelClass}>Workflows & Categories</span>
          </span>
        </button>
        <button
          type="button"
          className={navBtn(isSelected("notion"))}
          onClick={() => onSelect({ kind: "notion" })}
          aria-label="Notion Sync"
          title={collapsed ? "Notion Sync" : undefined}
        >
          <span className={`flex items-center ${collapsed ? "" : "gap-2"}`}>
            <Share2 className="h-4 w-4 shrink-0" />
            <span className={labelClass}>Notion Sync</span>
          </span>
        </button>
        <button
          type="button"
          className={navBtn(isSelected("vaults"))}
          onClick={() => onSelect({ kind: "vaults" })}
          aria-label="Obsidian Vaults"
          title={collapsed ? "Obsidian Vaults" : undefined}
        >
          <span className={`flex items-center ${collapsed ? "" : "gap-2"}`}>
            <Library className="h-4 w-4 shrink-0" />
            <span className={labelClass}>Obsidian Vaults</span>
          </span>
        </button>
        <button
          type="button"
          className={navBtn(isSelected("feeds"))}
          onClick={() => onSelect({ kind: "feeds" })}
          aria-label="Feed Sync & Import"
          title={collapsed ? "Feed Sync & Import" : undefined}
        >
          <span className={`flex items-center ${collapsed ? "" : "gap-2"}`}>
            <Rss className="h-4 w-4 shrink-0" />
            <span className={labelClass}>Feed Sync & Import</span>
          </span>
        </button>
        {authRequired && onLogout && (
          <button
            type="button"
            className={navBtn(false)}
            onClick={onLogout}
            aria-label="Sign out"
            title={collapsed ? "Sign out" : undefined}
          >
            <span className={`flex items-center ${collapsed ? "" : "gap-2"}`}>
              <LogOut className="h-4 w-4 shrink-0" />
              <span className={labelClass}>Sign out</span>
            </span>
          </button>
        )}
      </div>
    </aside>
  );
}
