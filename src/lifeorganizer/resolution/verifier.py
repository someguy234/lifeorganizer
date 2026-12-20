"""Deterministic post-agent URL canonicalization, reachability check, and GitHub metadata enrichment."""

from __future__ import annotations

import re
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel

from lifeorganizer.resolution.http_safe import SsrfBlockedError, SsrfSafeHttpClient, clean_url

_GITHUB_REPO_RE = re.compile(r"^/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?/?$")
_SOCIAL_POST_HOSTS = frozenset(
    {
        "instagram.com",
        "www.instagram.com",
        "x.com",
        "www.x.com",
        "twitter.com",
        "www.twitter.com",
        "bsky.app",
        "tiktok.com",
        "www.tiktok.com",
        "youtube.com",
        "www.youtube.com",
        "youtu.be",
    }
)


class VerificationResult(BaseModel):
    canonical_url: str | None = None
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
        except Exception:
            return VerificationResult(canonical_url=None, confidence="none", warning="invalid_url")

        # Never store the original social post URL itself as the external source_url
        if original_post_url:
            try:
                if canonical.rstrip("/") == clean_url(original_post_url).rstrip("/"):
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

        # Generic HTTP reachability check
        try:
            resp = await self._http.head(canonical)
            if resp.status_code in (405, 403):
                resp = await self._http.get(canonical)
            if 200 <= resp.status_code < 400:
                final_url = clean_url(str(resp.url))
                return VerificationResult(
                    canonical_url=final_url,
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
