"""Helpers for normalizing direct-submitted content (emails, newsletters, notes) and extracting links."""

from __future__ import annotations

import hashlib
import html as html_lib
import re
from email.utils import parseaddr
from html.parser import HTMLParser
from typing import Literal
from urllib.parse import urlparse

from lifeorganizer.adapters.base import FetchError
from lifeorganizer.resolution.http_safe import clean_url

ContentType = Literal["auto", "plain", "markdown", "html"]
ContentSourceType = Literal["email", "text", "note", "newsletter"]

_PLAIN_URL_RE = re.compile(r"https?://[^\s<>\"'`)\]]+", re.IGNORECASE)
_HTML_TAG_RE = re.compile(
    r"<!doctype\s+html|"
    r"<(?:html|head|body|div|p|br|a|table|tbody|thead|tr|td|th|ul|ol|li|span|h[1-6]|"
    r"section|article|header|footer|strong|em|blockquote|pre|code|hr|img)(?:\s[^>]*)?/?>",
    re.IGNORECASE,
)
_BLOCK_TAGS = frozenset(
    {
        "p",
        "div",
        "br",
        "li",
        "tr",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "section",
        "article",
        "header",
        "footer",
        "blockquote",
        "pre",
        "hr",
        "table",
    }
)
_SKIP_TAGS = frozenset({"script", "style", "head", "noscript", "template"})


def is_http_url(url: str | None) -> bool:
    if not url:
        return False
    parsed = urlparse(url.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.hostname)


def _clean_extracted_url(raw: str) -> str | None:
    candidate = html_lib.unescape(raw).strip().rstrip(".,;:!?)}]>'\"")
    if not is_http_url(candidate):
        return None
    try:
        return clean_url(candidate)
    except Exception:
        return candidate


def extract_urls_from_text(text: str, *, limit: int = 50) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()
    for match in _PLAIN_URL_RE.findall(text):
        cleaned = _clean_extracted_url(match)
        if cleaned and cleaned not in seen:
            seen.add(cleaned)
            urls.append(cleaned)
            if len(urls) >= limit:
                break
    return urls


class _EmailHtmlExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._chunks: list[str] = []
        self._current_href: str | None = None
        self._current_anchor_chunks: list[str] = []
        self.urls: list[str] = []
        self._seen_urls: set[str] = set()

    def _record_url(self, raw: str | None) -> str | None:
        if not raw:
            return None
        cleaned = _clean_extracted_url(raw)
        if cleaned and cleaned not in self._seen_urls:
            self._seen_urls.add(cleaned)
            self.urls.append(cleaned)
        return cleaned

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t in _BLOCK_TAGS:
            self._chunks.append("\n")
        if t == "li":
            self._chunks.append("- ")
        if t == "a":
            attr_map = dict(attrs)
            cleaned = self._record_url(attr_map.get("href"))
            self._current_href = cleaned
            self._current_anchor_chunks = []

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in _SKIP_TAGS:
            self._skip_depth = max(0, self._skip_depth - 1)
            return
        if self._skip_depth > 0:
            return
        if t == "a":
            anchor_text = re.sub(r"\s+", " ", "".join(self._current_anchor_chunks)).strip()
            href = self._current_href
            self._current_href = None
            self._current_anchor_chunks = []
            if anchor_text and href:
                if href in anchor_text:
                    self._chunks.append(anchor_text)
                else:
                    self._chunks.append(f"{anchor_text} ({href})")
            elif anchor_text:
                self._chunks.append(anchor_text)
            elif href:
                self._chunks.append(href)
        if t in _BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._current_href is not None:
            self._current_anchor_chunks.append(data)
        else:
            self._chunks.append(data)

    def get_text(self) -> str:
        raw = "".join(self._chunks)
        lines = [re.sub(r"[ \t]+", " ", line).strip() for line in raw.splitlines()]
        collapsed: list[str] = []
        blank_run = 0
        for line in lines:
            if not line:
                blank_run += 1
                if blank_run <= 1 and collapsed:
                    collapsed.append("")
            else:
                blank_run = 0
                collapsed.append(line)
        return "\n".join(collapsed).strip()


def looks_like_html(content: str) -> bool:
    return bool(_HTML_TAG_RE.search(content))


def normalize_submitted_content(
    content: str,
    *,
    content_type: ContentType = "auto",
    url_limit: int = 50,
) -> tuple[str, list[str], Literal["plain", "markdown", "html"]]:
    """Normalize plain/markdown/HTML content into clean text and extract explicit HTTP(S) URLs.

    Returns (normalized_text, explicit_urls, resolved_content_type).
    """
    raw = content.strip()
    is_html = content_type == "html" or (content_type == "auto" and looks_like_html(raw))

    if is_html:
        parser = _EmailHtmlExtractor()
        parser.feed(raw)
        parser.close()
        text = parser.get_text()
        if not text:
            text = re.sub(r"<[^>]+>", " ", raw)
            text = re.sub(r"\s+", " ", html_lib.unescape(text)).strip()
        urls: list[str] = []
        seen: set[str] = set()
        for u in [*parser.urls, *extract_urls_from_text(text, limit=url_limit)]:
            if u not in seen:
                seen.add(u)
                urls.append(u)
                if len(urls) >= url_limit:
                    break
        return text, urls, "html"

    resolved_type: Literal["plain", "markdown"] = (
        "markdown" if content_type == "markdown" else "plain"
    )
    urls = extract_urls_from_text(raw, limit=url_limit)
    return raw, urls, resolved_type


def parse_author(author: str | None) -> tuple[str | None, str | None]:
    """Parse an author/sender string (e.g. 'Alice <alice@example.com>') into (author_name, author_handle)."""
    if not author or not author.strip():
        return None, None
    raw = author.strip()
    name, addr = parseaddr(raw)
    name = name.strip() or None
    addr = addr.strip() or None
    if addr and "@" in addr:
        return name, addr[:255]
    return raw[:255], raw[:255]


def build_content_canonical_url(
    source_type: str,
    *,
    normalized_text: str,
    title: str | None = None,
    external_id: str | None = None,
    source_url: str | None = None,
) -> tuple[str, str]:
    """Return (canonical_url, submitted_url) for a submitted content payload."""
    if source_url and source_url.strip():
        raw_url = source_url.strip()
        if not is_http_url(raw_url):
            raise FetchError("not_found", f"Unsupported source_url scheme or format: {raw_url}")
        return clean_url(raw_url), raw_url

    stype = re.sub(r"[^a-z0-9_-]+", "-", (source_type or "text").strip().lower()).strip("-") or "text"
    if external_id and external_id.strip():
        hash_input = f"external_id:{stype}:{external_id.strip()}"
    else:
        norm_title = re.sub(r"\s+", " ", (title or "").strip())
        norm_body = re.sub(r"\s+", " ", normalized_text.strip())
        hash_input = f"content:{stype}:{norm_title}\n{norm_body}"
    digest = hashlib.sha256(hash_input.encode("utf-8")).hexdigest()[:32]
    uri = f"content://{stype}/{digest}"
    return uri, uri
