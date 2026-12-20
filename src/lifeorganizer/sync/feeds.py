"""Automated feed sync connectors (YouTube playlists, Bluesky likes/bookmarks) & bookmark file import."""

from __future__ import annotations

import asyncio
import csv
import http.cookiejar
import io
import json
import re
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from lifeorganizer.config import Settings
from lifeorganizer.db.models import FeedSource, SourcePost, utcnow
from lifeorganizer.pipeline.queue import JobQueue

_URL_RE = re.compile(r"https?://[^\s<>\"',)\]]+")
_IG_WEB_APP_ID = "936619743392459"
_IG_ASBD_ID = "129477"
_IG_COLLECTION_URL_RE = re.compile(r"/saved/[^/]+/(\d+)/?")
_IG_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


def _extract_ig_collection_id(raw: str) -> str:
    """Extract numeric Instagram collection ID from a Saved Collection URL or raw numeric string."""
    val = raw.strip()
    if not val:
        return ""
    if val.isdigit():
        return val
    m = _IG_COLLECTION_URL_RE.search(val)
    if m:
        return m.group(1)
    return ""


class InstagramSessionExpiredError(RuntimeError):
    """Raised when Instagram cookies are missing, expired, or require re-authentication."""


def _load_instagram_cookies(cookies_file: Path | None) -> dict[str, str]:
    if not cookies_file or not cookies_file.is_file():
        raise InstagramSessionExpiredError(
            "Instagram cookies file not found. Export cookies.txt from a logged-in browser "
            "and set LIFEORG_INSTAGRAM_COOKIES_FILE."
        )
    jar = http.cookiejar.MozillaCookieJar()
    try:
        jar.load(str(cookies_file), ignore_discard=True, ignore_expires=True)
    except Exception as exc:
        raise InstagramSessionExpiredError(
            f"Could not parse Instagram cookies file ({cookies_file}): {exc}"
        ) from exc

    cookies: dict[str, str] = {}
    for cookie in jar:
        if "instagram.com" in (cookie.domain or "").lower():
            cookies[cookie.name] = cookie.value

    if not cookies.get("sessionid"):
        raise InstagramSessionExpiredError(
            "Instagram cookies file is missing 'sessionid'. Re-export cookies.txt while logged in."
        )
    return cookies


def _check_ig_response_auth(resp: httpx.Response) -> dict[str, Any]:
    if resp.status_code in (401, 403):
        raise InstagramSessionExpiredError(
            "Instagram session expired (HTTP "
            f"{resp.status_code}) — re-export cookies.txt to LIFEORG_INSTAGRAM_COOKIES_FILE."
        )
    if "/accounts/login" in str(resp.url):
        raise InstagramSessionExpiredError(
            "Instagram redirected to login — session expired. Re-export cookies.txt to LIFEORG_INSTAGRAM_COOKIES_FILE."
        )
    content_type = (resp.headers.get("content-type") or "").lower()
    if "json" not in content_type:
        raise InstagramSessionExpiredError(
            "Instagram returned a non-JSON response (likely login/checkpoint page) — "
            "re-export cookies.txt to LIFEORG_INSTAGRAM_COOKIES_FILE."
        )
    resp.raise_for_status()
    data = resp.json()
    msg = str(data.get("message") or "").lower()
    if any(k in msg for k in ("login_required", "checkpoint_required", "challenge_required", "not logged in")):
        raise InstagramSessionExpiredError(
            f"Instagram session requires re-authentication ({data.get('message')}) — "
            "re-export cookies.txt to LIFEORG_INSTAGRAM_COOKIES_FILE."
        )
    return data


def parse_bookmark_export(content: str, *, filename: str = "") -> list[str]:
    """Extract deduplicated HTTP(S) URLs from TXT, CSV, or X/Instagram JSON bookmark exports."""
    urls: list[str] = []
    lower = filename.lower()

    if lower.endswith(".json") or content.lstrip().startswith(("[", "{")):
        try:
            data = json.loads(content)

            def _walk(obj: Any) -> None:
                if isinstance(obj, str) and obj.startswith(("http://", "https://")):
                    urls.append(obj)
                elif isinstance(obj, dict):
                    for key in ("url", "href", "link", "full_url", "canonical_url"):
                        val = obj.get(key)
                        if isinstance(val, str) and val.startswith(("http://", "https://")):
                            urls.append(val)
                    for val in obj.values():
                        if isinstance(val, (dict, list)):
                            _walk(val)
                elif isinstance(obj, list):
                    for item in obj:
                        _walk(item)

            _walk(data)
            if urls:
                return list(dict.fromkeys(urls))
        except json.JSONDecodeError:
            pass

    if lower.endswith(".csv"):
        reader = csv.reader(io.StringIO(content))
        for row in reader:
            for cell in row:
                for m in _URL_RE.findall(cell):
                    urls.append(m)
        if urls:
            return list(dict.fromkeys(urls))

    return list(dict.fromkeys(_URL_RE.findall(content)))


