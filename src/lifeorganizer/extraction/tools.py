"""Bounded toolset for the pydantic-ai extraction agent with trace recording."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

from pydantic_ai import RunContext

from lifeorganizer.extraction.base import (
    AgentTraceStep,
    CollectionSpec,
    NormalizedSourceContext,
)
from lifeorganizer.recipes import extract_schema_org_recipe
from lifeorganizer.resolution.http_safe import SsrfBlockedError, SsrfSafeHttpClient
from lifeorganizer.resolution.search import SearchClient


@dataclass
class AgentToolDeps:
    source: NormalizedSourceContext
    collections: list[CollectionSpec]
    existing_tags: list[str]
    search_client: SearchClient
    http_client: SsrfSafeHttpClient
    trace: list[AgentTraceStep] = field(default_factory=list)
    _turn_counter: int = 0

    def record(self, tool: str, args_summary: str, result_summary: str, start_ts: float) -> None:
        self._turn_counter += 1
        self.trace.append(
            AgentTraceStep(
                turn=self._turn_counter,
                tool=tool,
                args_summary=args_summary[:240],
                result_summary=result_summary[:300],
                duration_ms=int((time.perf_counter() - start_ts) * 1000),
            )
        )


def list_collections_and_instructions(ctx: RunContext[AgentToolDeps]) -> str:
    """List all top-level collections, descriptions, custom extraction instructions, and resolution modes."""
    t0 = time.perf_counter()
    lines = []
    for c in ctx.deps.collections:
        lines.append(
            f"- {c.slug} ({c.name}) [mode={c.source_resolution_mode}]: "
            f"{c.description or ''} | Instructions: {c.extraction_instructions or '(default)'}"
        )
    out = "\n".join(lines) or "(no collections)"
    ctx.deps.record("list_collections_and_instructions", "", f"{len(lines)} collections", t0)
    return out


def search_existing_tags(
    ctx: RunContext[AgentToolDeps], collection_slug: str = "", query: str = ""
) -> list[str]:
    """Search existing sub-tags to encourage consistent reuse over near-duplicates."""
    t0 = time.perf_counter()
    q = query.strip().lower()
    matches = [t for t in ctx.deps.existing_tags if (not q or q in t.lower())][:30]
    ctx.deps.record(
        "search_existing_tags",
        f"collection={collection_slug!r}, query={query!r}",
        f"{len(matches)} tags",
        t0,
    )
    return matches


def read_transcript_slice(
    ctx: RunContext[AgentToolDeps], start_sec: float = 0.0, end_sec: float = 300.0
) -> str:
    """Read a timestamped slice of the video transcript between start_sec and end_sec."""
    t0 = time.perf_counter()
    segs = ctx.deps.source.transcript_segments
    if segs:
        selected = [
            f"[{int(s.start_sec)}s] {s.text}"
            for s in segs
            if s.start_sec >= start_sec and s.start_sec <= end_sec
        ]
        out = "\n".join(selected)[:6000] if selected else "(no transcript segments in range)"
    else:
        txt = ctx.deps.source.transcript_text or ""
        start_idx = max(0, int(start_sec * 15))
        end_idx = max(start_idx + 1000, int(end_sec * 15))
        out = txt[start_idx:end_idx][:6000] or "(no transcript available)"
    ctx.deps.record(
        "read_transcript_slice",
        f"{start_sec:.0f}s..{end_sec:.0f}s",
        f"{len(out)} chars",
        t0,
    )
    return out


def search_transcript(ctx: RunContext[AgentToolDeps], query: str) -> str:
    """Search the transcript for a keyword or phrase and return matching timestamped snippets."""
    t0 = time.perf_counter()
    q = query.strip().lower()
    hits: list[str] = []
    if ctx.deps.source.transcript_segments:
        for seg in ctx.deps.source.transcript_segments:
            if q in seg.text.lower():
                hits.append(f"[{int(seg.start_sec)}s] {seg.text}")
            if len(hits) >= 15:
                break
    elif ctx.deps.source.transcript_text:
        for line in ctx.deps.source.transcript_text.splitlines():
            if q in line.lower():
                hits.append(line[:250])
            if len(hits) >= 15:
                break
    out = "\n".join(hits) if hits else f"(no transcript matches for {query!r})"
    ctx.deps.record("search_transcript", f"query={query!r}", f"{len(hits)} hits", t0)
    return out


def read_source_text(
    ctx: RunContext[AgentToolDeps], offset_chars: int = 0, max_chars: int = 6000
) -> str:
    """Read a character slice of the full source body / email / caption text starting at offset_chars."""
    t0 = time.perf_counter()
    body = ctx.deps.source.caption_text or ""
    start = max(0, offset_chars)
    length = min(max(max_chars, 500), 12000)
    chunk = body[start : start + length]
    out = chunk or "(no more source text at this offset)"
    ctx.deps.record(
        "read_source_text",
        f"offset={start}, max={length}",
        f"{len(chunk)} chars (total={len(body)})",
        t0,
    )
    return out


def read_comments(
    ctx: RunContext[AgentToolDeps], filter: str = "pinned_or_top", limit: int = 20
) -> str:
    """Read comments from the post/video (filter: pinned_or_top | first | author | all). Preserves full recipe/ingredient text up to 4000 chars per comment."""
    t0 = time.perf_counter()
    comments = ctx.deps.source.comments
    if filter == "author":
        chosen = [c for c in comments if c.is_author_reply or c.is_pinned]
    elif filter == "first":
        chosen = sorted(
            comments,
            key=lambda c: (
                c.position if c.position is not None else 9999,
                not c.is_pinned,
                not c.is_author_reply,
            ),
        )
    elif filter == "pinned_or_top":
        chosen = sorted(
            comments,
            key=lambda c: (
                not c.is_pinned,
                not c.is_author_reply,
                not (c.position is not None and c.position < 3),
                -(c.likes or 0),
                c.position if c.position is not None else 9999,
            ),
        )
    else:
        chosen = list(comments)
    chosen = chosen[: min(max(limit, 1), 50)]
    lines: list[str] = []
    total_chars = 0
    for c in chosen:
        badges = []
        if c.is_pinned:
            badges.append("PINNED")
        if c.is_author_reply:
            badges.append("AUTHOR")
        if c.position is not None and c.position < 3:
            badges.append(f"FIRST#{c.position + 1}")
        prefix = (" ".join(badges) + " ") if badges else ""
        entry = f"- [{prefix}{c.author or 'anon'} | likes={c.likes or 0}]: {c.text[:4000]}"
        if total_chars + len(entry) > 16000 and lines:
            break
        lines.append(entry)
        total_chars += len(entry)
    out = "\n".join(lines) or "(no comments available)"
    ctx.deps.record("read_comments", f"filter={filter}, limit={limit}", f"{len(lines)} comments", t0)
    return out


async def search_github_repos(ctx: RunContext[AgentToolDeps], query: str) -> str:
    """Search GitHub repositories using a SHORT query (1-3 words, just the repo/library name, e.g. 'TokenEconomizer' or 'org:microsoft TokenEconomizer'). Avoid stuffing long descriptions or words like 'plugin'/'AI coding agent' because GitHub requires every word to match."""
    t0 = time.perf_counter()
    hits = await ctx.deps.search_client.search_github_repos(query, limit=5)
    out = (
        "\n".join(
            f"- {h.title} ({h.url}) [stars={h.stars}, lang={h.language}]: {h.snippet[:200]}"
            for h in hits
        )
        or "(no GitHub repos found)"
    )
    ctx.deps.record("search_github_repos", f"query={query!r}", f"{len(hits)} repos", t0)
    return out


async def web_search(ctx: RunContext[AgentToolDeps], query: str) -> str:
    """Search the web for official project homepages, documentation, or cited primary sources."""
    t0 = time.perf_counter()
    hits = await ctx.deps.search_client.web_search(query, limit=5)
    out = (
        "\n".join(f"- {h.title} ({h.url}): {h.snippet[:220]}" for h in hits)
        or "(no web results found)"
    )
    ctx.deps.record("web_search", f"query={query!r}", f"{len(hits)} hits", t0)
    return out


async def fetch_url(ctx: RunContext[AgentToolDeps], url: str) -> str:
    """Safely fetch a public URL (following redirects) to inspect READMEs, project pages, or Linktree trails."""
    t0 = time.perf_counter()
    try:
        resp = await ctx.deps.http_client.get(url)
    except SsrfBlockedError as exc:
        ctx.deps.record("fetch_url", f"url={url!r}", f"blocked: {exc}", t0)
        return f"BLOCKED: {exc}"
    except Exception as exc:
        ctx.deps.record("fetch_url", f"url={url!r}", f"error: {type(exc).__name__}", t0)
        return f"ERROR fetching {url}: {exc}"

    final_url = str(resp.url)
    if resp.status_code >= 400:
        ctx.deps.record("fetch_url", f"url={url!r}", f"HTTP {resp.status_code}", t0)
        return f"HTTP {resp.status_code} at {final_url}"

    text_body = resp.text
    schema_recipe = extract_schema_org_recipe(text_body, final_url)
    if schema_recipe is not None:
        r_parts: list[str] = []
        if schema_recipe.get("name"):
            r_parts.append(f"Recipe: {schema_recipe['name']}")
        if schema_recipe.get("recipe_yield"):
            r_parts.append(f"Yield: {schema_recipe['recipe_yield']}")
        if schema_recipe.get("prep_time_minutes") or schema_recipe.get("cook_time_minutes") or schema_recipe.get("total_time_minutes"):
            r_parts.append(
                f"Times: prep={schema_recipe.get('prep_time_minutes')}m "
                f"cook={schema_recipe.get('cook_time_minutes')}m "
                f"total={schema_recipe.get('total_time_minutes')}m"
            )
        if schema_recipe.get("ingredients"):
            r_parts.append(
                "Ingredients:\n" + "\n".join(f"- {i}" for i in schema_recipe["ingredients"])
            )
        if schema_recipe.get("instructions"):
            r_parts.append(
                "Instructions:\n"
                + "\n".join(
                    f"{idx}. {s}" for idx, s in enumerate(schema_recipe["instructions"], start=1)
                )
            )
        if schema_recipe.get("nutrition"):
            r_parts.append(
                "Nutrition: " + ", ".join(f"{k}={v}" for k, v in schema_recipe["nutrition"].items())
            )
        snippet = "\n\n".join(r_parts)[:8000]
        ctx.deps.record("fetch_url", f"url={url!r}", f"HTTP {resp.status_code} (schema.org Recipe)", t0)
        return f"Final URL: {final_url}\nHTTP {resp.status_code}\n\n{snippet}"

    try:
        import trafilatura

        extracted = trafilatura.extract(text_body, include_links=True)
        if extracted:
            text_body = extracted
    except Exception:
        text_body = re.sub(r"<[^>]+>", " ", text_body)

    snippet = re.sub(r"\s+", " ", text_body).strip()[:3000]
    ctx.deps.record("fetch_url", f"url={url!r}", f"HTTP {resp.status_code} -> {final_url}", t0)
    return f"Final URL: {final_url}\nHTTP {resp.status_code}\n\n{snippet}"
