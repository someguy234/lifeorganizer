"""Platform adapter registry, URL canonicalization, and optional agent-reach routing."""

from __future__ import annotations

from lifeorganizer.adapters.agent_reach import AgentReachAdapter, is_agent_reach_available
from lifeorganizer.adapters.base import (
    FetchConfig,
    FetchedSourcePayload,
    FetchError,
    Platform,
    SourceAdapter,
)
from lifeorganizer.adapters.bluesky import BlueskyAdapter
from lifeorganizer.adapters.instagram import InstagramAdapter
from lifeorganizer.adapters.web import WebAdapter
from lifeorganizer.adapters.x import XAdapter
from lifeorganizer.adapters.youtube import YouTubeAdapter


class AdapterRegistry:
    def __init__(self, adapters: list[SourceAdapter] | None = None) -> None:
        self._agent_reach = AgentReachAdapter()
        self._adapters: list[SourceAdapter] = adapters or [
            YouTubeAdapter(),
            InstagramAdapter(),
            BlueskyAdapter(),
            XAdapter(agent_reach=self._agent_reach),
            WebAdapter(),
        ]

    def resolve(self, url: str) -> SourceAdapter:
        for adapter in self._adapters:
            if adapter.can_handle(url):
                return adapter
        raise FetchError("not_found", f"Unsupported URL scheme or format: {url}")

    def canonicalize(self, url: str) -> tuple[str, Platform]:
        adapter = self.resolve(url)
        return adapter.canonicalize_url(url), adapter.platform

    async def fetch(self, canonical_url: str, *, config: FetchConfig) -> FetchedSourcePayload:
        # Optional agent-reach priority for supported extra platforms (Reddit, LinkedIn, etc.)
        if (
            config.enable_agent_reach
            and is_agent_reach_available()
            and self._agent_reach.can_handle(canonical_url)
        ):
            return await self._agent_reach.fetch(canonical_url, config=config)

        adapter = self.resolve(canonical_url)
        try:
            return await adapter.fetch(canonical_url, config=config)
        except FetchError:
            # Optional agent-reach fallback for blocked web articles
            if (
                adapter.platform == Platform.WEB
                and config.enable_agent_reach
                and is_agent_reach_available()
            ):
                return await self._agent_reach.fetch(canonical_url, config=config)
            raise
