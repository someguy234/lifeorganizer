"""Instagram Reels & posts adapter via yt-dlp with optional cookies and audio extraction."""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime
from urllib.parse import urlparse

from lifeorganizer.adapters.base import (
    FetchConfig,
    FetchedComment,
    FetchedSourcePayload,
    FetchError,
    Platform,
)

_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
_IG_SHORTCODE_RE = re.compile(r"^/(?:reel|reels|p|tv)/([A-Za-z0-9_-]+)")


def _fetch_ig_ytdlp_sync(canonical_url: str, config: FetchConfig, *, download_audio: bool) -> dict:
    import yt_dlp

    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": not download_audio,
    }
    if config.instagram_cookies_file and config.instagram_cookies_file.is_file():
        opts["cookiefile"] = str(config.instagram_cookies_file)
    if config.fetch_comments:
        opts["getcomments"] = True
    if download_audio:
        audio_dir = config.cache_dir / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        opts["format"] = "bestaudio/best"
        opts["outtmpl"] = str(audio_dir / "ig_%(id)s.%(ext)s")

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(canonical_url, download=download_audio)
            if download_audio and info:
                info["_downloaded_audio_path"] = ydl.prepare_filename(info)
            return info or {}
    except Exception as exc:
        msg = str(exc).lower()
        if any(k in msg for k in ("login required", "cookies", "authentication", "sign in")):
            raise FetchError(
                "auth_required",
                f"Instagram requires authenticated session cookies: {exc}",
            ) from exc
        if "404" in msg or "not found" in msg or "unavailable" in msg:
            raise FetchError("not_found", str(exc)) from exc
        if "429" in msg or "rate" in msg:
            raise FetchError("rate_limited", str(exc)) from exc
        raise FetchError("network_error", str(exc)) from exc


class InstagramAdapter:
    platform = Platform.INSTAGRAM

    def can_handle(self, url: str) -> bool:
        host = (urlparse(url.strip()).hostname or "").lower()
        return host in ("instagram.com", "www.instagram.com", "instagr.am")

    def canonicalize_url(self, url: str) -> str:
        parsed = urlparse(url.strip())
        m = _IG_SHORTCODE_RE.match(parsed.path)
        if m:
            kind = "reel" if parsed.path.startswith(("/reel/", "/reels/")) else "p"
            return f"https://www.instagram.com/{kind}/{m.group(1)}/"
        return f"https://www.instagram.com{parsed.path.rstrip('/')}/"

    async def fetch(self, canonical_url: str, *, config: FetchConfig) -> FetchedSourcePayload:
        download_audio = config.transcribe_audio != "never"
        warnings: list[str] = []

        info = await asyncio.to_thread(
            _fetch_ig_ytdlp_sync, canonical_url, config, download_audio=download_audio
        )
        caption = info.get("description") or info.get("title") or ""
        raw_comments = info.get("comments") or []
        uploader_tokens = {
            str(v).strip().lstrip("@").lower()
            for v in (
                info.get("uploader_id"),
                info.get("uploader"),
                info.get("channel"),
                info.get("channel_id"),
            )
            if v
        }
        comments: list[FetchedComment] = []
        for idx, c in enumerate(raw_comments[: config.max_comments]):
            c_text = (c.get("text") or "").strip()
            if c_text:
                c_author_tokens = {
                    str(v).strip().lstrip("@").lower()
                    for v in (c.get("author"), c.get("author_id"))
                    if v
                }
                is_author = bool(
                    c.get("author_is_uploader")
                    or (uploader_tokens and (uploader_tokens & c_author_tokens))
                )
                comments.append(
                    FetchedComment(
                        author=c.get("author"),
                        text=c_text,
                        likes=c.get("like_count"),
                        is_pinned=bool(c.get("is_pinned")),
                        is_author_reply=is_author,
                        position=idx,
                    )
                )
        if config.fetch_comments and not comments:
            warnings.append("comments_unavailable")

        explicit_urls = list(dict.fromkeys(_URL_RE.findall(caption)))
        for c in comments:
            for u in _URL_RE.findall(c.text):
                if u not in explicit_urls:
                    explicit_urls.append(u)

        published_at = None
        if info.get("timestamp"):
            published_at = datetime.fromtimestamp(float(info["timestamp"]), tz=UTC)

        m = _IG_SHORTCODE_RE.match(urlparse(canonical_url).path)
        audio_path = info.get("_downloaded_audio_path") if download_audio else None
        return FetchedSourcePayload(
            canonical_url=canonical_url,
            platform=self.platform,
            external_id=(m.group(1) if m else None) or info.get("id"),
            author_handle=info.get("uploader_id") or info.get("channel"),
            author_name=info.get("uploader"),
            title=info.get("title") or (caption[:100] if caption else None),
            caption_text=caption or None,
            thumbnail_url=info.get("thumbnail"),
            duration_seconds=info.get("duration"),
            published_at=published_at,
            comments=comments,
            explicit_urls=explicit_urls,
            needs_audio_transcription=bool(download_audio and audio_path),
            audio_temp_path=audio_path,
            warnings=warnings,
            source_method="yt_dlp",
        )