def _fetch_youtube_playlist_urls_sync(playlist_url: str, *, max_items: int = 50) -> list[str]:
    import yt_dlp

    opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "playlistend": max_items,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(playlist_url, download=False)
    entries = (info or {}).get("entries") or []
    urls: list[str] = []
    for entry in entries:
        vid = entry.get("id")
        url = entry.get("url")
        if url and str(url).startswith("http"):
            urls.append(str(url))
        elif vid:
            urls.append(f"https://www.youtube.com/watch?v={vid}")
    return urls


class FeedPoller:
    def __init__(
        self,
        *,
        settings: Settings,
        queue: JobQueue,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self.queue = queue
        self._transport = transport

    async def _poll_bluesky(self, feed: FeedSource, config: dict[str, Any]) -> tuple[list[str], str | None]:
        handle = config.get("handle") or self.settings.bluesky_handle
        password = self.settings.bluesky_app_password
        if not handle or not password:
            raise RuntimeError(
                "Bluesky feed sync requires LIFEORG_BLUESKY_HANDLE and LIFEORG_BLUESKY_APP_PASSWORD"
            )
        async with httpx.AsyncClient(timeout=15.0, transport=self._transport) as client:
            auth_resp = await client.post(
                "https://bsky.social/xrpc/com.atproto.server.createSession",
                json={"identifier": handle, "password": password},
            )
            auth_resp.raise_for_status()
            session_data = auth_resp.json()
            access_jwt = session_data["accessJwt"]
            did = session_data["did"]

            endpoint = (
                "app.bsky.bookmark.getBookmarks"
                if feed.platform == "bluesky_bookmarks"
                else "app.bsky.feed.getActorLikes"
            )
            params: dict[str, Any] = {"limit": 30}
            if feed.platform != "bluesky_bookmarks":
                params["actor"] = did
            if feed.cursor:
                params["cursor"] = feed.cursor

            res = await client.get(
                f"https://bsky.social/xrpc/{endpoint}",
                params=params,
                headers={"Authorization": f"Bearer {access_jwt}"},
            )
            res.raise_for_status()
            body = res.json()

        items = body.get("feed") or body.get("bookmarks") or []
        urls: list[str] = []
        for entry in items:
            post = entry.get("post") or entry.get("item") or {}
            uri = post.get("uri") or ""
            author_handle = (post.get("author") or {}).get("handle")
            if uri.startswith("at://") and author_handle:
                rkey = uri.rsplit("/", 1)[-1]
                urls.append(f"https://bsky.app/profile/{author_handle}/post/{rkey}")
        return urls, body.get("cursor")

    async def _poll_instagram_saved(
        self,
        config: dict[str, Any],
        *,
        known_urls: set[str] | None = None,
    ) -> list[str]:
        cookies_path_raw = config.get("cookies_file")
        cookies_path = Path(cookies_path_raw) if cookies_path_raw else self.settings.instagram_cookies_file
        cookies = _load_instagram_cookies(cookies_path)

        headers = {
            "User-Agent": _IG_USER_AGENT,
            "X-IG-App-ID": _IG_WEB_APP_ID,
            "X-ASBD-ID": _IG_ASBD_ID,
            "X-CSRFToken": cookies.get("csrftoken", ""),
            "X-Requested-With": "XMLHttpRequest",
            "Referer": "https://www.instagram.com/",
            "Origin": "https://www.instagram.com",
            "Accept": "*/*",
            "Sec-Fetch-Site": "same-origin",
            "Sec-Fetch-Mode": "cors",
            "Sec-Fetch-Dest": "empty",
        }

        raw_id = str(config.get("collection_id") or "").strip()
        raw_url = str(config.get("collection_url") or "").strip()
        collection_name = str(config.get("collection_name") or "").strip()
        collection_id = (
            _extract_ig_collection_id(raw_id)
            or _extract_ig_collection_id(raw_url)
            or _extract_ig_collection_id(collection_name)
        )
        max_pages = max(1, min(int(config.get("max_pages") or 10), 25))

        async with httpx.AsyncClient(
            timeout=20.0,
            follow_redirects=True,
            cookies=cookies,
            headers=headers,
            transport=self._transport,
        ) as client:
            if not collection_id and collection_name and collection_name.lower() not in ("all", "all posts"):
                list_resp = await client.get(
                    "https://www.instagram.com/api/v1/collections/list/",
                    params={
                        "collection_types": json.dumps(
                            ["ALL_MEDIA_AUTO_COLLECTION", "MEDIA", "AUDIO_AUTO_COLLECTION"]
                        )
                    },
                )
                if list_resp.status_code == 404:
                    raise ValueError(
                        "Instagram no longer lists collections by name via API. "
                        "Paste the Saved Collection URL from your browser "
                        "(e.g. https://www.instagram.com/<you>/saved/<name>/<collection_id>/) "
                        "or its numeric ID, or leave blank to poll all saved posts."
                    )
                list_data = _check_ig_response_auth(list_resp)
                collections = list_data.get("items") or []
                available: list[str] = []
                for col in collections:
                    cname = str(col.get("collection_name") or "")
                    cid = str(col.get("collection_id") or "")
                    if cname:
                        available.append(cname)
                    if cname.lower() == collection_name.lower() or cid == collection_name:
                        collection_id = cid
                        break
                if not collection_id:
                    avail_str = ", ".join(available) if available else "none found"
                    raise ValueError(
                        f"Instagram saved collection '{collection_name}' not found "
                        f"(available: {avail_str})"
                    )

            endpoint = (
                f"https://www.instagram.com/api/v1/feed/collection/{collection_id}/posts/"
                if collection_id
                else "https://www.instagram.com/api/v1/feed/saved/posts/"
            )

            urls: list[str] = []
            max_id: str | None = None
            for page_idx in range(max_pages):
                if page_idx > 0 and self._transport is None:
                    await asyncio.sleep(0.4)
                params: dict[str, Any] = {}
                if max_id:
                    params["max_id"] = max_id
                resp = await client.get(endpoint, params=params)
                data = _check_ig_response_auth(resp)
                page_urls: list[str] = []
                for entry in data.get("items") or []:
                    media = entry.get("media") if isinstance(entry, dict) else None
                    if not isinstance(media, dict):
                        media = entry if isinstance(entry, dict) else {}
                    code = media.get("code")
                    if not code:
                        continue
                    if media.get("product_type") == "clips":
                        page_urls.append(f"https://www.instagram.com/reel/{code}/")
                    else:
                        page_urls.append(f"https://www.instagram.com/p/{code}/")

                urls.extend(page_urls)
                if known_urls and page_urls and all(u in known_urls for u in page_urls):
                    break
                if not data.get("more_available") or not data.get("next_max_id"):
                    break
                max_id = str(data["next_max_id"])

        return list(dict.fromkeys(urls))

    async def poll_feed(
        self, session: Session, feed: FeedSource, *, backfill: bool = False
    ) -> dict[str, int]:
        config = json.loads(feed.config_json or "{}")
        discovered_urls: list[str] = []
        new_cursor = feed.cursor

        try:
            if feed.platform == "youtube_playlist":
                playlist_url = config.get("playlist_url")
                if not playlist_url:
                    raise ValueError("youtube_playlist feed missing config.playlist_url")
                discovered_urls = await asyncio.to_thread(
                    _fetch_youtube_playlist_urls_sync, playlist_url
                )
            elif feed.platform in ("bluesky_likes", "bluesky_bookmarks"):
                discovered_urls, new_cursor = await self._poll_bluesky(feed, config)
            elif feed.platform == "instagram_saved":
                known_urls = (
                    None
                    if backfill
                    else set(
                        session.scalars(
                            select(SourcePost.canonical_url).where(
                                SourcePost.platform == "instagram"
                            )
                        ).all()
                    )
                )
                discovered_urls = await self._poll_instagram_saved(config, known_urls=known_urls)
                new_cursor = None
            else:
                raise ValueError(f"Unsupported feed platform: {feed.platform}")

            enqueued = 0
            duplicates = 0
            for url in discovered_urls:
                _, _, is_dup = self.queue.enqueue_url(
                    session,
                    url=url,
                    suggested_collection_id=feed.default_collection_id,
                    priority=100,
                    feed_source_id=feed.id,
                )
                if is_dup:
                    duplicates += 1
                else:
                    enqueued += 1

            feed.cursor = new_cursor
            feed.last_polled_at = utcnow()
            feed.last_error = None
            session.flush()
            return {
                "discovered": len(discovered_urls),
                "enqueued": enqueued,
                "duplicates": duplicates,
            }
        except Exception as exc:
            feed.last_polled_at = utcnow()
            feed.last_error = str(exc)[:1000]
            session.flush()
            raise
