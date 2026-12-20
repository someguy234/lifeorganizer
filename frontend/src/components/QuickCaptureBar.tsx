import { ClipboardEvent, FormEvent, KeyboardEvent, useMemo, useState } from "react";
import { Plus, Sparkles, ChevronDown, ChevronUp } from "lucide-react";
import { api, Collection } from "../api/client";

interface Props {
  collections: Collection[];
  onCaptured: () => void;
}

const PLAIN_URL_RE = /https?:\/\/[^\s<>"'`)\]]+/gi;
const HREF_ATTR_RE = /href\s*=\s*(?:"([^"]+)"|'([^']+)'|([^\s>]+))/gi;

function cleanCandidateUrl(raw: string): string | null {
  const decoded = raw
    .trim()
    .replace(/&amp;/gi, "&")
    .replace(/[.,;:!?)}\]>'"]+$/g, "");
  if (!/^https?:\/\//i.test(decoded)) return null;
  try {
    const parsed = new URL(decoded);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
    return parsed.href;
  } catch {
    return null;
  }
}

export function extractUrlsFromHtml(html: string): string[] {
  const found: string[] = [];
  const seen = new Set<string>();

  const push = (raw: string | null | undefined) => {
    if (!raw) return;
    const cleaned = cleanCandidateUrl(raw);
    if (cleaned && !seen.has(cleaned)) {
      seen.add(cleaned);
      found.push(cleaned);
    }
  };

  if (typeof DOMParser !== "undefined" && html.includes("<")) {
    try {
      const doc = new DOMParser().parseFromString(html, "text/html");
      doc.querySelectorAll("a[href]").forEach((el) => {
        push(el.getAttribute("href"));
      });
    } catch {
      // fall through to regex parser
    }
  }

  let m: RegExpExecArray | null;
  HREF_ATTR_RE.lastIndex = 0;
  while ((m = HREF_ATTR_RE.exec(html)) !== null) {
    push(m[1] || m[2] || m[3]);
  }

  return found;
}

export function extractUrlsFromInput(raw: string): string[] {
  const found: string[] = [];
  const seen = new Set<string>();

  const push = (url: string) => {
    if (!seen.has(url)) {
      seen.add(url);
      found.push(url);
    }
  };

  if (raw.includes("<") && /href\s*=/i.test(raw)) {
    for (const u of extractUrlsFromHtml(raw)) {
      push(u);
    }
  }

  // Strip HTML tags before plain-URL scan so attribute markup doesn't bleed into URLs
  const stripped = raw.includes("<") ? raw.replace(/<[^>]+>/g, " ") : raw;
  PLAIN_URL_RE.lastIndex = 0;
  let m: RegExpExecArray | null;
  while ((m = PLAIN_URL_RE.exec(stripped)) !== null) {
    const cleaned = cleanCandidateUrl(m[0]);
    if (cleaned) push(cleaned);
  }

  return found;
}

