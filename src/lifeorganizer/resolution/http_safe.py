"""SSRF-safe outbound HTTP client and canonical URL expander."""

from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse

import httpx

TRACKING_QUERY_PARAMS = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "utm_id",
        "fbclid",
        "gclid",
        "igsh",
        "igshid",
        "si",
        "s",
        "t",
        "ref",
        "ref_src",
        "ref_url",
        "feature",
        "pp",
        "mc_cid",
        "mc_eid",
    }
)

_GITHUB_REPO_RE = re.compile(r"^/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:/.*)?$")


class SsrfBlockedError(ValueError):
    """Raised when an outbound URL resolves to a blocked scheme or private network."""


def is_ip_public(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_public_url(url: str, *, resolve_dns: bool = True) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise SsrfBlockedError(f"Blocked non-HTTP(S) scheme: {parsed.scheme!r}")
    if not parsed.hostname:
        raise SsrfBlockedError("URL is missing hostname")

    host = parsed.hostname.lower().rstrip(".")
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        raise SsrfBlockedError(f"Blocked local hostname: {host}")

    try:
        ipaddress.ip_address(host)
        if not is_ip_public(host):
            raise SsrfBlockedError(f"Blocked non-public IP: {host}")
        return url
    except ValueError:
        pass

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        except socket.gaierror as exc:
            raise SsrfBlockedError(f"DNS lookup failed for {host}: {exc}") from exc
        for info in infos:
            ip_addr = info[4][0]
            if not is_ip_public(ip_addr):
                raise SsrfBlockedError(f"Hostname {host} resolved to blocked IP {ip_addr}")

    return url


def clean_url(url: str) -> str:
    """Strip tracking query parameters and normalize GitHub repository URLs."""
    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower() or "https"
    netloc = parsed.netloc.lower()
    if netloc.startswith("www.") and netloc in ("www.github.com", "www.twitter.com", "www.x.com"):
        netloc = netloc[4:]

    # Preserve YouTube timestamp `t` only on youtube hosts
    keep_t = netloc.endswith("youtube.com") or netloc == "youtu.be"
    cleaned_params = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if (k.lower() not in TRACKING_QUERY_PARAMS) or (keep_t and k.lower() == "t")
    ]
    path = parsed.path or ""

    if netloc == "github.com":
        m = _GITHUB_REPO_RE.match(path)
        if m and m.group(1).lower() not in {
            "features",
            "explore",
            "topics",
            "trending",
            "search",
            "settings",
            "notifications",
            "orgs",
            "sponsors",
            "pricing",
        }:
            # Canonicalize bare repo or /tree/... links only if pointing at repo root
            parts = [p for p in path.split("/") if p]
            if len(parts) == 2:
                owner, repo = m.group(1), m.group(2)
                path = f"/{owner}/{repo}"
                cleaned_params = []

    normalized_path = path.rstrip("/") if path != "/" else ""
    if netloc.endswith("google.com") and normalized_path in ("/maps/search", "/maps/dir"):
        normalized_path += "/"

    return urlunparse((scheme, netloc, normalized_path, "", urlencode(cleaned_params), ""))


class SsrfSafeHttpClient:
    """Async HTTP client enforcing public-IP checks across every redirect hop."""

    def __init__(
        self,
        *,
        timeout_sec: float = 8.0,
        max_redirects: int = 5,
        resolve_dns: bool = True,
        user_agent: str = "LifeOrganizer/0.1 (+https://local)",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.timeout_sec = timeout_sec
        self.max_redirects = max_redirects
        self.resolve_dns = resolve_dns
        self.user_agent = user_agent
        self._transport = transport

    async def request(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        current_url = url.strip()
        req_headers = {"User-Agent": self.user_agent}
        if headers:
            req_headers.update(headers)

        async with httpx.AsyncClient(
            timeout=self.timeout_sec,
            follow_redirects=False,
            transport=self._transport,
        ) as client:
            for _ in range(self.max_redirects + 1):
                validate_public_url(current_url, resolve_dns=self.resolve_dns)
                resp = await client.request(method, current_url, headers=req_headers)
                if resp.status_code in (301, 302, 303, 307, 308) and "location" in resp.headers:
                    current_url = urljoin(current_url, resp.headers["location"])
                    continue
                return resp

        raise httpx.TooManyRedirects(f"Exceeded {self.max_redirects} redirects for {url}")

    async def get(self, url: str, *, headers: dict[str, str] | None = None) -> httpx.Response:
        return await self.request("GET", url, headers=headers)

    async def head(self, url: str, *, headers: dict[str, str] | None = None) -> httpx.Response:
        return await self.request("HEAD", url, headers=headers)

    async def expand_url(self, url: str) -> str:
        """Follow redirects safely and return cleaned canonical final URL."""
        try:
            resp = await self.head(url)
            if resp.status_code in (405, 403):
                resp = await self.get(url)
            return clean_url(str(resp.url))
        except SsrfBlockedError:
            raise
        except Exception:
            return clean_url(url)
