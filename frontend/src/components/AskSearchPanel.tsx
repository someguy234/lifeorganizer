import { FormEvent, useEffect, useRef } from "react";
import { Sparkles } from "lucide-react";
import { AskSearchHit, ObsidianVault } from "../api/client";
import { MarkdownBody } from "./MarkdownBody";

export interface AskChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  hits?: AskSearchHit[];
  mode?: "llm" | "retrieval";
  llm_error?: string | null;
  vault_name?: string | null;
}

interface Props {
  query: string;
  onQueryChange: (q: string) => void;
  vaults: ObsidianVault[];
  vaultId: string;
  onVaultIdChange: (id: string) => void;
  loading: boolean;
  messages: AskChatMessage[];
  error: string | null;
  onAsk: () => void;
  onNewChat: () => void;
  onOpenItem: (itemId: string) => void;
}

export function AskSearchPanel({
  query,
  onQueryChange,
  vaults,
  vaultId,
  onVaultIdChange,
  loading,
  messages,
  error,
  onAsk,
  onNewChat,
  onOpenItem,
}: Props) {
  const threadRef = useRef<HTMLDivElement>(null);
  const started = messages.length > 0;

  useEffect(() => {
    const node = threadRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [messages, loading]);

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    onAsk();
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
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
          <span className="text-[11px] text-slate-500">
            {started ? "Ask a follow-up to keep going." : "Start a chat about your notes."}
          </span>
        </div>
        {started && (
          <button
            type="button"
            onClick={onNewChat}
            className="rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            New chat
          </button>
        )}
      </div>

      {(started || loading) && (
        <div
          ref={threadRef}
          className="max-h-[min(60vh,36rem)] space-y-3 overflow-y-auto rounded-xl border border-slate-200 bg-white p-4"
        >
          {messages.map((message) =>
            message.role === "user" ? (
              <div key={message.id} className="flex justify-end">
                <div className="max-w-[85%] rounded-2xl bg-slate-900 px-3 py-2 text-sm leading-6 text-white">
                  {message.content}
                </div>
              </div>
            ) : (
              <div key={message.id} className="space-y-2">
                <div className="text-[11px] font-medium uppercase tracking-wide text-slate-400">
                  {message.mode === "llm" ? "Answer" : "Retrieved notes"}
                  {message.vault_name ? ` · ${message.vault_name}` : ""}
                </div>
                <MarkdownBody content={message.content} />
                {message.llm_error && (
                  <div className="text-[11px] text-amber-700">Model unavailable: {message.llm_error}</div>
                )}
                {message.hits && message.hits.length > 0 && (
                  <div className="space-y-1.5">
                    <div className="text-[11px] font-medium text-slate-500">Cited notes</div>
                    {message.hits.map((hit) => (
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
            )
          )}
          {loading && <div className="text-xs text-slate-500">Thinking…</div>}
        </div>
      )}

      {error && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
          {error}
        </div>
      )}

      <form onSubmit={handleSubmit} className="flex flex-wrap items-center gap-2">
        <div className="relative min-w-[240px] flex-1">
          <Sparkles className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-indigo-500" />
          <input
            type="text"
            value={query}
            onChange={(e) => onQueryChange(e.target.value)}
            placeholder={
              started
                ? "Ask a follow-up, e.g. which of those is fastest?"
                : "Ask a question across your notes, e.g. which Python packaging tools did I save?"
            }
            className="w-full rounded-lg border border-slate-200 bg-white py-1.5 pl-8 pr-3 text-xs focus:border-slate-400 focus:outline-none"
          />
        </div>
        <button
          type="submit"
          disabled={loading || !query.trim()}
          className="rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          {loading ? "Searching…" : started ? "Send" : "Ask"}
        </button>
      </form>
    </div>
  );
}
