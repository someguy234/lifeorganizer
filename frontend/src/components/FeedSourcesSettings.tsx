import { ChangeEvent, FormEvent, useEffect, useState } from "react";
import { Info, RefreshCw, Rss, Trash2, Upload } from "lucide-react";
import { api, FeedSource } from "../api/client";

function formatFeedTarget(feed: FeedSource): string {
  const cfg = feed.config || {};
  if (feed.platform === "youtube_playlist") {
    return String(cfg.playlist_url || "No playlist URL set");
  }
  if (feed.platform === "instagram_saved") {
    const val = cfg.collection_url || cfg.collection_id || cfg.collection_name;
    return val ? `Collection: ${String(val)}` : "All saved posts";
  }
  const handle = cfg.handle || cfg.actor;
  return handle ? `Handle: ${String(handle)}` : "Default handle from .env";
}

const FEED_DIRECTIONS: Record<
  FeedSource["platform"],
  {
    tooltip: string;
    summary: string;
    steps: string[];
  }
> = {
  youtube_playlist: {
    tooltip: "Paste a public or unlisted YouTube playlist URL. No API key needed.",
    summary: "No API keys or cookies needed — works with any public or unlisted YouTube playlist.",
    steps: [
      "Copy the playlist URL from YouTube (e.g. https://www.youtube.com/playlist?list=...).",
      "Paste it into the field above and click Add Feed.",
    ],
  },
  bluesky_likes: {
    tooltip: "Requires LIFEORG_BLUESKY_HANDLE and LIFEORG_BLUESKY_APP_PASSWORD in .env.",
    summary: "Requires a Bluesky App Password in .env.",
    steps: [
      "In Bluesky, go to Settings → Privacy and Security → App Passwords and create a new app password.",
      "Set LIFEORG_BLUESKY_HANDLE and LIFEORG_BLUESKY_APP_PASSWORD in your .env file, then restart lifeorg serve.",
      "Enter your Bluesky handle (e.g. you.bsky.social) above and click Add Feed.",
    ],
  },
  bluesky_bookmarks: {
    tooltip: "Requires LIFEORG_BLUESKY_HANDLE and LIFEORG_BLUESKY_APP_PASSWORD in .env.",
    summary: "Requires a Bluesky App Password in .env.",
    steps: [
      "In Bluesky, go to Settings → Privacy and Security → App Passwords and create a new app password.",
      "Set LIFEORG_BLUESKY_HANDLE and LIFEORG_BLUESKY_APP_PASSWORD in your .env file, then restart lifeorg serve.",
      "Enter your Bluesky handle (e.g. you.bsky.social) above and click Add Feed.",
    ],
  },
  instagram_saved: {
    tooltip:
      "Requires LIFEORG_INSTAGRAM_COOKIES_FILE (Netscape cookies.txt exported from a logged-in browser).",
    summary: "Requires your logged-in Instagram session cookies (Netscape cookies.txt).",
    steps: [
      "Log into instagram.com in your browser.",
      'Export cookies in Netscape format (e.g. with the "Get cookies.txt LOCALLY" browser extension) and save the file locally (e.g. data/ig_cookies.txt — keep it out of git).',
      "Set LIFEORG_INSTAGRAM_COOKIES_FILE=data/ig_cookies.txt in your .env file and restart lifeorg serve.",
      "Open your Saved Collection in the browser and paste its URL above (e.g. https://www.instagram.com/<you>/saved/<name>/<id>/), or leave blank to poll all Saved posts.",
      "If a poll fails with an expired-session error, re-export cookies.txt and click Poll Now.",
    ],
  },
};

interface Props {
  onEnqueued: () => void;
}

