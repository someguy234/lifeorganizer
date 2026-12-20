"""Optional agent-reach CLI subprocess adapter for authenticated X threads and extra platforms."""

from __future__ import annotations

import asyncio
import json
import shutil
from datetime import datetime
from urllib.parse import urlparse

from lifeorganizer.adapters.base import (
    FetchConfig,
    FetchedComment,
    FetchedSourcePayload,
    FetchError,
    Platform,
)

EXTRA_PLATFORMS = (
    "reddit.com",
    "old.reddit.com",
    "linkedin.com",
    "bilibili.com",
    "v2ex.com",
)


def is_agent_reach_available() -> bool:
    return shutil.which("agent-reach") is not None


class AgentReachAdapter:
    """Subprocess wrapper around `agent-reach` CLI JSON output (installed from GitHub)."""

    platform = Platform.WEB

    def can_handle(self, url: str) -> bool:
        host = (urlparse(url.strip()).hostname or "").lower()
        return any(host == d or host.endswith(f".{d}") for d in EXTRA_PLATFORMS)

    def canonicalize_url(self, url: str) -> str:
        return url.strip()

    async def _run(self, argv: list[str], *, timeout: float = 60.0) -> dict:
        if not is_agent_reach_available():
            raise FetchError("network_error", "agent-reach CLI is not installed on PATH")
        proc = await asyncio.create_subprocess_exec(
            "agent-reach",
            *argv,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        except TimeoutError as exc:
            proc.kill()
            raise FetchError("network_error", f"agent-reach timed out after {timeout}s") from exc

        raw_out = stdout_b.decode("utf-8", errors="replace").strip()
        if not raw_out:
            raise FetchError(
                "network_error",
                f"agent-reach returned empty output: {stderr_b.decode('utf-8', errors='replace')[:200]}",
            )
        try:
            payload = json.loads(raw_out)
        except json.JSONDecodeError as exc:
            raise FetchError("network_error", f"Invalid JSON from agent-reach: {exc}") from exc

        if not payload.get("ok", False):
            err = payload.get("error") or {}
            code = str(err.get("code") or "").upper()
            msg = err.get("message") or err.get("hint") or "agent-reach fetch failed"
            if code == "NEED_LOGIN":
                raise FetchError("auth_required", msg, retryable=False)
            if code == "PLATFORM_BLOCKED":
                raise FetchError("platform_blocked", msg, retryable=False)
            if code == "NOT_FOUND":
                raise FetchError("not_found", msg, retryable=False)
            if code == "RATE_LIMITED":
                raise FetchError("rate_limited", msg, retryable=True)
            raise FetchError("network_error", msg, retryable=True)

        return payload

    async def fetch_twitter_thread(
        self, canonical_url: str, *, config: FetchConfig
    ) -> FetchedSourcePayload:
        data = await self._run(["twitter", "thread", canonical_url])
        items = data.get("items") or []
        if not items:
            raise FetchError("not_found", f"agent-reach returned no items for {canonical_url}")

        root = items[0]
        replies: list[str] = []
        comments: list[FetchedComment] = []
        root_author = root.get("author")
        for entry in items[1 : config.max_comments + 1]:
            text = (entry.get("text") or "").strip()
            if not text:
                continue
            is_author = bool(root_author and entry.get("author") == root_author)
            if is_author:
                replies.append(text)
            comments.append(
                FetchedComment(
                    author=entry.get("author"),
                    text=text,
                    is_author_reply=is_author,
                )
            )

        published_at = None
        if root.get("published_at"):
            try:
                published_at = datetime.fromisoformat(
                    str(root["published_at"]).replace("Z", "+00:00")
                )
            except ValueError:
                pass

        return FetchedSourcePayload(
            canonical_url=canonical_url,
            platform=Platform.X,
            author_handle=root_author,
            title=root.get("title") or ((root.get("text") or "")[:120] or None),
            caption_text=root.get("text"),
            published_at=published_at,
            thread_replies=replies,
            comments=comments,
            source_method="agent_reach",
        )

    async def fetch(self, canonical_url: str, *, config: FetchConfig) -> FetchedSourcePayload:
        data = await self._run(["read", canonical_url])
        items = data.get("items") or []
        if not items:
            raise FetchError("not_found", f"agent-reach returned no content for {canonical_url}")
        first = items[0]
        comments = [
            FetchedComment(author=it.get("author"), text=it.get("text") or "")
            for it in items[1 : config.max_comments + 1]
            if (it.get("text") or "").strip()
        ]
        return FetchedSourcePayload(
            canonical_url=canonical_url,
            platform=Platform.WEB,
            author_handle=first.get("author"),
            title=first.get("title"),
            caption_text=first.get("text"),
            comments=comments,
            source_method="agent_reach",
        )
