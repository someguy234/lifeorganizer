import { FormEvent } from "react";
import { Sparkles } from "lucide-react";
import { AskSearchResult, ObsidianVault } from "../api/client";

interface Props {
  query: string;
  onQueryChange: (q: string) => void;
  vaults: ObsidianVault[];
  vaultId: string;
  onVaultIdChange: (id: string) => void;
  loading: boolean;
  result: AskSearchResult | null;
  error: string | null;
  onAsk: () => void;
  onOpenItem: (itemId: string) => void;
}

export function AskSearchPanel({
  query,
  onQueryChange,
  vaults,
  vaultId,
  onVaultIdChange,
  loading,
  result,
  error,
  onAsk,
  onOpenItem,
}: Props) {
  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    onAsk();
  }

  return (
    <div className="space-y-3">
      <form onSubmit={handleSubmit} className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[240px] flex-1">
          <Sparkles className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-indigo-500" />
          <input
            type="text"
            value={query}
            onChange={(e) => onQueryChange(e.target.value)}
            placeholder="Ask a question across your notes, e.g. which Python packaging tools did I save?"
            className="w-full rounded-lg border border-slate-200 bg-white py-1.5 pl-8 pr-3 text-xs focus:border-slate-400 focus:outline-none"
          />
        </div>
        <select
          value={vaultId}
          onChange={(e) => onVaultIdChange(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-700"
        >
          <option value="">All knowledge</option>
          {vaults.map((vault) => (
            <option key={vault.id} value={vault.id}>
              Vault: {vault.name}
            </option>
          ))}
        </select>
        <button
          type="submit"
          disabled={loading || !query.trim()}
          className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {loading ? "Searching…" : "Ask"}
        </button>
      </form>

      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          {error}
        </div>
      )}

      {result && (
        <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-4">
          <div className="text-[11px] font-medium uppercase tracking-wide text-slate-400">
            {result.mode === "llm" ? "Comprehensive answer" : "Retrieved notes"}
            {result.vault_name ? ` · ${result.vault_name}` : ""}
          </div>
          <div className="whitespace-pre-wrap text-sm leading-6 text-slate-800">{result.answer}</div>
          {result.llm_error && (
            <div className="text-[11px] text-amber-700">Model unavailable: {result.llm_error}</div>
          )}
          {result.hits.length > 0 && (
            <div className="space-y-1.5">
              <div className="text-[11px] font-medium text-slate-500">Cited notes</div>
              {result.hits.map((hit) => (
                <button
                  key={hit.id}
                  type="button"
                  onClick={() => onOpenItem(hit.id)}
                  className="block w-full rounded-lg border border-slate-100 px-3 py-2 text-left hover:bg-slate-50"
                >
                  <div className="text-xs font-semibold text-slate-900">{hit.title}</div>
                  <div className="text-[11px] text-slate-500">
                    {hit.collection_name || hit.collection_slug}
                    {hit.summary_what ? ` · ${hit.summary_what}` : ""}
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
