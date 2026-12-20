"""Bluesky public ATProto adapter (root post, author thread replies, embeds, quotes)."""

from __future__ import annotations

import re
from datetime import datetime
from urllib.parse import urlparse

import httpx

from lifeorganizer.adapters.base import (
    FetchConfig,
    FetchedComment,
    FetchedSourcePayload,
    FetchError,
    Platform,
)

_BSKY_POST_RE = re.compile(r"^/profile/([^/]+)/post/([^/]+)")
_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")
PUBLIC_API = "https://public.api.bsky.app/xrpc"


def _extract_embed_urls(embed: dict | None) -> list[str]:
    if not isinstance(embed, dict):
        return []
    urls: list[str] = []
    ext = embed.get("external")
    if isinstance(ext, dict) and ext.get("uri"):
        urls.append(ext["uri"])
    media = embed.get("media")
    if isinstance(media, dict):
        urls.extend(_extract_embed_urls(media))
    record = embed.get("record")
    if isinstance(record, dict) and isinstance(record.get("embeds"), list):
        for sub in record["embeds"]:
            urls.extend(_extract_embed_urls(sub))
    return urls


def _extract_facet_urls(record: dict) -> list[str]:
    urls: list[str] = []
    for facet in record.get("facets") or []:
        for feat in facet.get("features") or []:
            if feat.get("uri"):
                urls.append(feat["uri"])
    return urls


class BlueskyAdapter:
    platform = Platform.BLUESKY

    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport

    def can_handle(self, url: str) -> bool:
        host = (urlparse(url.strip()).hostname or "").lower()
        return host in ("bsky.app", "www.bsky.app")

    def canonicalize_url(self, url: str) -> str:
        parsed = urlparse(url.strip())
        m = _BSKY_POST_RE.match(parsed.path)
        if m:
            return f"https://bsky.app/profile/{m.group(1)}/post/{m.group(2)}"
        return url.strip()

    async def fetch(self, canonical_url: str, *, config: FetchConfig) -> FetchedSourcePayload:
        parsed = urlparse(canonical_url)
        m = _BSKY_POST_RE.match(parsed.path)
        if not m:
            raise FetchError("not_found", f"Unrecognized Bluesky post URL: {canonical_url}")

        actor, rkey = m.group(1), m.group(2)
        async with httpx.AsyncClient(timeout=12.0, transport=self._transport) as client:
            did = actor
            if not actor.startswith("did:"):
                res = await client.get(
                    f"{PUBLIC_API}/com.atproto.identity.resolveHandle",
                    params={"handle": actor},
                )
                if res.status_code == 400 or res.status_code == 404:
                    raise FetchError("not_found", f"Bluesky handle not found: {actor}")
                if res.status_code == 429:
                    raise FetchError("rate_limited", "Bluesky rate limit exceeded")
                res.raise_for_status()
                did = res.json()["did"]

            at_uri = f"at://{did}/app.bsky.feed.post/{rkey}"
            thread_res = await client.get(
                f"{PUBLIC_API}/app.bsky.feed.getPostThread",
                params={"uri": at_uri, "depth": 6},
            )
            if thread_res.status_code in (400, 404):
                raise FetchError("not_found", f"Bluesky post not found: {at_uri}")
            if thread_res.status_code == 429:
                raise FetchError("rate_limited", "Bluesky rate limit exceeded")
            thread_res.raise_for_status()
            data = thread_res.json()

        thread = data.get("thread") or {}
        post = thread.get("post") or {}
        record = post.get("record") or {}
        author = post.get("author") or {}
        text = record.get("text") or ""

        explicit_urls = list(
            dict.fromkeys(
                _extract_facet_urls(record)
                + _extract_embed_urls(post.get("embed"))
                + _URL_RE.findall(text)
            )
        )

        # Gather author self-thread replies and top replies
        thread_replies: list[str] = []
        comments: list[FetchedComment] = []
        author_did = author.get("did")

        def _walk_replies(node: dict) -> None:
            for reply_node in node.get("replies") or []:
                rpost = reply_node.get("post") or {}
                rrec = rpost.get("record") or {}
                rauthor = rpost.get("author") or {}
                rtext = (rrec.get("text") or "").strip()
                if rtext:
                    is_author = bool(author_did and rauthor.get("did") == author_did)
                    if is_author:
                        thread_replies.append(rtext)
                    if len(comments) < config.max_comments:
                        comments.append(
                            FetchedComment(
                                author=rauthor.get("handle"),
                                text=rtext,
                                likes=rpost.get("likeCount"),
                                is_author_reply=is_author,
                            )
                        )
                    for u in _extract_facet_urls(rrec) + _extract_embed_urls(rpost.get("embed")):
                        if u not in explicit_urls:
                            explicit_urls.append(u)
                _walk_replies(reply_node)

        _walk_replies(thread)

        published_at = None
        created_str = record.get("createdAt")
        if created_str:
            try:
                published_at = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
            except ValueError:
                pass

        thumb = None
        embed = post.get("embed") or {}
        if isinstance(embed.get("images"), list) and embed["images"]:
            thumb = embed["images"][0].get("thumb")
        elif isinstance(embed.get("external"), dict):
            thumb = embed["external"].get("thumb")

        return FetchedSourcePayload(
            canonical_url=canonical_url,
            platform=self.platform,
            external_id=at_uri,
            author_handle=author.get("handle"),
            author_name=author.get("displayName"),
            title=(text.splitlines()[0][:120] if text else None),
            caption_text=text or None,
            thumbnail_url=thumb,
            published_at=published_at,
            comments=comments,
            thread_replies=thread_replies,
            explicit_urls=explicit_urls,
            source_method="atproto",
        )
