"""GitHub Repository Search API and pluggable Web Search providers."""

from __future__ import annotations

import html
import re
from urllib.parse import parse_qs, quote_plus, unquote, urlparse

import httpx
from pydantic import BaseModel

_GH_FILLER_WORDS = frozenset(
    {
        "ai",
        "agent",
        "agents",
        "app",
        "cli",
        "code",
        "coding",
        "extension",
        "framework",
        "free",
        "github",
        "library",
        "mcp",
        "official",
        "open",
        "package",
        "plugin",
        "plugins",
        "project",
        "repo",
        "repository",
        "research",
        "sdk",
        "source",
        "tool",
        "tools",
        "utility",
    }
)
_GH_ORG_WORDS = frozenset(
    {"microsoft", "google", "meta", "openai", "anthropic", "aws", "amazon", "apple", "vercel", "astral"}
)


def _extract_ddg_target_url(raw_href: str) -> str | None:
    """Unwrap DuckDuckGo /l/?uddg=... redirect links into direct http(s) URLs."""
    href = raw_href.strip()
    if href.startswith("//"):
        href = "https:" + href
    parsed = urlparse(href)
    if "duckduckgo.com" in (parsed.hostname or "").lower() and parsed.path.startswith("/l/"):
        qs = parse_qs(parsed.query)
        uddg = qs.get("uddg")
        if uddg and uddg[0]:
            target = unquote(uddg[0])
            if target.startswith(("http://", "https://")):
                return target
        return None
    if href.startswith(("http://", "https://")):
        return href
    return None


def _relaxed_github_queries(query: str) -> list[str]:
    """Generate shorter fallback GitHub queries when a verbose AND query returns 0 hits."""
    tokens = re.findall(r'[A-Za-z0-9_.:/-]+', query.replace('"', " "))
    if len(tokens) <= 1:
        return []

    qualifiers = [t for t in tokens if ":" in t]
    words = [t for t in tokens if ":" not in t]

    seen_lower: set[str] = set()
    unique_words: list[str] = []
    for w in words:
        wl = w.lower()
        if wl not in seen_lower:
            seen_lower.add(wl)
            unique_words.append(w)

    core = [w for w in unique_words if w.lower() not in _GH_FILLER_WORDS]
    non_org_core = [w for w in core if w.lower() not in _GH_ORG_WORDS]
    org_matches = [w.lower() for w in core if w.lower() in _GH_ORG_WORDS]

    candidates: list[str] = []
    # 1. CamelCase / compound identifiers first (e.g. "TokenEconomizer")
    camel_tokens = [w for w in non_org_core if re.search(r"[a-z][A-Z]", w)]
    for ct in camel_tokens[:2]:
        if org_matches and not qualifiers:
            candidates.append(f"org:{org_matches[0]} {ct}")
        candidates.append(ct)

    # 2. Non-org core terms (up to 3 words)
    if non_org_core:
        if org_matches and not qualifiers:
            candidates.append(f"org:{org_matches[0]} {' '.join(non_org_core[:2])}")
        if len(non_org_core) >= 2:
            candidates.append(" ".join(non_org_core[:2]))
        if len(non_org_core) >= 1:
            # Longest distinctive word as last resort
            longest = max(non_org_core, key=len)
            if len(longest) >= 4:
                candidates.append(longest)

    # Deduplicate and skip identical original query
    out: list[str] = []
    orig_norm = " ".join(query.split()).lower()
    for c in candidates:
        c_norm = " ".join(c.split())
        if c_norm and c_norm.lower() != orig_norm and c_norm not in out:
            out.append(c_norm)
    return out[:3]


class SearchHit(BaseModel):
    title: str
    url: str
    snippet: str
    stars: int | None = None
    language: str | None = None
    topics: list[str] = []


