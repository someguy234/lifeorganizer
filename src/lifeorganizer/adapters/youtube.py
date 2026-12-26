"""YouTube adapter: captions with timestamps + yt-dlp metadata/comments + audio fallback."""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

from lifeorganizer.adapters.base import (
    FetchConfig,
    FetchedComment,
    FetchedSourcePayload,
    FetchError,
    Platform,
    TranscriptSegment,
)

_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
_YT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def extract_youtube_video_id(url: str) -> str | None:
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").lower()
    if host == "youtu.be":
        vid = parsed.path.strip("/").split("/")[0]
        return vid if _YT_ID_RE.match(vid) else None
    if host.endswith("youtube.com"):
        if parsed.path == "/watch":
            vid = (parse_qs(parsed.query).get("v") or [""])[0]
            return vid if _YT_ID_RE.match(vid) else None
        for prefix in ("/shorts/", "/embed/", "/live/"):
            if parsed.path.startswith(prefix):
                vid = parsed.path[len(prefix) :].split("/")[0]
                return vid if _YT_ID_RE.match(vid) else None
    return None


def _extract_urls(text: str | None) -> list[str]:
    if not text:
        return []
    return list(dict.fromkeys(_URL_RE.findall(text)))


def _parse_upload_date(raw: str | None) -> datetime | None:
    if not raw or len(raw) != 8 or not raw.isdigit():
        return None
    return datetime(int(raw[:4]), int(raw[4:6]), int(raw[6:8]), tzinfo=UTC)


def _fetch_transcript_sync(video_id: str) -> tuple[str | None, list[TranscriptSegment]]:
    try:
        from youtube_transcript_api import YouTubeTranscriptApi

        api = YouTubeTranscriptApi()
        fetched = api.fetch(video_id, languages=["en", "en-US", "en-GB"])
        segments: list[TranscriptSegment] = []
        lines: list[str] = []
        for snippet in fetched:
            text = (getattr(snippet, "text", None) or "").strip()
            start = float(getattr(snippet, "start", 0.0) or 0.0)
            duration = float(getattr(snippet, "duration", 0.0) or 0.0)
            if text:
                segments.append(
                    TranscriptSegment(start_sec=start, end_sec=start + duration, text=text)
                )
                lines.append(text)
        return ("\n".join(lines) if lines else None), segments
    except Exception:
        return None, []


def _fetch_ytdlp_sync(
    canonical_url: str, config: FetchConfig, *, download_audio: bool
) -> dict:
    import yt_dlp

    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "skip_download": not download_audio,
        "extract_flat": False,
    }
    if config.fetch_comments:
        opts["getcomments"] = True
        opts["extractor_args"] = {
            "youtube": {
                "max_comments": [str(config.max_comments), "20", "10", "5"],
                "comment_sort": ["top"],
            }
        }
    if download_audio:
        audio_dir = config.cache_dir / "audio"
        audio_dir.mkdir(parents=True, exist_ok=True)
        opts["format"] = "bestaudio/best"
        opts["outtmpl"] = str(audio_dir / "%(id)s.%(ext)s")

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(canonical_url, download=download_audio)
            if download_audio and info:
                info["_downloaded_audio_path"] = ydl.prepare_filename(info)
            return info or {}
    except Exception as exc:
        msg = str(exc).lower()
        if any(k in msg for k in ("private video", "video unavailable", "removed", "does not exist")):
            raise FetchError("not_found", str(exc)) from exc
        if "sign in to confirm" in msg or "not a bot" in msg:
            raise FetchError("platform_blocked", str(exc)) from exc
        if "429" in msg or "too many requests" in msg:
            raise FetchError("rate_limited", str(exc)) from exc
        raise FetchError("network_error", str(exc)) from exc


class YouTubeAdapter:
    platform = Platform.YOUTUBE

    def can_handle(self, url: str) -> bool:
        host = (urlparse(url.strip()).hostname or "").lower()
        return host == "youtu.be" or host == "youtube.com" or host.endswith(".youtube.com")

    def canonicalize_url(self, url: str) -> str:
        vid = extract_youtube_video_id(url)
        if vid:
            return f"https://www.youtube.com/watch?v={vid}"
        return url.strip()

    async def fetch(self, canonical_url: str, *, config: FetchConfig) -> FetchedSourcePayload:
        video_id = extract_youtube_video_id(canonical_url)
        warnings: list[str] = []

        transcript_text: str | None = None
        segments: list[TranscriptSegment] = []
        if video_id and config.transcribe_audio != "always":
            transcript_text, segments = await asyncio.to_thread(_fetch_transcript_sync, video_id)

        need_audio = (
            config.transcribe_audio == "always"
            or (config.transcribe_audio == "auto" and not transcript_text)
        )

        info = await asyncio.to_thread(_fetch_ytdlp_sync, canonical_url, config, download_audio=need_audio)

        description = info.get("description") or ""
        raw_comments = info.get("comments") or []
        comments: list[FetchedComment] = []
        uploader_id = info.get("uploader_id") or info.get("channel_id")
        for idx, c in enumerate(raw_comments[: config.max_comments]):
            c_text = (c.get("text") or "").strip()
            if not c_text:
                continue
            comments.append(
                FetchedComment(
                    author=c.get("author"),
                    text=c_text,
                    likes=c.get("like_count"),
                    is_pinned=bool(c.get("is_pinned")),
                    is_author_reply=bool(
                        c.get("author_is_uploader")
                        or (uploader_id and c.get("author_id") == uploader_id)
                    ),
                    position=idx,
                )
            )
        if config.fetch_comments and not comments:
            warnings.append("comments_unavailable")
        if not transcript_text and not need_audio:
            warnings.append("captions_unavailable")

        explicit_urls = _extract_urls(description)
        for c in comments:
            for u in _extract_urls(c.text):
                if u not in explicit_urls:
                    explicit_urls.append(u)

        audio_path = info.get("_downloaded_audio_path") if need_audio else None
        return FetchedSourcePayload(
            canonical_url=canonical_url,
            platform=self.platform,
            external_id=video_id or info.get("id"),
            author_handle=info.get("uploader_id") or info.get("channel"),
            author_name=info.get("uploader") or info.get("channel"),
            title=info.get("title"),
            caption_text=description or None,
            thumbnail_url=info.get("thumbnail"),
            duration_seconds=info.get("duration"),
            published_at=_parse_upload_date(info.get("upload_date")),
            transcript_text=transcript_text,
            transcript_segments=segments,
            comments=comments,
            explicit_urls=explicit_urls,
            needs_audio_transcription=bool(need_audio and audio_path),
            audio_temp_path=audio_path,
            warnings=warnings,
            source_method="youtube_captions" if transcript_text else "yt_dlp",
        )
