import { FormEvent, useEffect, useRef, useState } from "react";
import { CheckCircle2, ChevronDown, ChevronRight, Cpu, Loader2, Sparkles } from "lucide-react";
import { AskSearchHit, AskTraceStep, ObsidianVault } from "../api/client";
import { MarkdownBody } from "./MarkdownBody";

export interface AskChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  hits?: AskSearchHit[];
  mode?: "llm" | "retrieval";
  model?: string | null;
  trace?: AskTraceStep[];
  statusText?: string | null;
  streaming?: boolean;
  llm_error?: string | null;
  vault_name?: string | null;
}

interface Props {
  query: string;
  onQueryChange: (q: string) => void;
  vaults: ObsidianVault[];
  vaultId: string;
  onVaultIdChange: (id: string) => void;
  askModel?: string | null;
  loading: boolean;
  messages: AskChatMessage[];
  error: string | null;
  onAsk: () => void;
  onNewChat: () => void;
  onOpenItem: (itemId: string) => void;
}

const PROTECTED_MD_RE = /(```[\s\S]*?```|`[^`\n]+`|\[[^\]]+\]\([^)]+\)|https?:\/\/\S+)/g;

function escapeRegExp(str: string): string {
  return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function linkifyItemMentions(content: string, hits?: AskSearchHit[]): string {
  if (!content || !hits || hits.length === 0) return content;
  const alreadyLinkedIds = new Set<string>();
  for (const match of content.matchAll(/#item-([A-Za-z0-9_-]+)/g)) {
    alreadyLinkedIds.add(match[1]);
  }

  const candidates = hits
    .filter(
      (h) =>
        h.id &&
        !alreadyLinkedIds.has(h.id) &&
        h.title &&
        h.title.trim().length >= 2
    )
    .sort((a, b) => b.title.length - a.title.length);
  if (candidates.length === 0) return content;

  const byLowerTitle = new Map<string, string>();
  const patterns: string[] = [];
  for (const hit of candidates) {
    const trimmed = hit.title.trim();
    const key = trimmed.toLowerCase();
    if (byLowerTitle.has(key)) continue;
    byLowerTitle.set(key, hit.id);
    const escaped = escapeRegExp(trimmed);
    const lead = /^[A-Za-z0-9]/.test(trimmed) ? "(?<![A-Za-z0-9])" : "";
    const trail = /[A-Za-z0-9]$/.test(trimmed) ? "(?![A-Za-z0-9])" : "";
    patterns.push(`${lead}${escaped}${trail}`);
  }
  if (patterns.length === 0) return content;

  const titleRegex = new RegExp(patterns.join("|"), "gi");
  const linkedThisPass = new Set<string>();
  const segments = content.split(PROTECTED_MD_RE);
  return segments
    .map((segment, index) => {
      if (index % 2 === 1) return segment;
      return segment.replace(titleRegex, (match) => {
        const id = byLowerTitle.get(match.toLowerCase());
        if (!id || linkedThisPass.has(id)) return match;
        linkedThisPass.add(id);
        return `[${match}](#item-${id})`;
      });
    })
    .join("");
}