class SearchClient:
    """Queries GitHub Search API and Brave/Tavily/DuckDuckGo for agent research tools."""

    def __init__(
        self,
        *,
        github_token: str | None = None,
        brave_api_key: str | None = None,
        tavily_api_key: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.github_token = github_token
        self.brave_api_key = brave_api_key
        self.tavily_api_key = tavily_api_key
        self._transport = transport

    async def _query_github(
        self, client: httpx.AsyncClient, query: str, headers: dict[str, str], limit: int
    ) -> list[SearchHit]:
        resp = await client.get(
            "https://api.github.com/search/repositories",
            params={"q": query, "per_page": min(limit, 10), "sort": "stars", "order": "desc"},
            headers=headers,
        )
        if resp.status_code >= 400:
            return []
        items = resp.json().get("items") or []
        hits: list[SearchHit] = []
        for repo in items[:limit]:
            hits.append(
                SearchHit(
                    title=repo.get("full_name") or repo.get("name") or "",
                    url=repo.get("html_url") or "",
                    snippet=repo.get("description") or "",
                    stars=repo.get("stargazers_count"),
                    language=repo.get("language"),
                    topics=repo.get("topics") or [],
                )
            )
        return hits

    async def search_github_repos(self, query: str, *, limit: int = 5) -> list[SearchHit]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "LifeOrganizer/0.1",
        }
        if self.github_token:
            headers["Authorization"] = f"Bearer {self.github_token}"

        async with httpx.AsyncClient(timeout=10.0, transport=self._transport) as client:
            hits = await self._query_github(client, query, headers, limit)
            if hits:
                return hits
            for fallback_q in _relaxed_github_queries(query):
                hits = await self._query_github(client, fallback_q, headers, limit)
                if hits:
                    return hits
        return []

    async def web_search(self, query: str, *, limit: int = 5) -> list[SearchHit]:
        if self.tavily_api_key:
            hits = await self._search_tavily(query, limit=limit)
            if hits:
                return hits
        if self.brave_api_key:
            hits = await self._search_brave(query, limit=limit)
            if hits:
                return hits
        return await self._search_duckduckgo(query, limit=limit)

    async def _search_tavily(self, query: str, *, limit: int) -> list[SearchHit]:
        async with httpx.AsyncClient(timeout=10.0, transport=self._transport) as client:
            resp = await client.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": self.tavily_api_key,
                    "query": query,
                    "max_results": limit,
                },
            )
            if resp.status_code >= 400:
                return []
            results = resp.json().get("results") or []
        return [
            SearchHit(
                title=r.get("title") or "",
                url=r.get("url") or "",
                snippet=(r.get("content") or "")[:400],
            )
            for r in results[:limit]
            if r.get("url")
        ]

    async def _search_brave(self, query: str, *, limit: int) -> list[SearchHit]:
        async with httpx.AsyncClient(timeout=10.0, transport=self._transport) as client:
            resp = await client.get(
                "https://api.search.brave.com/res/v1/web/search",
                params={"q": query, "count": limit},
                headers={
                    "Accept": "application/json",
                    "X-Subscription-Token": self.brave_api_key or "",
                },
            )
            if resp.status_code >= 400:
                return []
            results = (resp.json().get("web") or {}).get("results") or []
        return [
            SearchHit(
                title=r.get("title") or "",
                url=r.get("url") or "",
                snippet=(r.get("description") or "")[:400],
            )
            for r in results[:limit]
            if r.get("url")
        ]

    async def _search_duckduckgo(self, query: str, *, limit: int) -> list[SearchHit]:
        url = f"https://html.duckduckgo.com/html/?q={quote_plus(query)}"
        try:
            async with httpx.AsyncClient(timeout=10.0, transport=self._transport) as client:
                resp = await client.get(url, headers={"User-Agent": "LifeOrganizer/0.1"})
                if resp.status_code >= 400:
                    return []
                body = resp.text
        except Exception:
            return []

        hits: list[SearchHit] = []
        link_pattern = re.compile(
            r'<a[^>]+class="result__a"[^>]+href="([^"]+)"[^>]*>(.*?)</a>',
            re.IGNORECASE | re.DOTALL,
        )
        snippet_pattern = re.compile(
            r'<a[^>]+class="result__snippet"[^>]*>(.*?)</a>',
            re.IGNORECASE | re.DOTALL,
        )
        snippets = [
            html.unescape(re.sub(r"<[^>]+>", "", s)).strip()
            for s in snippet_pattern.findall(body)
        ]
        for idx, m in enumerate(link_pattern.finditer(body)):
            raw_href = html.unescape(m.group(1))
            target_url = _extract_ddg_target_url(raw_href)
            if not target_url:
                continue
            title = html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()
            snippet = snippets[idx][:300] if idx < len(snippets) else ""
            hits.append(SearchHit(title=title, url=target_url, snippet=snippet))
            if len(hits) >= limit:
                break
        return hits
