import { DragEvent, useMemo, useState } from "react";
import {
  Activity,
  AlertCircle,
  BookOpen,
  ChevronDown,
  ChevronRight,
  FolderPlus,
  Layers,
  Link2,
  LogOut,
  Microscope,
  PanelLeftClose,
  PanelLeftOpen,
  Rss,
  Settings,
  Share2,
  Star,
  Library,
} from "lucide-react";
import { Collection, CollectionFolder } from "../api/client";
import { groupCollectionsByFolder } from "../utils/collectionGrouping";

const EXPANDED_FOLDERS_KEY = "lifeorg.expandedFolders";

function readExpandedFolders(): Record<string, boolean> {
  try {
    const raw = localStorage.getItem(EXPANDED_FOLDERS_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object" ? parsed : {};
  } catch {
    return {};
  }
}

function writeExpandedFolders(next: Record<string, boolean>) {
  try {
    localStorage.setItem(EXPANDED_FOLDERS_KEY, JSON.stringify(next));
  } catch {
    // ignore quota / private mode
  }
}

export type NavSection =
  | { kind: "all" }
  | { kind: "favorites" }
  | { kind: "review" }
  | { kind: "sources" }
  | { kind: "folder"; slug: string }
  | { kind: "collection"; slug: string }
  | { kind: "jobs" }
  | { kind: "evaluations" }
  | { kind: "workflows" }
  | { kind: "notion" }
  | { kind: "vaults" }
  | { kind: "feeds" };

interface Props {
  collections: Collection[];
  folders?: CollectionFolder[];
  queuedCount: number;
  active: NavSection;
  onSelect: (nav: NavSection) => void;
  onMoveCollectionToFolder?: (collectionId: string, folderId: string | null) => void;
  onManageFolders?: () => void;
  authRequired?: boolean;
  onLogout?: () => void;
  collapsed?: boolean;
  overlay?: boolean;
  onToggleCollapsed?: () => void;
}

export function CollectionSidebar({
  collections,
  folders = [],
  queuedCount,
  active,
  onSelect,
  onMoveCollectionToFolder,
  onManageFolders,
  authRequired = false,
  onLogout,
  collapsed = false,
  overlay = false,
  onToggleCollapsed,
}: Props) {
  const [expandedFolders, setExpandedFolders] = useState<Record<string, boolean>>(
    readExpandedFolders
  );
  const [draggingColId, setDraggingColId] = useState<string | null>(null);
  const [dragOverTarget, setDragOverTarget] = useState<string | null>(null);

  const grouped = useMemo(
    () => groupCollectionsByFolder(collections, folders),
    [collections, folders]
  );
  const folderGroups = grouped.filter((g) => g.folder !== null);
  const ungroupedCollections = grouped.find((g) => g.folder === null)?.collections || [];

  const draggingCol = draggingColId
    ? collections.find((c) => c.id === draggingColId) || null
    : null;

  function setFolderExpanded(folderId: string, expanded: boolean) {
    setExpandedFolders((prev) => {
      const next = { ...prev, [folderId]: expanded };
      writeExpandedFolders(next);
      return next;
    });
  }

  function toggleFolder(folderId: string) {
    setExpandedFolders((prev) => {
      const next = { ...prev, [folderId]: !prev[folderId] };
      writeExpandedFolders(next);
      return next;
    });
  }

  function handleCollectionDragStart(e: DragEvent, colId: string) {
    e.dataTransfer.setData("text/plain", colId);
    e.dataTransfer.effectAllowed = "move";
    setDraggingColId(colId);
  }

  function handleCollectionDragEnd() {
    setDraggingColId(null);
    setDragOverTarget(null);
  }

  function handleFolderDragOver(e: DragEvent, targetId: string) {
    if (!onMoveCollectionToFolder) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    if (dragOverTarget !== targetId) {
      setDragOverTarget(targetId);
    }
  }

  function handleDropOnFolder(e: DragEvent, folderId: string | null) {
    if (!onMoveCollectionToFolder) return;
    e.preventDefault();
    const colId = e.dataTransfer.getData("text/plain") || draggingColId;
    setDraggingColId(null);
    setDragOverTarget(null);
    if (!colId) return;
    const col = collections.find((c) => c.id === colId);
    if (!col || (col.folder_id || null) === folderId) return;
    if (folderId) {
      setFolderExpanded(folderId, true);
    }
    onMoveCollectionToFolder(colId, folderId);
  }

  const isSelected = (kind: NavSection["kind"], slug?: string) => {
    if (active.kind !== kind) return false;
    if (kind === "collection" && active.kind === "collection") {
      return active.slug === slug;
    }
    if (kind === "folder" && active.kind === "folder") {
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

  function renderCollectionButton(col: Collection, nested = false) {
    const canDrag = !collapsed && Boolean(onMoveCollectionToFolder);
    return (
      <button
        key={col.id}
        type="button"
        draggable={canDrag}
        onDragStart={canDrag ? (e) => handleCollectionDragStart(e, col.id) : undefined}
        onDragEnd={canDrag ? handleCollectionDragEnd : undefined}
        className={`${navBtn(isSelected("collection", col.slug))} ${
          nested && !collapsed ? "py-1 text-[13px]" : ""
        } ${draggingColId === col.id ? "opacity-50" : ""}`}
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
    );
  }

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
          className={navBtn(isSelected("favorites"))}
          onClick={() => onSelect({ kind: "favorites" })}
          aria-label="Favorites"
          title={collapsed ? "Favorites" : undefined}
        >
          <span className={`flex items-center ${collapsed ? "" : "gap-2"}`}>
            <Star
              className={`h-4 w-4 shrink-0 ${
                isSelected("favorites") ? "fill-amber-400 text-amber-500" : "text-amber-500"
              }`}
            />
            <span className={labelClass}>Favorites</span>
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
          <div className="mb-1.5 flex shrink-0 items-center justify-between px-2">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
              Collections
            </span>
            {onManageFolders && (
              <button
                type="button"
                onClick={onManageFolders}
                aria-label="Manage folders"
                title="Manage folders"
                className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[11px] font-medium text-slate-500 transition hover:bg-slate-200/70 hover:text-slate-900"
              >
                <FolderPlus className="h-3.5 w-3.5" />
                <span>Folders</span>
              </button>
            )}
          </div>
        )}
        <div className={`flex-1 space-y-0.5 overflow-y-auto ${collapsed ? "" : "pr-1"}`}>
          {folderGroups.map(({ folder, collections: childCols }) => {
            if (!folder) return null;
            const isExpanded = Boolean(expandedFolders[folder.id]);
            const folderItemCount = childCols.reduce((sum, c) => sum + c.item_count, 0);
            const hasActiveChild =
              active.kind === "collection" && childCols.some((c) => c.slug === active.slug);
            const folderActive = isSelected("folder", folder.slug);
            const isDragOver = dragOverTarget === folder.id;

            if (collapsed) {
              return (
                <button
                  key={folder.id}
                  type="button"
                  className={navBtn(folderActive || hasActiveChild)}
                  onClick={() => {
                    setFolderExpanded(folder.id, true);
                    if (onToggleCollapsed) {
                      onToggleCollapsed();
                    } else {
                      onSelect({ kind: "folder", slug: folder.slug });
                    }
                  }}
                  aria-label={folder.name}
                  title={`${folder.name} (${folderItemCount})`}
                >
                  <span className="shrink-0">{folder.icon || "📁"}</span>
                </button>
              );
            }

            return (
              <div
                key={folder.id}
                onDragOver={(e) => handleFolderDragOver(e, folder.id)}
                onDragLeave={(e) => {
                  if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
                    setDragOverTarget((prev) => (prev === folder.id ? null : prev));
                  }
                }}
                onDrop={(e) => handleDropOnFolder(e, folder.id)}
                className={`rounded-lg transition ${
                  isDragOver ? "bg-sky-50 ring-2 ring-sky-400" : ""
                }`}
              >
                <div
                  className={`group flex items-center rounded-lg transition ${
                    folderActive
                      ? "bg-slate-200/80 font-medium text-slate-900"
                      : hasActiveChild && !isExpanded
                        ? "bg-slate-200/40 font-medium text-slate-900"
                        : "text-slate-700 hover:bg-slate-100 hover:text-slate-900"
                  }`}
                >
                  <button
                    type="button"
                    aria-expanded={isExpanded}
                    aria-label={folder.name}
                    onClick={() => toggleFolder(folder.id)}
                    className="flex min-w-0 flex-1 items-center gap-1.5 py-1.5 pl-1.5 pr-1 text-left text-sm"
                  >
                    {isExpanded ? (
                      <ChevronDown className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                    ) : (
                      <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-400" />
                    )}
                    <span className="shrink-0">{folder.icon || "📁"}</span>
                    <span className="min-w-0 truncate font-medium">{folder.name}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => onSelect({ kind: "folder", slug: folder.slug })}
                    aria-label={`View all in ${folder.name}`}
                    title={`View all items in ${folder.name}`}
                    className={`rounded p-1 text-slate-400 transition hover:bg-slate-200/80 hover:text-slate-800 ${
                      folderActive
                        ? "text-slate-700 opacity-100"
                        : "opacity-0 group-hover:opacity-100 focus:opacity-100"
                    }`}
                  >
                    <Layers className="h-3.5 w-3.5" />
                  </button>
                  <span className="pr-2.5 text-xs text-slate-400">{folderItemCount}</span>
                </div>

                {isExpanded && (
                  <div className="ml-3 mt-0.5 space-y-0.5 border-l border-slate-200 pl-2">
                    {childCols.length === 0 ? (
                      <div className="px-2 py-1 text-[11px] italic text-slate-400">
                        Empty folder
                      </div>
                    ) : (
                      childCols.map((col) => renderCollectionButton(col, true))
                    )}
                  </div>
                )}
              </div>
            );
          })}

          {!collapsed && draggingCol?.folder_id && onMoveCollectionToFolder && (
            <div
              onDragOver={(e) => handleFolderDragOver(e, "__ungrouped")}
              onDragLeave={() =>
                setDragOverTarget((prev) => (prev === "__ungrouped" ? null : prev))
              }
              onDrop={(e) => handleDropOnFolder(e, null)}
              className={`mt-1.5 rounded-lg border border-dashed px-2.5 py-2 text-center text-[11px] transition ${
                dragOverTarget === "__ungrouped"
                  ? "border-sky-400 bg-sky-50 font-medium text-sky-700"
                  : "border-slate-300 text-slate-400"
              }`}
            >
              Drop here for top-level (no folder)
            </div>
          )}

          {folderGroups.length > 0 && ungroupedCollections.length > 0 && (
            <div className="my-1.5 border-t border-slate-200/80" />
          )}

          {ungroupedCollections.map((col) => renderCollectionButton(col, false))}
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
