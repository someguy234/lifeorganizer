import { useEffect, useState } from "react";
import { Download, GitMerge, Plus, RefreshCw, Save, Upload } from "lucide-react";
import { api, Collection, CollectionFolder, ParsingWorkflow } from "../api/client";
import { FolderManagerContent } from "./FolderManagerModal";

interface Props {
  collections: Collection[];
  folders?: CollectionFolder[];
  onChanged: () => void;
}

export function WorkflowsAndCategoriesSettings({ collections, folders = [], onChanged }: Props) {
  const [workflows, setWorkflows] = useState<ParsingWorkflow[]>([]);
  const [selectedColId, setSelectedColId] = useState<string>(collections[0]?.id || "");
  const [instructions, setInstructions] = useState("");
  const [workflowId, setWorkflowId] = useState("");
  const [folderId, setFolderId] = useState("");
  const [resolutionMode, setResolutionMode] = useState<string>("");
  const [mergeTargetId, setMergeTargetId] = useState("");
  const [newCatName, setNewCatName] = useState("");
  const [newCatFolderId, setNewCatFolderId] = useState("");
  const [yamlText, setYamlText] = useState("");
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  useEffect(() => {
    api.listWorkflows().then(setWorkflows).catch(() => {});
  }, []);

  const selectedCol = collections.find((c) => c.id === selectedColId) || collections[0];

  useEffect(() => {
    if (!selectedCol) return;
    setSelectedColId(selectedCol.id);
    setInstructions(selectedCol.extraction_instructions || "");
    setWorkflowId(selectedCol.workflow_id || "");
    setFolderId(selectedCol.folder_id || "");
    setResolutionMode(selectedCol.source_resolution_mode || "");
  }, [selectedCol?.id, selectedCol?.folder_id]);

  async function saveCollection() {
    if (!selectedCol) return;
    await api.updateCollection(selectedCol.id, {
      extraction_instructions: instructions,
      workflow_id: workflowId || null,
      folder_id: folderId || null,
      source_resolution_mode: (resolutionMode || null) as Collection["source_resolution_mode"],
    });
    setStatusMsg(`Saved instructions & workflow for "${selectedCol.name}".`);
    onChanged();
  }

  async function createCollection() {
    if (!newCatName.trim()) return;
    await api.createCollection({
      name: newCatName.trim(),
      folder_id: newCatFolderId || null,
    });
    setNewCatName("");
    setNewCatFolderId("");
    setStatusMsg("Created new top-level collection.");
    onChanged();
  }

  async function handleMerge() {
    if (!selectedCol || !mergeTargetId || mergeTargetId === selectedCol.id) return;
    const res = await api.mergeCollection(selectedCol.id, mergeTargetId);
    setStatusMsg(`Merged ${res.moved_items} items into target collection.`);
    setMergeTargetId("");
    onChanged();
  }

  async function handleReExtractCollection() {
    if (!selectedCol) return;
    const ok = window.confirm(
      `Re-extract every source post in "${selectedCol.name}" using its current workflow? Approved items are preserved.`
    );
    if (!ok) return;
    setStatusMsg(`Queuing re-extraction for "${selectedCol.name}"…`);
    try {
      const res = await api.reExtractCollection(selectedCol.id);
      const skipped = res.skipped_already_active
        ? ` ${res.skipped_already_active} already in progress were skipped.`
        : "";
      setStatusMsg(
        `Queued ${res.queued} re-extract job(s) for "${selectedCol.name}" (${res.source_posts} unique source posts).${skipped} Track them in Ingestion Queue.`
      );
      onChanged();
    } catch (err) {
      setStatusMsg(`Re-extract failed: ${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function saveWorkflow(wf: ParsingWorkflow) {
    await api.updateWorkflow(wf.id, {
      fetch_comments: wf.fetch_comments,
      transcribe_audio: wf.transcribe_audio,
      extractor_backend: wf.extractor_backend,
      max_agent_turns: wf.max_agent_turns,
      max_tool_calls: wf.max_tool_calls,
      source_resolution_mode: wf.source_resolution_mode,
      allow_multi_item_split: wf.allow_multi_item_split,
      auto_approve_threshold: wf.auto_approve_threshold,
      system_prompt_addendum: wf.system_prompt_addendum,
    });
    setStatusMsg(`Updated workflow "${wf.name}".`);
    onChanged();
  }

  async function handleExportYaml() {
    const text = await api.exportWorkflowsYaml();
    setYamlText(text);
    setStatusMsg("Exported current workflows & collections to YAML below.");
  }

  async function handleImportYaml() {
    if (!yamlText.trim()) return;
    const res = await api.importWorkflowsYaml(yamlText);
    setStatusMsg(
      `Imported YAML: ${res.workflows_upserted} workflows upserted, ${res.collections_updated} collections updated.`
    );
    api.listWorkflows().then(setWorkflows);
    onChanged();
  }

  return (
    <div className="space-y-6">
      <div>
        <h2 className="text-lg font-semibold text-slate-900">
          Categories, Extraction Instructions & Parsing Workflows
        </h2>
        <p className="text-xs text-slate-500">
          Customize how the AI agent extracts items per top-level category, manage auto-created
          categories, or export/import workflows.yaml.
        </p>
      </div>

      {statusMsg && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
          {statusMsg}
        </div>
      )}

      {/* Sidebar Folders */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Sidebar Folders</h3>
          <p className="text-xs text-slate-500">
            Group collections into collapsible folders in the sidebar. Deleting a folder keeps all
            collections and moves them back to the top level.
          </p>
        </div>
        <FolderManagerContent
          folders={folders}
          collections={collections}
          onChanged={onChanged}
        />
      </div>

      {/* Per-Category Instructions */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-900">Per-Category Instructions</h3>
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              placeholder="New category name..."
              value={newCatName}
              onChange={(e) => setNewCatName(e.target.value)}
              className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs"
            />
            {folders.length > 0 && (
              <select
                aria-label="New category folder"
                value={newCatFolderId}
                onChange={(e) => setNewCatFolderId(e.target.value)}
                className="rounded-lg border border-slate-200 px-2 py-1 text-xs"
              >
                <option value="">No folder</option>
                {folders.map((f) => (
                  <option key={f.id} value={f.id}>
                    {f.icon ? `${f.icon} ` : ""}
                    {f.name}
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              onClick={createCollection}
              className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1 text-xs font-medium text-white"
            >
              <Plus className="h-3.5 w-3.5" /> Add Category
            </button>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 md:grid-cols-4">
          <select
            value={selectedCol?.id || ""}
            onChange={(e) => setSelectedColId(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          >
            {collections.map((c) => (
              <option key={c.id} value={c.id}>
                {c.icon ? `${c.icon} ` : ""}
                {c.name} {c.auto_created ? "(auto)" : ""}
              </option>
            ))}
          </select>

          <select
            aria-label="Category folder"
            value={folderId}
            onChange={(e) => setFolderId(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          >
            <option value="">Folder: None (top-level)</option>
            {folders.map((f) => (
              <option key={f.id} value={f.id}>
                Folder: {f.icon ? `${f.icon} ` : ""}
                {f.name}
              </option>
            ))}
          </select>

          <select
            value={workflowId}
            onChange={(e) => setWorkflowId(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          >
            <option value="">Default Workflow</option>
            {workflows.map((wf) => (
              <option key={wf.id} value={wf.id}>
                Workflow: {wf.name}
              </option>
            ))}
          </select>

          <select
            value={resolutionMode}
            onChange={(e) => setResolutionMode(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          >
            <option value="">Inherit URL Resolution from Workflow</option>
            <option value="code_repo">code_repo (GitHub/PyPI/npm lookup)</option>
            <option value="explicit_only">explicit_only (Explicit links only)</option>
            <option value="none">none (Original post link only)</option>
          </select>
        </div>

        <textarea
          rows={4}
          value={instructions}
          onChange={(e) => setInstructions(e.target.value)}
          placeholder="Tell the AI agent what fields, sub-tags, or source URLs to prioritize for this category..."
          className="w-full rounded-lg border border-slate-200 px-3 py-2 text-xs"
        />

        <div className="flex flex-wrap items-center justify-between gap-2">
          <button
            type="button"
            onClick={saveCollection}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
          >
            <Save className="h-3.5 w-3.5" /> Save Category Settings
          </button>

          {selectedCol && (
            <button
              type="button"
              onClick={handleReExtractCollection}
              title="Queue a re-extract job for every source post in this collection, using its current workflow"
              className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-medium text-indigo-800 hover:bg-indigo-100"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Re-extract Collection
            </button>
          )}

          {selectedCol && collections.length > 1 && (
            <div className="flex items-center gap-2">
              <select
                value={mergeTargetId}
                onChange={(e) => setMergeTargetId(e.target.value)}
                className="rounded-lg border border-slate-200 px-2 py-1 text-xs"
              >
                <option value="">Merge into...</option>
                {collections
                  .filter((c) => c.id !== selectedCol.id)
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
              </select>
              <button
                type="button"
                disabled={!mergeTargetId}
                onClick={handleMerge}
                className="inline-flex items-center gap-1 rounded-lg border border-amber-300 bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-800 disabled:opacity-40"
              >
                <GitMerge className="h-3.5 w-3.5" /> Merge
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Parsing Workflows */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-3">
        <h3 className="text-sm font-semibold text-slate-900">Parsing Workflows</h3>
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
          {workflows.map((wf) => (
            <div key={wf.id} className="rounded-lg border border-slate-200 p-3 space-y-2 text-xs">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-slate-900">{wf.name}</span>
                <span className="font-mono text-[11px] text-slate-400">{wf.slug}</span>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <label className="flex items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={wf.fetch_comments}
                    onChange={(e) =>
                      setWorkflows((prev) =>
                        prev.map((x) =>
                          x.id === wf.id ? { ...x, fetch_comments: e.target.checked } : x
                        )
                      )
                    }
                  />
                  Fetch comments
                </label>
                <label className="flex items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={wf.allow_multi_item_split}
                    onChange={(e) =>
                      setWorkflows((prev) =>
                        prev.map((x) =>
                          x.id === wf.id ? { ...x, allow_multi_item_split: e.target.checked } : x
                        )
                      )
                    }
                  />
                  Multi-item split
                </label>
                <label className="block">
                  <span className="text-slate-500">Max Agent Turns</span>
                  <input
                    type="number"
                    min={1}
                    max={25}
                    value={wf.max_agent_turns}
                    onChange={(e) =>
                      setWorkflows((prev) =>
                        prev.map((x) =>
                          x.id === wf.id ? { ...x, max_agent_turns: Number(e.target.value) } : x
                        )
                      )
                    }
                    className="mt-0.5 w-full rounded border border-slate-200 px-2 py-1"
                  />
                </label>
                <label className="block">
                  <span className="text-slate-500">Max Tool Calls</span>
                  <input
                    type="number"
                    min={0}
                    max={50}
                    value={wf.max_tool_calls}
                    onChange={(e) =>
                      setWorkflows((prev) =>
                        prev.map((x) =>
                          x.id === wf.id ? { ...x, max_tool_calls: Number(e.target.value) } : x
                        )
                      )
                    }
                    className="mt-0.5 w-full rounded border border-slate-200 px-2 py-1"
                  />
                </label>
              </div>
              <button
                type="button"
                onClick={() => saveWorkflow(wf)}
                className="rounded-lg border border-slate-300 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-50"
              >
                Save Workflow
              </button>
            </div>
          ))}
        </div>
      </div>

      {/* YAML Export / Import */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm space-y-2.5">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-slate-900">YAML Config Export / Import</h3>
          <div className="flex gap-2">
            <button
              type="button"
              onClick={handleExportYaml}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <Download className="h-3.5 w-3.5" /> Export YAML
            </button>
            <button
              type="button"
              onClick={handleImportYaml}
              className="inline-flex items-center gap-1 rounded-lg bg-slate-900 px-2.5 py-1 text-xs font-medium text-white hover:bg-slate-800"
            >
              <Upload className="h-3.5 w-3.5" /> Import YAML
            </button>
          </div>
        </div>
        <textarea
          rows={8}
          value={yamlText}
          onChange={(e) => setYamlText(e.target.value)}
          placeholder="Click Export YAML or paste workflows.yaml here to import..."
          className="w-full rounded-lg border border-slate-200 p-2.5 font-mono text-xs"
        />
      </div>
    </div>
  );
}
