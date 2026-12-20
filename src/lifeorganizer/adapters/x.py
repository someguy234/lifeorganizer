"""X / Twitter adapter: FxTwitter JSON -> syndication fallback -> optional agent-reach thread fallback."""

from __future__ import annotations

import asyncio
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import httpx

from lifeorganizer.adapters.agent_reach import AgentReachAdapter, is_agent_reach_available
from lifeorganizer.adapters.base import (
    FetchConfig,
    FetchedSourcePayload,
    FetchError,
    Platform,
)

_X_STATUS_RE = re.compile(r"^/([^/]+)/status/(\d+)")
_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")


def _download_x_video_audio_sync(url: str, config: FetchConfig) -> str | None:
    import yt_dlp

    audio_dir = config.cache_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    opts: dict = {
        "quiet": True,
        "no_warnings": True,
        "format": "bestaudio/best",
        "outtmpl": str(audio_dir / "x_%(id)s.%(ext)s"),
    }
    if config.x_cookies_file and config.x_cookies_file.is_file():
        opts["cookiefile"] = str(config.x_cookies_file)
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            return ydl.prepare_filename(info) if info else None
    except Exception:
        return None


class XAdapter:
    platform = Platform.X

    def __init__(
        self,
        transport: httpx.AsyncBaseTransport | None = None,
        agent_reach: AgentReachAdapter | None = None,
    ) -> None:
        self._transport = transport
        self._agent_reach = agent_reach or AgentReachAdapter()

    def can_handle(self, url: str) -> bool:
        host = (urlparse(url.strip()).hostname or "").lower()
        return host in ("x.com", "www.x.com", "twitter.com", "www.twitter.com", "mobile.twitter.com")

    def canonicalize_url(self, url: str) -> str:
        parsed = urlparse(url.strip())
        m = _X_STATUS_RE.match(parsed.path)
        if m:
            return f"https://x.com/{m.group(1)}/status/{m.group(2)}"
        return f"https://x.com{parsed.path.rstrip('/')}"

    async def fetch(self, canonical_url: str, *, config: FetchConfig) -> FetchedSourcePayload:
        m = _X_STATUS_RE.match(urlparse(canonical_url).path)
        if not m:
            raise FetchError("not_found", f"Unrecognized X status URL: {canonical_url}")

        user, tweet_id = m.group(1), m.group(2)
        warnings: list[str] = []

        # Primary: FxTwitter public JSON API
        async with httpx.AsyncClient(timeout=12.0, transport=self._transport) as client:
            fx_url = f"https://api.fxtwitter.com/{user}/status/{tweet_id}"
            try:
                res = await client.get(fx_url, headers={"User-Agent": "LifeOrganizer/0.1"})
                if res.status_code == 200:
                    data = res.json()
                    tweet = data.get("tweet") or {}
                    text = tweet.get("text") or ""
                    author = tweet.get("author") or {}
                    quote = tweet.get("quote") or {}
                    if quote.get("text"):
                        text = f"{text}\n\n[Quoted @{quote.get('author', {}).get('screen_name', '')}]: {quote['text']}"

                    explicit_urls = list(dict.fromkeys(_URL_RE.findall(text)))
                    media = tweet.get("media") or {}
                    has_video = bool(media.get("videos"))
                    thumb = None
                    if media.get("photos"):
                        thumb = media["photos"][0].get("url")
                    elif media.get("videos"):
                        thumb = media["videos"][0].get("thumbnail_url")

                    published_at = None
                    if tweet.get("created_timestamp"):
                        published_at = datetime.fromtimestamp(
                            float(tweet["created_timestamp"]), tz=UTC
                        )
                    elif tweet.get("created_at"):
                        try:
                            published_at = parsedate_to_datetime(tweet["created_at"])
                        except Exception:
                            pass

                    audio_path = None
                    if has_video and config.transcribe_audio != "never":
                        audio_path = await asyncio.to_thread(
                            _download_x_video_audio_sync, canonical_url, config
                        )

                    payload = FetchedSourcePayload(
                        canonical_url=canonical_url,
                        platform=self.platform,
                        external_id=tweet_id,
                        author_handle=f"@{author['screen_name']}" if author.get("screen_name") else f"@{user}",
                        author_name=author.get("name"),
                        title=text.splitlines()[0][:120] if text else None,
                        caption_text=text or None,
                        thumbnail_url=thumb,
                        published_at=published_at,
                        explicit_urls=explicit_urls,
                        needs_audio_transcription=bool(audio_path),
                        audio_temp_path=audio_path,
                        warnings=warnings,
                        source_method="fxtwitter",
                    )

                    # Optional enrichment with thread replies via agent-reach if enabled
                    if config.enable_agent_reach and is_agent_reach_available():
                        try:
                            ar_payload = await self._agent_reach.fetch_twitter_thread(
                                canonical_url, config=config
                            )
                            payload.thread_replies = ar_payload.thread_replies
                            payload.comments = ar_payload.comments
                        except FetchError:
                            payload.warnings.append("comments_unavailable")
                    return payload
                if res.status_code == 404:
                    raise FetchError("not_found", f"X status {tweet_id} not found")
            except FetchError:
                raise
            except Exception as exc:
                warnings.append(f"fxtwitter_failed:{type(exc).__name__}")

            # Fallback 1: X syndication JSON endpoint
            try:
                syn = await client.get(
                    "https://cdn.syndication.twimg.com/tweet-result",
                    params={"id": tweet_id, "lang": "en"},
                )
                if syn.status_code == 200:
                    sdata = syn.json()
                    text = sdata.get("text") or ""
                    suser = sdata.get("user") or {}
                    explicit_urls = [
                        u.get("expanded_url") or u.get("url")
                        for u in (sdata.get("entities", {}).get("urls") or [])
                        if u.get("expanded_url") or u.get("url")
                    ]
                    return FetchedSourcePayload(
                        canonical_url=canonical_url,
                        platform=self.platform,
                        external_id=tweet_id,
                        author_handle=f"@{suser['screen_name']}" if suser.get("screen_name") else f"@{user}",
                        author_name=suser.get("name"),
                        title=text.splitlines()[0][:120] if text else None,
                        caption_text=text or None,
                        explicit_urls=list(dict.fromkeys(explicit_urls + _URL_RE.findall(text))),
                        warnings=warnings,
                        source_method="x_syndication",
                    )
            except Exception:
                pass

        # Fallback 2: Optional agent-reach authenticated thread reader
        if config.enable_agent_reach and is_agent_reach_available():
            return await self._agent_reach.fetch_twitter_thread(canonical_url, config=config)

        raise FetchError(
            "auth_required",
            f"Unable to fetch X post {tweet_id} anonymously; enable agent-reach or paste post text manually.",
        )
