import { FormEvent, useEffect, useMemo, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Download, FolderOpen, RefreshCw, Trash2 } from "lucide-react";
import { api, Collection, ObsidianVault, Tag, VaultNoteSummary } from "../api/client";

interface Props {
  collections: Collection[];
}

export function VaultsSettings({ collections }: Props) {
  const qc = useQueryClient();
  const [vaults, setVaults] = useState<ObsidianVault[]>([]);
  const [tags, setTags] = useState<Tag[]>([]);
  const [name, setName] = useState("");
  const [selectedCollections, setSelectedCollections] = useState<string[]>([]);
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [includeArchived, setIncludeArchived] = useState(false);
  const [autoSync, setAutoSync] = useState(true);
  const [status, setStatus] = useState<string | null>(null);
  const [activeVaultId, setActiveVaultId] = useState<string | null>(null);
  const [notes, setNotes] = useState<VaultNoteSummary[]>([]);
  const [notePath, setNotePath] = useState<string | null>(null);
  const [noteContent, setNoteContent] = useState<string>("");
  const [editingId, setEditingId] = useState<string | null>(null);

  const collectionById = useMemo(
    () => Object.fromEntries(collections.map((c) => [c.id, c])),
    [collections]
  );

  async function refreshVaults() {
    const rows = await api.listVaults();
    setVaults(rows);
    qc.invalidateQueries({ queryKey: ["vaults"] });
    return rows;
  }

  useEffect(() => {
    refreshVaults().catch((err) => setStatus(`Error: ${(err as Error).message}`));
    api.listTags().then(setTags).catch(() => {});
  }, []);

  function toggleValue(list: string[], value: string, setter: (next: string[]) => void) {
    setter(list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);
  }

  function startEdit(vault: ObsidianVault) {
    setEditingId(vault.id);
    setName(vault.name);
    setSelectedCollections(vault.collection_ids);
    setSelectedTags(vault.tag_slugs);
    setIncludeArchived(vault.include_archived);
    setAutoSync(vault.auto_sync);
  }

  function resetForm() {
    setEditingId(null);
    setName("");
    setSelectedCollections([]);
    setSelectedTags([]);
    setIncludeArchived(false);
    setAutoSync(true);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    try {
      const body = {
        name: name.trim(),
        collection_ids: selectedCollections,
        tag_slugs: selectedTags,
        include_archived: includeArchived,
        auto_sync: autoSync,
      };
      const saved = editingId ? await api.updateVault(editingId, body) : await api.createVault(body);
      setStatus(
        `${editingId ? "Updated" : "Created"} vault “${saved.name}” with ${saved.note_count} notes.`
      );
      resetForm();
      await refreshVaults();
      await openVault(saved.id);
    } catch (err) {
      setStatus(`Error: ${(err as Error).message}`);
    }
  }

  async function openVault(id: string) {
    setActiveVaultId(id);
    const res = await api.listVaultNotes(id);
    setNotes(res.items);
    const first = res.items[0]?.path || null;
    if (first) {
      await openNote(id, first);
    } else {
      setNotePath(null);
      setNoteContent("");
    }
  }

  async function openNote(vaultId: string, path: string) {
    const res = await api.getVaultNote(vaultId, path);
    setNotePath(path);
    setNoteContent(res.content);
  }

  async function rebuild(id: string) {
    try {
      const vault = await api.rebuildVault(id);
      setStatus(`Rebuilt “${vault.name}” (${vault.note_count} notes).`);
      await refreshVaults();
      if (activeVaultId === id) await openVault(id);
    } catch (err) {
      setStatus(`Rebuild error: ${(err as Error).message}`);
    }
  }

  async function download(vault: ObsidianVault) {
    try {
      await api.downloadVault(vault.id, `${vault.slug}.zip`);
      setStatus(`Downloaded ${vault.slug}.zip`);
    } catch (err) {
      setStatus(`Download error: ${(err as Error).message}`);
    }
  }

  async function remove(vault: ObsidianVault) {
    if (!window.confirm(`Delete vault “${vault.name}”? Generated files will be removed.`)) return;
    try {
      await api.deleteVault(vault.id);
      if (activeVaultId === vault.id) {
        setActiveVaultId(null);
        setNotes([]);
        setNotePath(null);
        setNoteContent("");
      }
      await refreshVaults();
      setStatus(`Deleted vault “${vault.name}”.`);
    } catch (err) {
      setStatus(`Delete error: ${(err as Error).message}`);
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-lg font-semibold text-slate-900">Obsidian Vaults</h2>
        <p className="text-xs text-slate-500">
          Pick topics and optional tag sections. New items in those topics are written into the vault
          automatically, and you can browse or download the vault for Obsidian.
        </p>
      </div>

      {status && (
        <div className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs text-slate-700">
          {status}
        </div>
      )}

      <form onSubmit={handleSubmit} className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-end gap-3">
          <label className="min-w-[220px] flex-1 text-xs font-medium text-slate-600">
            Vault name
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Coding research"
              className="mt-1 w-full rounded-lg border border-slate-200 px-2.5 py-1.5 text-sm"
            />
          </label>
          <label className="flex items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={autoSync}
              onChange={(e) => setAutoSync(e.target.checked)}
            />
            Auto-sync when items change
          </label>
          <label className="flex items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={includeArchived}
              onChange={(e) => setIncludeArchived(e.target.checked)}
            />
            Include archived
          </label>
        </div>

        <div>
          <div className="mb-1 text-xs font-medium text-slate-600">Topics / collections</div>
          <div className="flex flex-wrap gap-1.5">
            {collections.map((col) => {
              const active = selectedCollections.includes(col.id);
              return (
                <button
                  key={col.id}
                  type="button"
                  onClick={() => toggleValue(selectedCollections, col.id, setSelectedCollections)}
                  className={`rounded-md border px-2 py-0.5 text-xs ${
                    active
                      ? "border-slate-900 bg-slate-900 text-white"
                      : "border-slate-200 bg-slate-50 text-slate-700"
                  }`}
                >
                  {col.icon || "📁"} {col.name}
                </button>
              );
            })}
          </div>
          <p className="mt-1 text-[11px] text-slate-400">
            Leave all topics unselected to include every collection.
          </p>
        </div>

        {tags.length > 0 && (
          <div>
            <div className="mb-1 text-xs font-medium text-slate-600">Optional tag sections</div>
            <div className="flex flex-wrap gap-1.5">
              {tags.slice(0, 40).map((tag) => {
                const active = selectedTags.includes(tag.slug);
                return (
                  <button
                    key={tag.id}
                    type="button"
                    onClick={() => toggleValue(selectedTags, tag.slug, setSelectedTags)}
                    className={`rounded-md border px-2 py-0.5 text-xs ${
                      active
                        ? "border-slate-900 bg-slate-900 text-white"
                        : "border-slate-200 bg-slate-50 text-slate-700"
                    }`}
                  >
                    {tag.name}
                  </button>
                );
              })}
            </div>
          </div>
        )}

        <div className="flex gap-2">
          <button
            type="submit"
            className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
          >
            {editingId ? "Save vault" : "Create vault"}
          </button>
          {editingId && (
            <button
              type="button"
              onClick={resetForm}
              className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs text-slate-700"
            >
              Cancel
            </button>
          )}
        </div>
      </form>

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
        <div className="space-y-2">
          {vaults.length === 0 && (
            <div className="rounded-xl border border-dashed border-slate-200 bg-white p-4 text-xs text-slate-500">
              No vaults yet. Create one to export selected topics as Obsidian notes.
            </div>
          )}
          {vaults.map((vault) => (
            <div
              key={vault.id}
              className={`rounded-xl border bg-white p-3 ${
                activeVaultId === vault.id ? "border-slate-900" : "border-slate-200"
              }`}
            >
              <div className="flex items-start justify-between gap-2">
                <button type="button" className="text-left" onClick={() => openVault(vault.id)}>
                  <div className="text-sm font-semibold text-slate-900">{vault.name}</div>
                  <div className="text-[11px] text-slate-500">
                    {vault.note_count} notes
                    {vault.auto_sync ? " · auto-sync on" : " · manual sync"}
                    {vault.last_synced_at ? ` · synced ${new Date(vault.last_synced_at).toLocaleString()}` : ""}
                  </div>
                  <div className="mt-1 text-[11px] text-slate-400">
                    {(vault.collection_ids.length
                      ? vault.collection_ids.map((id) => collectionById[id]?.name || id)
                      : ["All collections"]
                    ).join(", ")}
                    {vault.tag_slugs.length ? ` · tags: ${vault.tag_slugs.join(", ")}` : ""}
                  </div>
                  <div className="mt-1 break-all font-mono text-[10px] text-slate-400">{vault.path}</div>
                </button>
                <div className="flex shrink-0 gap-1">
                  <button
                    type="button"
                    title="Open notes"
                    onClick={() => openVault(vault.id)}
                    className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100"
                  >
                    <FolderOpen className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    title="Rebuild"
                    onClick={() => rebuild(vault.id)}
                    className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100"
                  >
                    <RefreshCw className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    title="Download zip"
                    onClick={() => download(vault)}
                    className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100"
                  >
                    <Download className="h-3.5 w-3.5" />
                  </button>
                  <button
                    type="button"
                    title="Delete"
                    onClick={() => remove(vault)}
                    className="rounded-md p-1.5 text-slate-500 hover:bg-slate-100"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
              {vault.last_error && (
                <div className="mt-2 text-[11px] text-rose-600">{vault.last_error}</div>
              )}
              <button
                type="button"
                onClick={() => startEdit(vault)}
                className="mt-2 text-[11px] font-medium text-slate-600 hover:text-slate-900"
              >
                Edit topics
              </button>
            </div>
          ))}
        </div>

        <div className="rounded-xl border border-slate-200 bg-white">
          <div className="border-b border-slate-200 px-3 py-2 text-xs font-medium text-slate-600">
            {activeVaultId ? "Vault notes" : "Select a vault to browse notes"}
          </div>
          {activeVaultId && (
            <div className="grid min-h-[320px] grid-cols-[180px_minmax(0,1fr)]">
              <div className="max-h-[480px] overflow-y-auto border-r border-slate-100 p-2">
                {notes.map((note) => (
                  <button
                    key={note.path}
                    type="button"
                    onClick={() => openNote(activeVaultId, note.path)}
                    className={`mb-0.5 block w-full truncate rounded px-2 py-1 text-left text-[11px] ${
                      notePath === note.path ? "bg-slate-900 text-white" : "text-slate-600 hover:bg-slate-50"
                    }`}
                  >
                    {note.title}
                  </button>
                ))}
              </div>
              <pre className="max-h-[480px] overflow-auto whitespace-pre-wrap p-3 text-[11px] leading-5 text-slate-700">
                {noteContent || "No note selected."}
              </pre>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