function SearchTraceBlock({
  trace,
  statusText,
  streaming,
}: {
  trace: AskTraceStep[];
  statusText?: string | null;
  streaming?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);

  if (streaming) {
    return (
      <div className="rounded-lg border border-indigo-100 bg-indigo-50/50 px-3 py-2 text-xs text-slate-700">
        {trace.length > 0 && (
          <ul className="space-y-1">
            {trace.map((step) => (
              <li key={step.step} className="flex items-start gap-1.5 text-[11px] text-slate-600">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                <span className="min-w-0">
                  <span className="font-medium text-slate-800">{step.label}</span>
                  {step.count != null && (
                    <span className="ml-1 text-slate-500">({step.count})</span>
                  )}
                  {step.detail && (
                    <span className="ml-1 text-slate-500">· {step.detail}</span>
                  )}
                </span>
              </li>
            ))}
          </ul>
        )}
        {statusText && (
          <div
            className={`flex items-center gap-1.5 text-[11px] font-medium text-indigo-700 ${
              trace.length > 0 ? "mt-1.5" : ""
            }`}
          >
            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin" />
            <span>{statusText}</span>
          </div>
        )}
      </div>
    );
  }

  if (trace.length === 0) return null;

  return (
    <div className="rounded-lg border border-slate-100 bg-slate-50/70 px-2.5 py-1.5">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="flex w-full items-center gap-1 text-left text-[11px] font-medium text-slate-500 hover:text-slate-800"
      >
        {expanded ? (
          <ChevronDown className="h-3.5 w-3.5 shrink-0" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5 shrink-0" />
        )}
        <span>
          Searched in {trace.length} {trace.length === 1 ? "step" : "steps"}
        </span>
      </button>
      {expanded && (
        <ul className="mt-1.5 space-y-1 border-t border-slate-200/70 pt-1.5">
          {trace.map((step) => (
            <li key={step.step} className="flex items-start gap-1.5 text-[11px] text-slate-600">
              <CheckCircle2 className="mt-0.5 h-3 w-3 shrink-0 text-emerald-600" />
              <span className="min-w-0">
                <span className="font-medium text-slate-700">{step.label}</span>
                {step.count != null && (
                  <span className="ml-1 text-slate-500">({step.count})</span>
                )}
                {step.detail && <span className="ml-1 text-slate-500">· {step.detail}</span>}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function CitedNotesBlock({
  hits,
  onOpenItem,
}: {
  hits: AskSearchHit[];
  onOpenItem: (itemId: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);

  if (hits.length === 0) return null;

  return (
    <div className="rounded-lg border border-slate-100 bg-slate-50/70 px-2.5 py-1.5">
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="flex w-full items-center gap-1 text-left text-[11px] font-medium text-slate-500 hover:text-slate-800"
      >
        {expanded ? (
          <ChevronDown className="h-3.5 w-3.5 shrink-0" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5 shrink-0" />
        )}
        <span>Cited notes ({hits.length})</span>
      </button>
      {expanded && (
        <div className="mt-1.5 space-y-1.5 border-t border-slate-200/70 pt-1.5">
          {hits.map((hit) => (
            <button
              key={hit.id}
              type="button"
              onClick={() => onOpenItem(hit.id)}
              className="block w-full rounded-lg border border-slate-200/70 bg-white px-3 py-2 text-left hover:bg-slate-50"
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
  );
}

export function AskSearchPanel({
  query,
  onQueryChange,
  vaults,
  vaultId,
  onVaultIdChange,
  askModel,
  loading,
  messages,
  error,
  onAsk,
  onNewChat,
  onOpenItem,
}: Props) {
  const threadRef = useRef<HTMLDivElement>(null);
  const started = messages.length > 0;
  const hasStreamingMessage = messages.some((m) => m.streaming);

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
        <div className="flex flex-wrap items-center gap-2">
          {askModel && (
            <span
              title="Active AI model for Ask search"
              className="inline-flex items-center gap-1 rounded-md border border-slate-200 bg-slate-50 px-2 py-1 text-[11px] font-medium text-slate-600"
            >
              <Cpu className="h-3 w-3 text-slate-400" />
              <span>Model: {askModel}</span>
            </span>
          )}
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
                <div className="flex flex-wrap items-center gap-1.5 text-[11px] font-medium uppercase tracking-wide text-slate-400">
                  <span>
                    {message.mode === "retrieval"
                      ? "Retrieved notes"
                      : message.streaming
                      ? "Searching…"
                      : "Answer"}
                    {message.vault_name ? ` · ${message.vault_name}` : ""}
                  </span>
                  {message.model && (
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-normal normal-case tracking-normal text-slate-500">
                      {message.model}
                    </span>
                  )}
                </div>

                {((message.trace && message.trace.length > 0) ||
                  (message.streaming && message.statusText)) && (
                  <SearchTraceBlock
                    trace={message.trace || []}
                    statusText={message.statusText}
                    streaming={message.streaming}
                  />
                )}

                {message.content && (
                  <MarkdownBody
                    content={linkifyItemMentions(message.content, message.hits)}
                    onOpenItem={onOpenItem}
                  />
                )}

                {message.llm_error && (
                  <div className="text-[11px] text-amber-700">
                    Model unavailable: {message.llm_error}
                  </div>
                )}

                {!message.streaming && message.hits && message.hits.length > 0 && (
                  <CitedNotesBlock hits={message.hits} onOpenItem={onOpenItem} />
                )}
              </div>
            )
          )}
          {loading && !hasStreamingMessage && (
            <div className="text-xs text-slate-500">Thinking…</div>
          )}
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
