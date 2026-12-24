"""Deterministic post-agent URL canonicalization, reachability check, and GitHub metadata enrichment."""

from __future__ import annotations

import html
import re
from typing import Any, Literal
from urllib.parse import urljoin, urlparse

from pydantic import BaseModel

from lifeorganizer.resolution.http_safe import SsrfBlockedError, SsrfSafeHttpClient, clean_url

_GITHUB_REPO_RE = re.compile(r"^/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")
_IMDB_TITLE_RE = re.compile(r"^/title/(tt\d+)", re.IGNORECASE)
_BROWSER_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_OG_IMAGE_PATTERNS = (
    re.compile(
        r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\']([^"\']+)["\']',
        re.IGNORECASE,
    ),
    re.compile(
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\']',
        re.IGNORECASE,
    ),
)


def _extract_og_image(html_text: str, base_url: str) -> str | None:
    head = html_text[:32_000]
    for pat in _OG_IMAGE_PATTERNS:
        m = pat.search(head)
        if m:
            raw = html.unescape(m.group(1)).strip()
            if not raw:
                continue
            resolved = urljoin(base_url, raw)
            if resolved.startswith(("http://", "https://")):
                return resolved
    return None
_SOCIAL_POST_HOSTS = frozenset(
    {
        "instagram.com",
        "www.instagram.com",
        "m.instagram.com",
        "x.com",
        "www.x.com",
        "mobile.x.com",
        "twitter.com",
        "www.twitter.com",
        "mobile.twitter.com",
        "bsky.app",
        "tiktok.com",
        "www.tiktok.com",
        "m.tiktok.com",
        "vm.tiktok.com",
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "youtu.be",
    }
)


class VerificationResult(BaseModel):
    canonical_url: str | None = None
    thumbnail_url: str | None = None
    confidence: Literal["verified", "likely", "ambiguous", "none"] = "none"
    metadata: dict[str, Any] | None = None
    warning: str | None = None


