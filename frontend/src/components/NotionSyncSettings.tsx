import { FormEvent, useEffect, useState } from "react";
import { RefreshCw, Share2 } from "lucide-react";
import { api, Collection, NotionBinding } from "../api/client";

interface Props {
  collections: Collection[];
}

export function NotionSyncSettings({ collections }: Props) {
  const [bindings, setBindings] = useState<NotionBinding[]>([]);
  const [collectionId, setCollectionId] = useState(collections[0]?.id || "");
  const [databaseId, setDatabaseId] = useState("");
  const [syncMode, setSyncMode] = useState<"manual" | "auto_on_approve" | "auto_all">("manual");
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    api.listNotionBindings().then(setBindings).catch(() => {});
  }, []);

  async function handleBind(e: FormEvent) {
    e.preventDefault();
    if (!collectionId || !databaseId.trim()) return;
    try {
      const b = await api.upsertNotionBinding({
        collection_id: collectionId,
        notion_database_id: databaseId.trim(),
        sync_mode: syncMode,
        enabled: true,
      });
      setStatus(
        b.schema_warnings.length
          ? `Bound with warnings: ${b.schema_warnings.join(" | ")}`
          : `Bound successfully to Notion database ${b.notion_database_id}.`
      );
      setDatabaseId("");
      api.listNotionBindings().then(setBindings);
    } catch (err) {
      setStatus(`Error: ${(err as Error).message}`);
    }
  }

  async function runSync(dryRun: boolean) {
    try {
      const res = await api.triggerNotionSync({ dry_run: dryRun });
      setStatus(
        `${dryRun ? "Dry Run" : "Sync"}: created=${res.created}, updated=${res.updated}, skipped=${res.skipped}, failed=${res.failed}`
      );
    } catch (err) {
      setStatus(`Sync error: ${(err as Error).message}`);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Optional Notion Sync</h2>
          <p className="text-xs text-slate-500">
            Map any local collection to a Notion database (Name, Tags, Date, URL + rich page body).
          </p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => runSync(true)}
            className="rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Dry Run
          </button>
          <button
            type="button"
            onClick={() => runSync(false)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Sync Now
          </button>
        </div>
      </div>

      {status && (
        <div className="rounded-lg border border-sky-200 bg-sky-50 px-3 py-2 text-xs text-sky-900">
          {status}
        </div>
      )}

      <form
        onSubmit={handleBind}
        className="grid grid-cols-1 gap-2 rounded-xl border border-slate-200 bg-white p-4 shadow-sm md:grid-cols-4"
      >
        <select
          value={collectionId}
          onChange={(e) => setCollectionId(e.target.value)}
          className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
        >
          {collections.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
        <input
          type="text"
          placeholder="Notion Database ID..."
          value={databaseId}
          onChange={(e) => setDatabaseId(e.target.value)}
          className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
        />
        <select
          value={syncMode}
          onChange={(e) => setSyncMode(e.target.value as NotionBinding["sync_mode"])}
          className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
        >
          <option value="manual">Manual Sync</option>
          <option value="auto_on_approve">Auto on Approve</option>
          <option value="auto_all">Auto All</option>
        </select>
        <button
          type="submit"
          className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white"
        >
          <Share2 className="h-3.5 w-3.5" /> Save Binding
        </button>
      </form>

      <div className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white shadow-sm">
        {bindings.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-500">
            No Notion databases bound yet. Local DB works completely standalone without Notion.
          </div>
        ) : (
          bindings.map((b) => {
            const col = collections.find((c) => c.id === b.collection_id);
            return (
              <div key={b.id} className="flex items-center justify-between p-3.5 text-xs">
                <div>
                  <div className="font-semibold text-slate-900">
                    {col?.name || b.collection_id} → {b.notion_database_name || b.notion_database_id}
                  </div>
                  <div className="text-slate-500">Mode: {b.sync_mode}</div>
                  {b.schema_warnings.length > 0 && (
                    <div className="mt-1 text-amber-700">{b.schema_warnings.join(" • ")}</div>
                  )}
                </div>
                <span className="rounded bg-emerald-100 px-2 py-0.5 font-medium text-emerald-800">
                  {b.enabled ? "Enabled" : "Disabled"}
                </span>
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