export function FeedSourcesSettings({ onEnqueued }: Props) {
  const [feeds, setFeeds] = useState<FeedSource[]>([]);
  const [name, setName] = useState("");
  const [platform, setPlatform] = useState<FeedSource["platform"]>("youtube_playlist");
  const [sourceVal, setSourceVal] = useState("");
  const [status, setStatus] = useState<string | null>(null);
  const [pollingId, setPollingId] = useState<string | null>(null);
  const [showDirections, setShowDirections] = useState(true);

  const directions = FEED_DIRECTIONS[platform];

  useEffect(() => {
    api.listFeeds().then(setFeeds).catch(() => {});
  }, []);

  async function handleAdd(e: FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    if (platform !== "instagram_saved" && !sourceVal.trim()) return;
    const config =
      platform === "youtube_playlist"
        ? { playlist_url: sourceVal.trim() }
        : platform === "instagram_saved"
          ? sourceVal.trim()
            ? { collection_name: sourceVal.trim() }
            : {}
          : { handle: sourceVal.trim() };
    await api.createFeed({ name: name.trim(), platform, config });
    setName("");
    setSourceVal("");
    setStatus("Feed source registered.");
    api.listFeeds().then(setFeeds);
  }

  async function handlePoll(id: string) {
    setPollingId(id);
    setStatus(null);
    try {
      const res = await api.pollFeed(id);
      setStatus(
        `Polled feed: discovered ${res.discovered}, enqueued ${res.enqueued}, duplicates ${res.duplicates}.`
      );
      onEnqueued();
    } catch (err) {
      setStatus(`Poll failed: ${err instanceof Error ? err.message : String(err)}`);
    } finally {
      setPollingId(null);
      api.listFeeds().then(setFeeds).catch(() => {});
    }
  }

  async function handleDelete(feed: FeedSource) {
    try {
      await api.deleteFeed(feed.id);
      setFeeds((prev) => prev.filter((f) => f.id !== feed.id));
      setStatus(`Deleted feed "${feed.name}".`);
    } catch (err) {
      setStatus(`Delete failed: ${err instanceof Error ? err.message : String(err)}`);
    }
  }

  async function handleFileUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const res = await api.importBookmarkFile(file);
    setStatus(
      `Imported ${file.name}: discovered ${res.discovered} URLs, enqueued ${res.enqueued_count}, duplicates ${res.duplicate_count}.`
    );
    onEnqueued();
  }

  return (
    <div className="space-y-5">
      <div>
        <h2 className="text-lg font-semibold text-slate-900">Automated Feed Sync & Bookmark Import</h2>
        <p className="text-xs text-slate-500">
          Periodically poll YouTube playlists / Bluesky likes, or bulk-import bookmark exports (JSON, CSV, HTML, TXT).
        </p>
      </div>

      {status && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-800">
          {status}
        </div>
      )}

      <div className="rounded-xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold text-slate-900">Bulk Import Bookmark Export</h3>
            <p className="text-xs text-slate-500">
              Supports X/Instagram JSON exports, browser HTML bookmarks, CSV, or plain URL lists.
            </p>
          </div>
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white hover:bg-slate-800">
            <Upload className="h-3.5 w-3.5" /> Upload File
            <input type="file" onChange={handleFileUpload} className="hidden" />
          </label>
        </div>
      </div>

      <form
        onSubmit={handleAdd}
        className="space-y-3 rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
      >
        <div className="grid grid-cols-1 gap-2 md:grid-cols-4">
          <input
            type="text"
            placeholder="Feed name..."
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          />
          <select
            value={platform}
            onChange={(e) => {
              setPlatform(e.target.value as FeedSource["platform"]);
              setShowDirections(true);
            }}
            title={directions.tooltip}
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          >
            <option value="youtube_playlist">YouTube Playlist</option>
            <option value="bluesky_likes">Bluesky Likes</option>
            <option value="bluesky_bookmarks">Bluesky Bookmarks</option>
            <option value="instagram_saved">Instagram Saved Collection</option>
          </select>
          <input
            type="text"
            placeholder={
              platform === "youtube_playlist"
                ? "Playlist URL..."
                : platform === "instagram_saved"
                  ? "Collection URL or ID (blank = all saved)..."
                  : "Bluesky handle..."
            }
            title={directions.tooltip}
            value={sourceVal}
            onChange={(e) => setSourceVal(e.target.value)}
            className="rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs"
          />
          <button
            type="submit"
            className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-medium text-white"
          >
            <Rss className="h-3.5 w-3.5" /> Add Feed
          </button>
        </div>

        <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 font-medium text-slate-800" title={directions.tooltip}>
              <Info className="h-3.5 w-3.5 shrink-0 text-slate-500" />
              {directions.summary}
            </span>
            <button
              type="button"
              onClick={() => setShowDirections((v) => !v)}
              className="shrink-0 text-[11px] font-medium text-slate-500 hover:text-slate-800"
            >
              {showDirections ? "Hide steps" : "Show steps"}
            </button>
          </div>
          {showDirections && (
            <ol className="mt-1.5 list-decimal space-y-1 pl-5 text-[11px] leading-relaxed text-slate-600">
              {directions.steps.map((step, idx) => (
                <li key={idx}>{step}</li>
              ))}
            </ol>
          )}
        </div>
      </form>

      <div className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white shadow-sm">
        {feeds.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-500">No feed sources configured yet.</div>
        ) : (
          feeds.map((f) => (
            <div key={f.id} className="flex items-start justify-between gap-3 p-3.5 text-xs">
              <div className="min-w-0 space-y-0.5">
                <div className="flex items-center gap-2">
                  <span className="font-semibold text-slate-900">{f.name}</span>
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[10px] text-slate-600">
                    {f.platform}
                  </span>
                </div>
                <div className="truncate font-mono text-[11px] text-slate-600">
                  {formatFeedTarget(f)}
                </div>
                <div className="text-slate-500">
                  Every {f.poll_interval_minutes}m • Last polled: {f.last_polled_at || "Never"}
                </div>
                {f.last_error && <div className="text-rose-600">{f.last_error}</div>}
              </div>
              <div className="flex shrink-0 items-center gap-1.5">
                <button
                  type="button"
                  disabled={pollingId === f.id}
                  onClick={() => handlePoll(f.id)}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2.5 py-1 font-medium text-slate-700 hover:bg-slate-50 disabled:cursor-wait disabled:opacity-60"
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${pollingId === f.id ? "animate-spin" : ""}`} />{" "}
                  {pollingId === f.id ? "Polling…" : "Poll Now"}
                </button>
                <button
                  type="button"
                  onClick={() => handleDelete(f)}
                  title="Delete feed source"
                  className="inline-flex items-center gap-1 rounded-lg border border-rose-200 px-2 py-1 font-medium text-rose-600 hover:bg-rose-50"
                >
                  <Trash2 className="h-3.5 w-3.5" /> Delete
                </button>
              </div>
            </div>
          ))
        )}
      </div>
    </div>
  );
}