class UrlVerifier:
    """Verifies agent-emitted source URLs deterministically to prevent hallucinated/404 links."""

    def __init__(
        self,
        *,
        http_client: SsrfSafeHttpClient | None = None,
        github_token: str | None = None,
    ) -> None:
        self._http = http_client or SsrfSafeHttpClient()
        self._github_token = github_token

    async def verify(
        self,
        *,
        url: str | None,
        agent_confidence: Literal["verified", "likely", "ambiguous", "none"],
        mode: Literal["code_repo", "explicit_only", "none"],
        original_post_url: str | None = None,
    ) -> VerificationResult:
        if mode == "none" or not url:
            return VerificationResult(canonical_url=None, confidence="none")

        try:
            canonical = clean_url(url)
            parsed = urlparse(canonical)
            if parsed.scheme not in ("http", "https") or not parsed.hostname:
                return VerificationResult(
                    canonical_url=None,
                    confidence="none",
                    warning="invalid_url_scheme",
                )
            host = parsed.hostname.lower()
        except Exception:
            return VerificationResult(canonical_url=None, confidence="none", warning="invalid_url")

        # Never store an original social media post URL itself as the external source_url,
        # but allow direct project/repository URLs (e.g. a submitted GitHub repo) to match.
        if original_post_url:
            try:
                orig_canonical = clean_url(original_post_url)
                orig_host = (urlparse(orig_canonical).hostname or "").lower()
                if (
                    orig_host in _SOCIAL_POST_HOSTS
                    and canonical.rstrip("/") == orig_canonical.rstrip("/")
                ):
                    return VerificationResult(
                        canonical_url=None,
                        confidence="none",
                        warning="source_url_matches_post",
                    )
            except Exception:
                pass

        if mode == "code_repo" and parsed.hostname.lower() in _SOCIAL_POST_HOSTS:
            return VerificationResult(
                canonical_url=None,
                confidence="none",
                warning="social_post_not_repo",
            )

        # GitHub repository fast-path enrichment + reachability verification
        if parsed.hostname.lower() in ("github.com", "www.github.com"):
            m = _GITHUB_REPO_RE.match(parsed.path)
            if m:
                owner, repo = m.group(1), m.group(2)
                headers = {"Accept": "application/vnd.github+json"}
                if self._github_token:
                    headers["Authorization"] = f"Bearer {self._github_token}"
                try:
                    resp = await self._http.get(
                        f"https://api.github.com/repos/{owner}/{repo}", headers=headers
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        meta = {
                            "stars": data.get("stargazers_count"),
                            "language": data.get("language"),
                            "license": (data.get("license") or {}).get("spdx_id"),
                            "description": data.get("description"),
                            "archived": bool(data.get("archived")),
                            "topics": data.get("topics") or [],
                        }
                        final_url = clean_url(data.get("html_url") or canonical)
                        conf: Literal["verified", "likely", "ambiguous", "none"] = (
                            "ambiguous"
                            if agent_confidence == "ambiguous"
                            else ("verified" if agent_confidence in ("verified", "likely") else "likely")
                        )
                        return VerificationResult(
                            canonical_url=final_url,
                            confidence=conf,
                            metadata=meta,
                        )
                    if resp.status_code == 404:
                        return VerificationResult(
                            canonical_url=canonical,
                            confidence="ambiguous",
                            warning="github_repo_404",
                        )
                except SsrfBlockedError:
                    return VerificationResult(
                        canonical_url=None, confidence="none", warning="ssrf_blocked"
                    )
                except Exception:
                    return VerificationResult(
                        canonical_url=canonical,
                        confidence="likely" if agent_confidence == "verified" else agent_confidence,
                        warning="github_verify_unavailable",
                    )

        # IMDb title verification & poster lookup via public suggestion API (avoids WAF 202 on HTML)
        if host.endswith("imdb.com"):
            im = _IMDB_TITLE_RE.match(parsed.path)
            if im:
                tt_id = im.group(1).lower()
                try:
                    resp = await self._http.get(
                        f"https://v3.sg.media-imdb.com/suggestion/x/{tt_id}.json",
                        headers={"User-Agent": _BROWSER_UA, "Accept": "application/json"},
                    )
                    if resp.status_code == 200:
                        entries = (resp.json() or {}).get("d") or []
                        match = next((e for e in entries if str(e.get("id", "")).lower() == tt_id), entries[0] if entries else None)
                        if match:
                            poster = (match.get("i") or {}).get("imageUrl")
                            return VerificationResult(
                                canonical_url=f"https://www.imdb.com/title/{tt_id}/",
                                thumbnail_url=poster if isinstance(poster, str) else None,
                                confidence="verified",
                                metadata={
                                    "imdb_id": tt_id,
                                    "title": match.get("l"),
                                    "year": match.get("y"),
                                    "type": match.get("qid"),
                                },
                            )
                except SsrfBlockedError:
                    return VerificationResult(
                        canonical_url=None, confidence="none", warning="ssrf_blocked"
                    )
                except Exception:
                    pass

        # Generic HTTP reachability check + og:image thumbnail extraction
        try:
            browser_headers = {"User-Agent": _BROWSER_UA}
            used_get = False
            resp = await self._http.head(canonical, headers=browser_headers)
            if resp.status_code in (405, 403):
                resp = await self._http.get(canonical, headers=browser_headers)
                used_get = True
            if 200 <= resp.status_code < 400:
                final_url = clean_url(str(resp.url))
                thumb_url: str | None = None
                ctype = (resp.headers.get("content-type") or "").lower()
                is_maps = host.endswith("google.com") and "/maps/" in parsed.path
                if not is_maps and ("html" in ctype or not ctype):
                    if not used_get:
                        try:
                            get_resp = await self._http.get(final_url, headers=browser_headers)
                            if 200 <= get_resp.status_code < 400:
                                thumb_url = _extract_og_image(get_resp.text, str(get_resp.url))
                        except Exception:
                            thumb_url = None
                    else:
                        thumb_url = _extract_og_image(resp.text, str(resp.url))
                return VerificationResult(
                    canonical_url=final_url,
                    thumbnail_url=thumb_url,
                    confidence=agent_confidence if agent_confidence != "none" else "verified",
                )
            return VerificationResult(
                canonical_url=canonical,
                confidence="ambiguous",
                warning=f"http_{resp.status_code}",
            )
        except SsrfBlockedError:
            return VerificationResult(canonical_url=None, confidence="none", warning="ssrf_blocked")
        except Exception:
            return VerificationResult(
                canonical_url=canonical,
                confidence="ambiguous" if agent_confidence == "verified" else agent_confidence,
                warning="reachability_check_failed",
            )
