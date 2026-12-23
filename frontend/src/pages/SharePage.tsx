import { FormEvent, useEffect, useMemo, useRef, useState } from "react";
import { BookOpen, CheckCircle2 } from "lucide-react";
import { api } from "../api/client";
import { extractUrlsFromInput } from "../components/QuickCaptureBar";
import { urlsFromShareParams } from "../shareTarget";

type ShareStatus = "idle" | "saving" | "done" | "error";

export function SharePage() {
  const sharedUrls = useMemo(() => urlsFromShareParams(window.location.search), []);
  const [manual, setManual] = useState("");
  const [status, setStatus] = useState<ShareStatus>(sharedUrls.length ? "saving" : "idle");
  const [message, setMessage] = useState<string | null>(null);
  const [saved, setSaved] = useState<string[]>([]);
  const started = useRef(false);

  async function capture(urls: string[]) {
    if (!urls.length) {
      setStatus("error");
      setMessage("No link found. Paste a URL and try again.");
      return;
    }
    setStatus("saving");
    setMessage(null);
    try {
      if (urls.length === 1) {
        const result = await api.ingestUrl({ url: urls[0] });
        setSaved(urls);
        setStatus("done");
        setMessage(result.duplicate ? "Already in your library." : "Queued for extraction.");
        return;
      }
      const result = await api.ingestBatch(urls);
      setSaved(urls);
      setStatus("done");
      setMessage(
        `Queued ${result.enqueued_count} link${result.enqueued_count === 1 ? "" : "s"}` +
          (result.duplicate_count ? `, skipped ${result.duplicate_count} already saved` : "") +
          "."
      );
    } catch (err) {
      setStatus("error");
      setMessage(err instanceof Error ? err.message : "Could not save the shared link.");
    }
  }

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    if (sharedUrls.length) {
      void capture(sharedUrls);
    }
    // Shared links are captured once when the page opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function handleManualSubmit(event: FormEvent) {
    event.preventDefault();
    void capture(extractUrlsFromInput(manual));
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
        <div className="mb-4 flex items-center gap-2">
          <BookOpen className="h-5 w-5 text-slate-900" />
          <h1 className="text-lg font-semibold tracking-tight text-slate-900">Save to LifeOrganizer</h1>
        </div>

        {status === "saving" && <p className="text-sm text-slate-600">Saving shared link…</p>}

        {status === "done" && (
          <div className="space-y-3">
            <div className="flex items-start gap-2 text-sm text-emerald-700">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
              <p>{message}</p>
            </div>
            <ul className="space-y-1 text-xs text-slate-600">
              {saved.map((url) => (
                <li key={url} className="break-all">
                  {url}
                </li>
              ))}
            </ul>
          </div>
        )}

        {status === "error" && message && <p className="mb-3 text-sm text-rose-600">{message}</p>}

        {(status === "idle" || status === "error") && (
          <form onSubmit={handleManualSubmit} className="space-y-3">
            <p className="text-sm text-slate-600">
              Share a link from another app, or paste one here.
            </p>
            <input
              value={manual}
              onChange={(event) => setManual(event.target.value)}
              placeholder="https://"
              className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm outline-none ring-slate-400 focus:ring-2"
            />
            <button
              type="submit"
              className="w-full rounded-lg bg-slate-900 px-3 py-2 text-sm font-medium text-white"
            >
              Save link
            </button>
          </form>
        )}

        <a
          href="/"
          className="mt-4 inline-block text-xs font-medium text-slate-600 hover:text-slate-900"
        >
          Open library
        </a>
      </div>
    </div>
  );
}
