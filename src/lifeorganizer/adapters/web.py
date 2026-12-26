"""General Web & GitHub repository fast-path adapter."""

from __future__ import annotations

import base64
import re
from datetime import datetime
from urllib.parse import urlparse

import httpx

from lifeorganizer.adapters.base import (
    FetchConfig,
    FetchedSourcePayload,
    FetchError,
    Platform,
)
from lifeorganizer.recipes import extract_schema_org_recipe
from lifeorganizer.resolution.http_safe import SsrfBlockedError, SsrfSafeHttpClient, clean_url

_GITHUB_REPO_PATH_RE = re.compile(r"^/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")
_URL_RE = re.compile(r"https?://[^\s<>\"')\]]+")


class WebAdapter:
    platform = Platform.WEB

    def __init__(self, http_client: SsrfSafeHttpClient | None = None) -> None:
        self._http = http_client or SsrfSafeHttpClient()

    def can_handle(self, url: str) -> bool:
        parsed = urlparse(url.strip())
        return parsed.scheme in ("http", "https") and bool(parsed.hostname)

    def canonicalize_url(self, url: str) -> str:
        return clean_url(url)

    async def _fetch_github_repo(
        self, owner: str, repo: str, canonical_url: str, config: FetchConfig
    ) -> FetchedSourcePayload:
        headers = {"Accept": "application/vnd.github+json"}
        if config.github_token:
            headers["Authorization"] = f"Bearer {config.github_token}"

        resp = await self._http.get(
            f"https://api.github.com/repos/{owner}/{repo}", headers=headers
        )
        if resp.status_code == 404:
            raise FetchError("not_found", f"GitHub repo {owner}/{repo} not found")
        if resp.status_code == 403 and "rate limit" in resp.text.lower():
            raise FetchError("rate_limited", "GitHub API rate limit exceeded")
        resp.raise_for_status()
        meta = resp.json()

        readme_text = ""
        try:
            r_resp = await self._http.get(
                f"https://api.github.com/repos/{owner}/{repo}/readme", headers=headers
            )
            if r_resp.status_code == 200:
                rdata = r_resp.json()
                if rdata.get("content") and rdata.get("encoding") == "base64":
                    readme_text = base64.b64decode(rdata["content"]).decode("utf-8", errors="replace")[:12000]
        except Exception:
            pass

        topics = meta.get("topics") or []
        desc = meta.get("description") or ""
        header_summary = (
            f"GitHub Repo: {owner}/{repo}\n"
            f"Description: {desc}\n"
            f"Language: {meta.get('language') or 'Unknown'} | Stars: {meta.get('stargazers_count', 0)}\n"
            f"Topics: {', '.join(topics)}\n"
        )
        full_text = f"{header_summary}\n{readme_text}".strip()
        published_at = None
        if meta.get("created_at"):
            try:
                published_at = datetime.fromisoformat(meta["created_at"].replace("Z", "+00:00"))
            except ValueError:
                pass

        explicit_urls = [canonical_url]
        if meta.get("homepage"):
            explicit_urls.append(meta["homepage"])

        return FetchedSourcePayload(
            canonical_url=canonical_url,
            platform=self.platform,
            external_id=f"{owner}/{repo}",
            author_handle=owner,
            author_name=owner,
            title=f"{owner}/{repo}: {desc}" if desc else f"{owner}/{repo}",
            caption_text=full_text,
            published_at=published_at,
            explicit_urls=explicit_urls,
            source_method="github_api",
        )

    async def fetch(self, canonical_url: str, *, config: FetchConfig) -> FetchedSourcePayload:
        parsed = urlparse(canonical_url)
        if (parsed.hostname or "").lower() in ("github.com", "www.github.com"):
            m = _GITHUB_REPO_PATH_RE.match(parsed.path)
            if m:
                return await self._fetch_github_repo(m.group(1), m.group(2), canonical_url, config)

        try:
            resp = await self._http.get(canonical_url)
        except SsrfBlockedError as exc:
            raise FetchError("platform_blocked", str(exc), retryable=False) from exc
        except httpx.HTTPError as exc:
            raise FetchError("network_error", str(exc)) from exc

        if resp.status_code == 404:
            raise FetchError("not_found", f"URL returned 404: {canonical_url}")
        if resp.status_code in (401, 403):
            raise FetchError("auth_required", f"URL returned {resp.status_code}: {canonical_url}")
        if resp.status_code == 429:
            raise FetchError("rate_limited", f"URL rate-limited: {canonical_url}")

        html_body = resp.text
        final_url = clean_url(str(resp.url))

        # Fast-path: structured schema.org/Recipe JSON-LD on food blogs & recipe sites
        schema_recipe = extract_schema_org_recipe(html_body, str(resp.url))
        if schema_recipe is not None:
            parts: list[str] = []
            if schema_recipe.get("name"):
                parts.append(f"Recipe: {schema_recipe['name']}")
            if schema_recipe.get("description"):
                parts.append(f"Description: {schema_recipe['description']}")
            meta_line = []
            if schema_recipe.get("recipe_yield"):
                meta_line.append(f"Yield: {schema_recipe['recipe_yield']}")
            if schema_recipe.get("prep_time_minutes"):
                meta_line.append(f"Prep: {schema_recipe['prep_time_minutes']} min")
            if schema_recipe.get("cook_time_minutes"):
                meta_line.append(f"Cook: {schema_recipe['cook_time_minutes']} min")
            if schema_recipe.get("total_time_minutes"):
                meta_line.append(f"Total: {schema_recipe['total_time_minutes']} min")
            if schema_recipe.get("cuisine"):
                meta_line.append(f"Cuisine: {schema_recipe['cuisine']}")
            if schema_recipe.get("category"):
                meta_line.append(f"Course/Category: {schema_recipe['category']}")
            if meta_line:
                parts.append(" | ".join(meta_line))
            if schema_recipe.get("ingredients"):
                parts.append(
                    "Ingredients:\n" + "\n".join(f"- {ing}" for ing in schema_recipe["ingredients"])
                )
            if schema_recipe.get("instructions"):
                parts.append(
                    "Instructions:\n"
                    + "\n".join(
                        f"{i}. {step}" for i, step in enumerate(schema_recipe["instructions"], start=1)
                    )
                )
            if schema_recipe.get("nutrition"):
                nutr_bits = [f"{k}: {v}" for k, v in schema_recipe["nutrition"].items()]
                parts.append("Nutrition (explicit from source): " + ", ".join(nutr_bits))
            recipe_text = "\n\n".join(parts).strip()
            return FetchedSourcePayload(
                canonical_url=final_url,
                platform=self.platform,
                author_name=schema_recipe.get("author"),
                title=schema_recipe.get("name") or final_url,
                caption_text=recipe_text[:18000] or None,
                thumbnail_url=schema_recipe.get("image"),
                explicit_urls=[final_url],
                source_method="schema_org_recipe",
            )

        title = None
        extracted = ""
        try:
            import trafilatura

            meta = trafilatura.extract_metadata(html_body)
            if meta and meta.title:
                title = meta.title
            extracted = trafilatura.extract(html_body, include_links=True) or ""
        except Exception:
            pass

        if not title:
            m_title = re.search(r"<title[^>]*>(.*?)</title>", html_body, re.IGNORECASE | re.DOTALL)
            if m_title:
                title = re.sub(r"\s+", " ", m_title.group(1)).strip()[:200]

        body_text = extracted or re.sub(r"<[^>]+>", " ", html_body)[:8000]
        return FetchedSourcePayload(
            canonical_url=final_url,
            platform=self.platform,
            title=title or canonical_url,
            caption_text=body_text.strip()[:15000] or None,
            explicit_urls=list(dict.fromkeys(_URL_RE.findall(body_text)))[:30],
            source_method="trafilatura",
        )