export function QuickCaptureBar({ collections, onCaptured }: Props) {
  const [rawInput, setRawInput] = useState("");
  const [hint, setHint] = useState("");
  const [collectionId, setCollectionId] = useState("");
  const [backend, setBackend] = useState("default");
  const [manualText, setManualText] = useState("");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const detectedUrls = useMemo(() => extractUrlsFromInput(rawInput), [rawInput]);
  const lineCount = rawInput.split("\n").length;
  const textareaRows = Math.min(Math.max(lineCount, rawInput.length > 140 ? 3 : 1), 8);

  function handlePaste(e: ClipboardEvent<HTMLTextAreaElement>) {
    const htmlData = e.clipboardData?.getData("text/html") || "";
    const plainData = e.clipboardData?.getData("text/plain") || "";

    const htmlUrls = htmlData ? extractUrlsFromHtml(htmlData) : [];
    const plainUrls = plainData ? extractUrlsFromInput(plainData) : [];

    // Merge HTML <a href> links with any plain-text links when pasting rich HTML or raw <a> snippets
    const isRichOrRawHtml = htmlUrls.length > 0 || (plainData.includes("<") && /href\s*=/i.test(plainData));
    if (!isRichOrRawHtml) return;

    const merged = Array.from(new Set([...htmlUrls, ...plainUrls]));
    if (merged.length === 0) return;

    e.preventDefault();
    const existing = rawInput.trim();
    const nextValue = existing ? `${existing}\n${merged.join("\n")}` : merged.join("\n");
    setRawInput(nextValue);
    setFeedback(
      `Extracted ${merged.length} ${merged.length === 1 ? "link" : "links"} from pasted HTML.`
    );
  }

  function handleKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === "Enter" && !e.shiftKey && lineCount <= 1) {
      e.preventDefault();
      submitUrls();
    }
  }

  async function submitUrls() {
    const urls = extractUrlsFromInput(rawInput);
    if (urls.length === 0) {
      setFeedback(
        "Paste one or more valid http(s) URLs or HTML links (<a href=...>) from X, Bluesky, Instagram, YouTube, or the web."
      );
      return;
    }

    setSubmitting(true);
    setFeedback(null);
    try {
      if (urls.length === 1) {
        const res = await api.ingestUrl({
          url: urls[0],
          user_hint: hint.trim() || undefined,
          suggested_collection_id: collectionId || undefined,
          extractor_backend: backend,
          manual_text: manualText.trim() || undefined,
        });
        setFeedback(
          res.duplicate
            ? "Already captured — duplicate detected."
            : "Queued for background extraction!"
        );
      } else {
        const res = await api.ingestBatch(
          urls,
          collectionId || undefined,
          backend
        );
        setFeedback(
          `Batch queued: ${res.enqueued_count} new, ${res.duplicate_count} duplicates, ${res.invalid_count} invalid.`
        );
      }
      setRawInput("");
      setHint("");
      setManualText("");
      onCaptured();
    } catch (err) {
      setFeedback(`Error: ${(err as Error).message}`);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    await submitUrls();
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="rounded-xl border border-slate-200 bg-white p-3 shadow-sm"
    >
      <div className="flex flex-wrap items-start gap-2">
        <div className="relative flex-1 min-w-[240px]">
          <Sparkles className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <textarea
            rows={textareaRows}
            aria-label="Capture URL"
            placeholder="Paste URL(s), rich copied links, or raw HTML (<a href=...>)..."
            value={rawInput}
            onChange={(e) => setRawInput(e.target.value)}
            onPaste={handlePaste}
            onKeyDown={handleKeyDown}
            className="w-full resize-y rounded-lg border border-slate-200 py-2 pl-9 pr-3 text-sm leading-5 focus:border-slate-400 focus:outline-none"
          />
          {detectedUrls.length > 1 && (
            <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500">
              <span>{detectedUrls.length} links detected</span>
              <button
                type="button"
                onClick={() => setRawInput("")}
                className="text-slate-400 hover:text-slate-700"
              >
                Clear
              </button>
            </div>
          )}
        </div>
        <button
          type="button"
          onClick={() => setShowAdvanced((v) => !v)}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-2 text-xs font-medium text-slate-600 hover:bg-slate-50"
        >
          Options
          {showAdvanced ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
        </button>
        <button
          type="submit"
          disabled={submitting}
          className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
        >
          <Plus className="h-4 w-4" />
          {submitting
            ? "Queuing..."
            : detectedUrls.length > 1
            ? `Capture ${detectedUrls.length}`
            : "Capture"}
        </button>
      </div>

      {showAdvanced && (
        <div className="mt-3 grid grid-cols-1 gap-2 border-t border-slate-100 pt-3 md:grid-cols-3">
          <select
            value={collectionId}
            onChange={(e) => setCollectionId(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          >
            <option value="">Auto-categorize (AI decides)</option>
            {collections.map((c) => (
              <option key={c.id} value={c.id}>
                {c.icon ? `${c.icon} ` : ""}
                {c.name}
              </option>
            ))}
          </select>
          <select
            value={backend}
            onChange={(e) => setBackend(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          >
            <option value="default">AI Backend: Default</option>
            <option value="pydantic_ai">pydantic-ai Tool Agent</option>
            <option value="cli_agent">Local CLI Agent (claude -p)</option>
          </select>
          <input
            type="text"
            placeholder="Optional hint (e.g. 'focus on library #3')"
            value={hint}
            onChange={(e) => setHint(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          />
          <textarea
            rows={2}
            placeholder="Optional pasted post text / transcript fallback for login-walled posts..."
            value={manualText}
            onChange={(e) => setManualText(e.target.value)}
            className="md:col-span-3 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          />
        </div>
      )}

      {feedback && <p className="mt-2 text-xs text-slate-600">{feedback}</p>}
    </form>
  );
}
