"""Rate-limited Notion REST API client (<= 2.5 req/s with 429 Retry-After handling)."""

from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

NOTION_API_BASE = "https://api.notion.com/v1"
NOTION_VERSION = "2022-06-28"


class NotionApiError(RuntimeError):
    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(f"Notion API {status_code}: {message}")
        self.status_code = status_code


class NotionClient:
    def __init__(
        self,
        *,
        api_key: str,
        min_interval_sec: float = 0.4,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.api_key = api_key
        self.min_interval_sec = min_interval_sec
        self._transport = transport
        self._lock = asyncio.Lock()
        self._last_call = 0.0

    async def _throttle(self) -> None:
        async with self._lock:
            now = time.monotonic()
            wait = self.min_interval_sec - (now - self._last_call)
            if wait > 0:
                await asyncio.sleep(wait)
            self._last_call = time.monotonic()

    async def _request(
        self, method: str, path: str, *, json_body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        }
        url = f"{NOTION_API_BASE}{path}"

        async with httpx.AsyncClient(timeout=20.0, transport=self._transport) as client:
            for attempt in range(4):
                await self._throttle()
                resp = await client.request(method, url, headers=headers, json=json_body)
                if resp.status_code == 429 and attempt < 3:
                    retry_after = float(resp.headers.get("Retry-After", "1.0"))
                    await asyncio.sleep(min(retry_after, 10.0))
                    continue
                if resp.status_code >= 400:
                    raise NotionApiError(resp.status_code, resp.text[:400])
                return resp.json() if resp.content else {}
        raise NotionApiError(429, "Rate limit retries exhausted")

    async def get_database(self, database_id: str) -> dict[str, Any]:
        return await self._request("GET", f"/databases/{database_id}")

    async def create_page(
        self,
        *,
        database_id: str,
        properties: dict[str, Any],
        children: list[dict[str, Any]],
    ) -> dict[str, Any]:
        return await self._request(
            "POST",
            "/pages",
            json_body={
                "parent": {"database_id": database_id},
                "properties": properties,
                "children": children,
            },
        )

    async def update_page(
        self, *, page_id: str, properties: dict[str, Any]
    ) -> dict[str, Any]:
        return await self._request(
            "PATCH",
            f"/pages/{page_id}",
            json_body={"properties": properties},
        )

    async def append_block_children(
        self, *, page_id: str, children: list[dict[str, Any]]
    ) -> dict[str, Any]:
        return await self._request(
            "PATCH",
            f"/blocks/{page_id}/children",
            json_body={"children": children},
        )
