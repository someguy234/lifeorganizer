import { useEffect, useState } from "react";
import { ArrowDown, ArrowUp, Check, FolderPlus, Pencil, Trash2, X } from "lucide-react";
import { api, Collection, CollectionFolder } from "../api/client";

const QUICK_ICONS = ["🍽️", "🛠️", "🎬", "📚", "💡", "🏠", "✈️", "💼", "🎮", "📁"];

interface FolderManagerContentProps {
  folders: CollectionFolder[];
  collections: Collection[];
  onChanged: () => void;
}

export function FolderManagerContent({
  folders,
  collections,
  onChanged,
}: FolderManagerContentProps) {
  const [newName, setNewName] = useState("");
  const [newIcon, setNewIcon] = useState("📁");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState("");
  const [editIcon, setEditIcon] = useState("");
  const [busy, setBusy] = useState(false);
  const [statusMsg, setStatusMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const sortedFolders = [...folders].sort(
    (a, b) => a.sort_order - b.sort_order || a.name.localeCompare(b.name)
  );

  async function handleCreateFolder() {
    const trimmed = newName.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await api.createFolder({
        name: trimmed,
        icon: newIcon.trim() || null,
      });
      setNewName("");
      setNewIcon("📁");
      setStatusMsg(`Created folder "${trimmed}".`);
      onChanged();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  function startEdit(folder: CollectionFolder) {
    setEditingId(folder.id);
    setEditName(folder.name);
    setEditIcon(folder.icon || "");
    setErrorMsg(null);
  }

  async function handleSaveEdit(folderId: string) {
    const trimmed = editName.trim();
    if (!trimmed || busy) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await api.updateFolder(folderId, {
        name: trimmed,
        icon: editIcon.trim() || null,
      });
      setEditingId(null);
      setStatusMsg(`Updated folder "${trimmed}".`);
      onChanged();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleMoveOrder(index: number, direction: -1 | 1) {
    const targetIndex = index + direction;
    if (targetIndex < 0 || targetIndex >= sortedFolders.length || busy) return;
    const current = sortedFolders[index];
    const neighbor = sortedFolders[targetIndex];
    setBusy(true);
    setErrorMsg(null);
    try {
      const nextCurrentOrder =
        current.sort_order === neighbor.sort_order
          ? direction < 0
            ? neighbor.sort_order - 10
            : neighbor.sort_order + 10
          : neighbor.sort_order;
      const nextNeighborOrder =
        current.sort_order === neighbor.sort_order ? neighbor.sort_order : current.sort_order;
      await Promise.all([
        api.updateFolder(current.id, { sort_order: nextCurrentOrder }),
        api.updateFolder(neighbor.id, { sort_order: nextNeighborOrder }),
      ]);
      onChanged();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteFolder(folder: CollectionFolder) {
    if (busy) return;
    const ok = window.confirm(
      `Delete folder "${folder.name}"? Its collections and items will NOT be deleted — they will move back to the top level.`
    );
    if (!ok) return;
    setBusy(true);
    setErrorMsg(null);
    setStatusMsg(null);
    try {
      await api.deleteFolder(folder.id);
      if (editingId === folder.id) setEditingId(null);
      setStatusMsg(`Deleted folder "${folder.name}". Its collections moved to top-level.`);
      onChanged();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function handleAssignCollection(collectionId: string, folderId: string) {
    setErrorMsg(null);
    try {
      await api.updateCollection(collectionId, {
        folder_id: folderId || null,
      });
      onChanged();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <div className="space-y-5">
      {statusMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
          {statusMsg}
        </div>
      )}
      {errorMsg && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-800">
          {errorMsg}
        </div>
      )}

      {/* Create a new folder */}
      <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50/70 p-3">
        <div className="text-xs font-semibold text-slate-700">Create Folder</div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            type="text"
            aria-label="Folder icon"
            value={newIcon}
            onChange={(e) => setNewIcon(e.target.value)}
            maxLength={8}
            className="w-12 rounded-lg border border-slate-200 bg-white px-2 py-1.5 text-center text-sm"
            title="Emoji icon"
          />
          <input
            type="text"
            aria-label="New folder name"
            placeholder="e.g. Food & Drink, Projects, Entertainment..."
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                e.preventDefault();
                handleCreateFolder();
              }
            }}
            className="min-w-[180px] flex-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs focus:border-slate-400 focus:outline-none"
          />
          <button
            type="button"
            disabled={busy || !newName.trim()}
            onClick={handleCreateFolder}
            className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-40"
          >
            <FolderPlus className="h-3.5 w-3.5" /> Add Folder
          </button>
        </div>
        <div className="flex flex-wrap items-center gap-1">
          <span className="mr-1 text-[11px] text-slate-400">Quick icons:</span>
          {QUICK_ICONS.map((emoji) => (
            <button
              key={emoji}
              type="button"
              onClick={() => setNewIcon(emoji)}
              className={`rounded px-1.5 py-0.5 text-xs transition hover:bg-slate-200 ${
                newIcon === emoji ? "bg-slate-200 ring-1 ring-slate-400" : ""
              }`}
            >
              {emoji}
            </button>
          ))}
        </div>
      </div>

      {/* Existing folders */}
      <div className="space-y-2">
        <div className="text-xs font-semibold text-slate-700">
          Folders ({sortedFolders.length})
        </div>
        {sortedFolders.length === 0 ? (
          <p className="rounded-lg border border-dashed border-slate-200 p-3 text-xs text-slate-500">
            No folders yet. Create a folder above to group collections in the sidebar.
          </p>
        ) : (
          <div className="divide-y divide-slate-100 rounded-lg border border-slate-200 bg-white">
            {sortedFolders.map((folder, index) => {
              const memberCols = collections.filter((c) => c.folder_id === folder.id);
              const isEditing = editingId === folder.id;
              return (
                <div
                  key={folder.id}
                  className="flex flex-wrap items-center justify-between gap-2 px-3 py-2.5"
                >
                  {isEditing ? (
                    <div className="flex flex-1 flex-wrap items-center gap-2">
                      <input
                        type="text"
                        aria-label="Edit folder icon"
                        value={editIcon}
                        onChange={(e) => setEditIcon(e.target.value)}
                        maxLength={8}
                        className="w-12 rounded border border-slate-300 px-1.5 py-1 text-center text-sm"
                      />
                      <input
                        type="text"
                        aria-label="Edit folder name"
                        value={editName}
                        onChange={(e) => setEditName(e.target.value)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") {
                            e.preventDefault();
                            handleSaveEdit(folder.id);
                          } else if (e.key === "Escape") {
                            setEditingId(null);
                          }
                        }}
                        className="min-w-[140px] flex-1 rounded border border-slate-300 px-2 py-1 text-xs"
                      />
                      <button
                        type="button"
                        disabled={busy || !editName.trim()}
                        onClick={() => handleSaveEdit(folder.id)}
                        className="inline-flex items-center gap-1 rounded bg-slate-900 px-2 py-1 text-xs font-medium text-white hover:bg-slate-800"
                      >
                        <Check className="h-3.5 w-3.5" /> Save
                      </button>
                      <button
                        type="button"
                        onClick={() => setEditingId(null)}
                        className="rounded border border-slate-200 px-2 py-1 text-xs text-slate-600 hover:bg-slate-50"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <>
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <span>{folder.icon || "📁"}</span>
                          <span className="truncate text-xs font-semibold text-slate-900">
                            {folder.name}
                          </span>
                          <span className="rounded-full bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-500">
                            {memberCols.length}{" "}
                            {memberCols.length === 1 ? "collection" : "collections"}
                          </span>
                        </div>
                        {memberCols.length > 0 && (
                          <div className="mt-1 flex flex-wrap gap-1">
                            {memberCols.map((c) => (
                              <span
                                key={c.id}
                                className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600"
                              >
                                {c.icon ? `${c.icon} ` : ""}
                                {c.name}
                              </span>
                            ))}
                          </div>
                        )}
                      </div>
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          disabled={busy || index === 0}
                          onClick={() => handleMoveOrder(index, -1)}
                          aria-label={`Move ${folder.name} up`}
                          title="Move up"
                          className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-30"
                        >
                          <ArrowUp className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          disabled={busy || index === sortedFolders.length - 1}
                          onClick={() => handleMoveOrder(index, 1)}
                          aria-label={`Move ${folder.name} down`}
                          title="Move down"
                          className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 disabled:opacity-30"
                        >
                          <ArrowDown className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => startEdit(folder)}
                          aria-label={`Rename ${folder.name}`}
                          title="Rename / edit icon"
                          className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
                        >
                          <Pencil className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          disabled={busy}
                          onClick={() => handleDeleteFolder(folder)}
                          aria-label={`Delete ${folder.name}`}
                          title="Delete folder (keeps collections)"
                          className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Organize collections into folders */}
      <div className="space-y-2">
        <div className="flex items-baseline justify-between">
          <div className="text-xs font-semibold text-slate-700">Organize Collections</div>
          <span className="text-[11px] text-slate-400">
            You can also drag collections directly onto folders in the sidebar
          </span>
        </div>
        <div className="max-h-64 divide-y divide-slate-100 overflow-y-auto rounded-lg border border-slate-200 bg-white">
          {collections.map((col) => (
            <div
              key={col.id}
              className="flex items-center justify-between gap-3 px-3 py-2 text-xs"
            >
              <span className="flex min-w-0 items-center gap-1.5 truncate font-medium text-slate-800">
                <span>{col.icon || "📁"}</span>
                <span className="truncate">{col.name}</span>
                <span className="text-[11px] font-normal text-slate-400">({col.item_count})</span>
              </span>
              <select
                aria-label={`Folder for ${col.name}`}
                value={col.folder_id || ""}
                onChange={(e) => handleAssignCollection(col.id, e.target.value)}
                className="shrink-0 rounded-lg border border-slate-200 bg-white px-2 py-1 text-xs text-slate-700"
              >
                <option value="">No folder (top-level)</option>
                {sortedFolders.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.icon ? `${f.icon} ` : ""}
                    {f.name}
                  </option>
                ))}
              </select>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

interface FolderManagerModalProps {
  open: boolean;
  folders: CollectionFolder[];
  collections: Collection[];
  onClose: () => void;
  onChanged: () => void;
}

export function FolderManagerModal({
  open,
  folders,
  collections,
  onClose,
  onChanged,
}: FolderManagerModalProps) {
  useEffect(() => {
    if (!open) return;
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/40 p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Manage Sidebar Folders"
        className="flex max-h-[85vh] w-full max-w-xl flex-col overflow-hidden rounded-xl bg-white shadow-2xl"
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-5 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-slate-900">Manage Sidebar Folders</h2>
            <p className="text-[11px] text-slate-500">
              Group collections into collapsible sidebar folders. Deleting a folder keeps all
              collections and items.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close folder manager"
            className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-5">
          <FolderManagerContent
            folders={folders}
            collections={collections}
            onChanged={onChanged}
          />
        </div>
      </div>
    </div>
  );
}
