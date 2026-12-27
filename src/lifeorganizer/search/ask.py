"""Retrieve vault/knowledge notes and answer natural-language questions with an agentic LLM."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import time
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx
from pydantic_ai import Agent, RunContext, UsageLimits
from pydantic_ai.exceptions import UsageLimitExceeded
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    UserPromptPart,
)
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from lifeorganizer.config import Settings, normalize_ai_model
from lifeorganizer.db.fts import extract_query_keywords, search_fts_ids_any
from lifeorganizer.db.models import Collection, KnowledgeItem, ObsidianVault
from lifeorganizer.recipes import format_recipe_markdown, parse_recipe_json, recipe_fts_text
from lifeorganizer.vaults.service import matching_items, parse_id_list, read_vault_note, vault_root
from lifeorganizer.workflows.service import slugify

logger = logging.getLogger(__name__)

ChatTurn = dict[str, str]
CompleteFn = Callable[..., str]

_MAX_HISTORY_TURNS = 20
_MAX_HISTORY_CHARS = 8000
_ASK_REQUEST_LIMIT = 10
_ASK_TOOL_CALLS_LIMIT = 14
_MAX_DETAIL_CHARS = 12000

_TOKEN_RE = re.compile(r"[A-Za-z0-9_#-]+")
_ITEM_LINK_RE = re.compile(r"#item-([A-Za-z0-9_-]+)")
_STREAM_END = object()


class AskSearchError(RuntimeError):
    """Raised when comprehensive search cannot complete."""


def _tokens(text: str) -> list[str]:
    return [tok.lower() for tok in extract_query_keywords(text or "")]


def _item_blob(item: KnowledgeItem) -> str:
    tags = " ".join(t.name for t in (item.tags or []))
    themes = item.themes_json or ""
    parts = [
        item.title,
        item.topic or "",
        item.summary_what,
        item.summary_good_for,
        item.details_markdown or "",
        item.user_notes or "",
        tags,
        themes,
        item.provenance_quote or "",
    ]
    if item.source_post is not None:
        parts.extend(
            [
                item.source_post.title or "",
                item.source_post.caption_text or "",
                item.source_post.author_handle or "",
            ]
        )
    if item.collection is not None:
        parts.append(item.collection.name)
    recipe_text = recipe_fts_text(parse_recipe_json(item.recipe_json))
    if recipe_text:
        parts.append(recipe_text)
    return " ".join(parts)


def _overlap_score(query_tokens: list[str], blob: str) -> float:
    if not query_tokens:
        return 0.0
    hay = blob.lower()
    hits = sum(1 for tok in query_tokens if tok in hay)
    return hits / len(query_tokens)


def _serialize_hit(item: KnowledgeItem, *, score: float, excerpt: str) -> dict[str, Any]:
    return {
        "id": item.id,
        "title": item.title,
        "collection_slug": item.collection.slug if item.collection else "",
        "collection_name": item.collection.name if item.collection else "",
        "summary_what": item.summary_what,
        "summary_good_for": item.summary_good_for,
        "source_url": item.source_url,
        "tags": [t.name for t in (item.tags or [])],
        "score": round(score, 4),
        "excerpt": excerpt,
    }


def _scope_items(
    session: Session,
    *,
    vault: ObsidianVault | None,
    collection: str | None,
) -> list[KnowledgeItem]:
    if vault is not None:
        items = matching_items(session, vault)
    else:
        stmt = (
            select(KnowledgeItem)
            .options(
                selectinload(KnowledgeItem.tags),
                selectinload(KnowledgeItem.collection),
                selectinload(KnowledgeItem.source_post),
            )
            .where(KnowledgeItem.review_status != "archived")
        )
        items = list(session.scalars(stmt).all())
    if collection:
        col = session.scalar(
            select(Collection).where((Collection.slug == collection) | (Collection.id == collection))
        )
        if col is None:
            return []
        items = [item for item in items if item.collection_id == col.id]
    return items


def _vault_note_paths(settings: Settings, vault: ObsidianVault | None) -> dict[str, str]:
    if vault is None:
        return {}
    manifest = vault_root(settings, vault) / ".lifeorg" / "manifest.json"
    if not manifest.is_file():
        return {}
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
        return {
            str(n.get("item_id")): str(n.get("path"))
            for n in data.get("notes") or []
            if n.get("item_id") and n.get("path")
        }
    except json.JSONDecodeError:
        return {}


def _item_excerpt(
    item: KnowledgeItem,
    *,
    settings: Settings,
    vault: ObsidianVault | None,
    note_paths: dict[str, str],
    max_chars: int = 1600,
) -> str:
    if vault is not None and item.id in note_paths:
        try:
            note = read_vault_note(vault, settings, note_paths[item.id])
            return note[:max_chars]
        except Exception:  # noqa: BLE001
            return item.summary_what
    if item.recipe_json:
        parsed_recipe = parse_recipe_json(item.recipe_json)
        if parsed_recipe is not None:
            return f"{item.summary_what}\n\n{format_recipe_markdown(parsed_recipe)}"[:max_chars]
    return item.summary_what


def _full_item_document(
    item: KnowledgeItem,
    *,
    settings: Settings,
    vault: ObsidianVault | None,
    note_paths: dict[str, str],
) -> str:
    """Render full, untruncated details of a knowledge item for deep inspection."""
    lines = [
        f"# {item.title}",
        f"ID: {item.id}",
        f"Collection: {item.collection.name if item.collection else ''} ({item.collection.slug if item.collection else ''})",
        f"Type: {item.item_type} | Favorite: {'yes' if item.is_favorite else 'no'}",
        f"Tags: {', '.join(t.name for t in (item.tags or [])) or '(none)'}",
        f"Source URL: {item.source_url or 'n/a'}",
    ]
    if item.topic and item.topic != item.title:
        lines.append(f"Topic: {item.topic}")
    lines.append(f"Summary (What): {item.summary_what}")
    if item.summary_good_for:
        lines.append(f"Good for: {item.summary_good_for}")

    if vault is not None and item.id in note_paths:
        try:
            note = read_vault_note(vault, settings, note_paths[item.id])
            lines.append("")
            lines.append("## Vault Note")
            lines.append(note[:_MAX_DETAIL_CHARS])
            return "\n".join(lines)
        except Exception:  # noqa: BLE001
            pass

    parsed_recipe = parse_recipe_json(item.recipe_json)
    if parsed_recipe is not None:
        lines.append("")
        lines.append(format_recipe_markdown(parsed_recipe))
    elif item.details_markdown:
        lines.append("")
        lines.append("## Details")
        lines.append(item.details_markdown)

    if item.user_notes:
        lines.append("")
        lines.append("## User Notes")
        lines.append(item.user_notes)

    if item.provenance_quote:
        lines.append("")
        lines.append(f"Provenance quote: {item.provenance_quote}")

    return "\n".join(lines)[:_MAX_DETAIL_CHARS]


def _compact_item_card(item: KnowledgeItem) -> str:
    """Render a compact one-item card for scanning dozens of candidates cheaply."""
    col_slug = item.collection.slug if item.collection else ""
    tags = ", ".join(t.name for t in (item.tags or [])[:10])
    meta_bits = [f"collection={col_slug}"]
    if item.item_type and item.item_type != "other":
        meta_bits.append(f"type={item.item_type}")
    parsed_recipe = parse_recipe_json(item.recipe_json)
    if parsed_recipe is not None:
        if parsed_recipe.is_cocktail:
            meta_bits.append("drink/cocktail")
        if parsed_recipe.course:
            meta_bits.append(f"course={parsed_recipe.course}")
        if parsed_recipe.cuisine:
            meta_bits.append(f"cuisine={parsed_recipe.cuisine}")
        total_min = _recipe_total_minutes(parsed_recipe)
        if total_min is not None:
            meta_bits.append(f"time={total_min}m")
    if item.is_favorite:
        meta_bits.append("favorite")

    header = f"- [id={item.id}] {item.title} ({'; '.join(meta_bits)})"
    parts = [header]
    if tags:
        parts.append(f"  Tags: {tags}")
    summary = (item.summary_what or "").strip().replace("\n", " ")
    if summary:
        parts.append(f"  Summary: {summary[:220]}")
    good_for = (item.summary_good_for or "").strip().replace("\n", " ")
    if good_for:
        parts.append(f"  Good for: {good_for[:160]}")
    return "\n".join(parts)


def _recipe_total_minutes(recipe: Any) -> int | None:
    if recipe is None:
        return None
    if recipe.total_time_minutes is not None:
        return recipe.total_time_minutes
    prep = recipe.prep_time_minutes or 0
    cook = recipe.cook_time_minutes or 0
    return (prep + cook) if (prep + cook) > 0 else None


def retrieve_for_question(
    session: Session,
    settings: Settings,
    query: str,
    *,
    vault: ObsidianVault | None = None,
    collection: str | None = None,
    limit: int = 10,
) -> list[dict[str, Any]]:
    scoped = _scope_items(session, vault=vault, collection=collection)
    if not scoped:
        return []
    scoped_ids = {item.id for item in scoped}
    by_id = {item.id: item for item in scoped}
    query_tokens = _tokens(query)

    ranked_ids: list[str] = []
    seen: set[str] = set()
    for item_id in search_fts_ids_any(session, query, limit=200):
        if item_id in scoped_ids and item_id not in seen:
            ranked_ids.append(item_id)
            seen.add(item_id)

    scored: list[tuple[float, KnowledgeItem]] = []
    for item in scoped:
        overlap = _overlap_score(query_tokens, _item_blob(item))
        fts_boost = 0.35 if item.id in seen else 0.0
        score = overlap + fts_boost
        if score > 0:
            scored.append((score, item))
    scored.sort(key=lambda pair: (-pair[0], pair[1].title.lower()))

    ordered: list[KnowledgeItem] = []
    used: set[str] = set()
    for item_id in ranked_ids:
        item = by_id[item_id]
        ordered.append(item)
        used.add(item.id)
        if len(ordered) >= limit:
            break
    if len(ordered) < limit:
        for _, item in scored:
            if item.id in used:
                continue
            ordered.append(item)
            used.add(item.id)
            if len(ordered) >= limit:
                break

    note_paths = _vault_note_paths(settings, vault)
    hits: list[dict[str, Any]] = []
    for idx, item in enumerate(ordered[:limit]):
        excerpt = _item_excerpt(item, settings=settings, vault=vault, note_paths=note_paths)
        score = 1.0 - (idx * 0.04)
        hits.append(_serialize_hit(item, score=score, excerpt=excerpt))
    return hits


def _provider_and_model(settings: Settings, *, model_override: str | None = None) -> tuple[str, str]:
    raw = normalize_ai_model((model_override or settings.effective_ask_model or "").strip())
    if ":" in raw:
        provider, model = raw.split(":", 1)
        provider_lower = provider.lower()
        if provider_lower in {"google", "google-gla", "gemini", "google-interactions"}:
            return "google", model
        if provider_lower in {"openai", "openai-chat", "openai-responses"}:
            return "openai", model
        return provider_lower, model
    if settings.anthropic_api_key:
        return "anthropic", raw or "claude-sonnet-4-5"
    if settings.effective_google_api_key:
        return "google", raw or "gemini-helium"
    return "openai", raw or "gpt-4.1-mini"


def resolve_ask_model(settings: Settings) -> str:
    """Return the normalized provider:model string used for Ask search."""
    provider, model = _provider_and_model(settings)
    return f"{provider}:{model}"


def _ensure_provider_credentials(settings: Settings, model_str: str) -> None:
    provider, _ = _provider_and_model(settings, model_override=model_str)
    if provider == "anthropic":
        if not settings.anthropic_api_key:
            raise AskSearchError("ANTHROPIC_API_KEY is required for comprehensive search")
        os.environ["ANTHROPIC_API_KEY"] = settings.anthropic_api_key
    elif provider == "google":
        api_key = settings.effective_google_api_key
        if not api_key:
            raise AskSearchError(
                "GOOGLE_API_KEY (or GEMINI_API_KEY) is required for comprehensive search"
            )
        if settings.google_api_key:
            os.environ["GOOGLE_API_KEY"] = settings.google_api_key
        if settings.gemini_api_key:
            os.environ["GEMINI_API_KEY"] = settings.gemini_api_key
    elif provider == "openai":
        if not settings.openai_api_key:
            raise AskSearchError("OPENAI_API_KEY is required for comprehensive search")
        os.environ["OPENAI_API_KEY"] = settings.openai_api_key


def _llm_error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except json.JSONDecodeError:
        return response.text.strip() or f"HTTP {response.status_code}"
    error = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(error, dict) and error.get("message"):
        return str(error["message"])
    return response.text.strip() or f"HTTP {response.status_code}"


def _openai_message_text(data: dict[str, Any]) -> str:
    message = ((data.get("choices") or [{}])[0]).get("message") or {}
    content = message.get("content")
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                parts.append(str(part.get("text") or ""))
        return "".join(parts).strip()
    return ""


def _google_message_text(data: dict[str, Any]) -> str:
    candidates = data.get("candidates") or []
    if not candidates or not isinstance(candidates[0], dict):
        return ""
    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    texts: list[str] = []
    for part in parts:
        if not isinstance(part, dict):
            continue
        if part.get("thought") is True:
            continue
        text = part.get("text")
        if isinstance(text, str):
            texts.append(text)
    return "".join(texts).strip()


def normalize_history(history: list[Any] | None) -> list[ChatTurn]:
    cleaned: list[ChatTurn] = []
    for raw in history or []:
        if isinstance(raw, dict):
            role = str(raw.get("role") or "").strip().lower()
            content = str(raw.get("content") or "").strip()
        else:
            role = str(getattr(raw, "role", "") or "").strip().lower()
            content = str(getattr(raw, "content", "") or "").strip()
        if role not in {"user", "assistant"} or not content:
            continue
        if cleaned and cleaned[-1]["role"] == role:
            cleaned[-1] = {"role": role, "content": content[:_MAX_HISTORY_CHARS]}
            continue
        if not cleaned and role != "user":
            continue
        cleaned.append({"role": role, "content": content[:_MAX_HISTORY_CHARS]})
    if cleaned and cleaned[-1]["role"] == "user":
        cleaned.pop()
    trimmed = cleaned[-_MAX_HISTORY_TURNS:]
    if trimmed and trimmed[0]["role"] != "user":
        trimmed = trimmed[1:]
    return trimmed


def _history_to_pydantic_messages(history: list[ChatTurn]) -> list[ModelMessage]:
    out: list[ModelMessage] = []
    for turn in history:
        if turn["role"] == "user":
            out.append(ModelRequest(parts=[UserPromptPart(content=turn["content"])]))
        else:
            out.append(ModelResponse(parts=[TextPart(content=turn["content"])]))
    return out


def _retrieval_query(query: str, history: list[ChatTurn]) -> str:
    prior_users = [turn["content"] for turn in history if turn["role"] == "user"][-3:]
    parts = [part for part in [*prior_users, query] if part]
    return " ".join(parts)


def complete_with_llm(
    settings: Settings,
    system: str,
    user: str,
    history: list[ChatTurn] | None = None,
) -> str:
    provider, model = _provider_and_model(settings)
    timeout = httpx.Timeout(60.0)
    prior = normalize_history(history)
    if provider == "anthropic":
        if not settings.anthropic_api_key:
            raise AskSearchError("ANTHROPIC_API_KEY is required for comprehensive search")
        with httpx.Client(timeout=timeout) as client:
            res = client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": settings.anthropic_api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json={
                    "model": model,
                    "max_tokens": 2000,
                    "system": system,
                    "messages": [*prior, {"role": "user", "content": user}],
                },
            )
            if res.is_error:
                raise AskSearchError(f"Anthropic request failed: {_llm_error_detail(res)}")
            data = res.json()
            parts = data.get("content") or []
            text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
            if not text.strip():
                raise AskSearchError("The model returned an empty answer")
            return text.strip()

    if provider == "google":
        api_key = settings.effective_google_api_key
        if not api_key:
            raise AskSearchError(
                "GOOGLE_API_KEY (or GEMINI_API_KEY) is required for comprehensive search"
            )
        model_id = model.removeprefix("models/")
        contents = [
            {
                "role": "model" if turn["role"] == "assistant" else "user",
                "parts": [{"text": turn["content"]}],
            }
            for turn in prior
        ]
        contents.append({"role": "user", "parts": [{"text": user}]})
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"maxOutputTokens": 8192},
        }
        if system:
            payload["systemInstruction"] = {"parts": [{"text": system}]}
        with httpx.Client(timeout=timeout) as client:
            res = client.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent",
                headers={
                    "x-goog-api-key": api_key,
                    "content-type": "application/json",
                },
                json=payload,
            )
            if res.is_error:
                raise AskSearchError(f"Google Gemini request failed: {_llm_error_detail(res)}")
            text = _google_message_text(res.json())
            if not text:
                raise AskSearchError("The model returned an empty answer")
            return text

    if not settings.openai_api_key:
        raise AskSearchError("OPENAI_API_KEY is required for comprehensive search")
    # Newer reasoning models (gpt-5, gpt-6-luna, o-series) reject custom temperature
    # and the deprecated max_tokens field. Leave sampling at the model default.
    with httpx.Client(timeout=timeout) as client:
        res = client.post(
            "https://api.openai.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {settings.openai_api_key}",
                "content-type": "application/json",
            },
            json={
                "model": model,
                "max_completion_tokens": 2000,
                "messages": [
                    {"role": "system", "content": system},
                    *prior,
                    {"role": "user", "content": user},
                ],
            },
        )
        if res.is_error:
            raise AskSearchError(f"OpenAI request failed: {_llm_error_detail(res)}")
        text = _openai_message_text(res.json())
        if not text:
            raise AskSearchError("The model returned an empty answer")
        return text


def _build_prompt(query: str, hits: list[dict[str, Any]], *, vault_name: str | None) -> tuple[str, str]:
    corpus = f'the "{vault_name}" Obsidian vault' if vault_name else "the local knowledge library"
    system = (
        "You answer questions using only the provided LifeOrganizer notes. "
        "This is a conversation: use earlier turns for context and follow-up questions. "
        "Synthesize a clear, useful answer in Markdown. Cite sources by title. "
        "If the notes are insufficient, say what is missing instead of inventing facts."
    )
    blocks = []
    for i, hit in enumerate(hits, start=1):
        blocks.append(
            "\n".join(
                [
                    f"[{i}] {hit['title']} ({hit.get('collection_name') or hit.get('collection_slug')})",
                    f"Source: {hit.get('source_url') or 'n/a'}",
                    hit.get("excerpt") or hit.get("summary_what") or "",
                ]
            )
        )
    user = (
        f"Question: {query}\n\n"
        f"Corpus: {corpus}\n\n"
        "Notes:\n\n" + ("\n\n".join(blocks) if blocks else "(no matching notes)")
    )
    return system, user


# ---------------------------------------------------------------------------
# Agentic multi-turn Ask engine (pydantic-ai + read-only DB search tools)
# ---------------------------------------------------------------------------


@dataclass
class AskAgentDeps:
    session: Session
    settings: Settings
    vault: ObsidianVault | None
    pinned_collection_slug: str | None
    scoped_items: list[KnowledgeItem]
    by_id: dict[str, KnowledgeItem]
    note_paths: dict[str, str]
    collections_catalog: list[dict[str, Any]]
    trace: list[dict[str, Any]] = field(default_factory=list)
    seen_ids: list[str] = field(default_factory=list)
    inspected_ids: list[str] = field(default_factory=list)
    emit_event: Callable[[dict[str, Any]], Awaitable[None]] | None = None
    _step_counter: int = 0

    def _remember_seen(self, item_ids: list[str]) -> None:
        existing = set(self.seen_ids)
        for item_id in item_ids:
            if item_id not in existing:
                self.seen_ids.append(item_id)
                existing.add(item_id)

    def _remember_inspected(self, item_ids: list[str]) -> None:
        existing = set(self.inspected_ids)
        for item_id in item_ids:
            if item_id not in existing:
                self.inspected_ids.append(item_id)
                existing.add(item_id)

    async def record_step(
        self,
        tool: str,
        label: str,
        *,
        detail: str = "",
        count: int | None = None,
        start_ts: float,
    ) -> None:
        self._step_counter += 1
        step = {
            "step": self._step_counter,
            "tool": tool,
            "label": label,
            "detail": detail[:280],
            "count": count,
            "duration_ms": int((time.perf_counter() - start_ts) * 1000),
        }
        self.trace.append(step)
        if self.emit_event is not None:
            await self.emit_event({"type": "step", "step": step})

    async def emit_status(self, message: str) -> None:
        if self.emit_event is not None:
            await self.emit_event({"type": "status", "message": message})


def _build_collections_catalog(items: list[KnowledgeItem]) -> list[dict[str, Any]]:
    counts: Counter[str] = Counter()
    col_meta: dict[str, Collection] = {}
    for item in items:
        if item.collection is not None:
            counts[item.collection.slug] += 1
            col_meta[item.collection.slug] = item.collection
    catalog: list[dict[str, Any]] = []
    for slug, count in counts.most_common():
        col = col_meta[slug]
        catalog.append(
            {
                "slug": col.slug,
                "name": col.name,
                "description": (col.description or "").strip(),
                "count": count,
            }
        )
    return catalog


def _collection_display(deps: AskAgentDeps, collection_slug: str) -> str:
    norm = slugify(collection_slug)
    for entry in deps.collections_catalog:
        if entry["slug"] == norm or entry["name"].lower() == collection_slug.strip().lower():
            return entry["name"]
    return collection_slug


def _matches_collection(item: KnowledgeItem, raw_collection: str) -> bool:
    if item.collection is None:
        return False
    norm = slugify(raw_collection)
    raw_low = raw_collection.strip().lower()
    return (
        item.collection.slug == norm
        or item.collection.id == raw_collection.strip()
        or item.collection.name.lower() == raw_low
    )


async def list_tags(
    ctx: RunContext[AskAgentDeps],
    collection: str = "",
    query: str = "",
    limit: int = 80,
) -> str:
    """List available tags and item counts within the current scope (optionally filtered to a collection or tag substring).

    Call this before filtering by tags so you use exact tag slugs that actually exist in the user's library.
    """
    t0 = time.perf_counter()
    deps = ctx.deps
    col_label = _collection_display(deps, collection) if collection.strip() else "all scoped notes"
    await deps.emit_status(f"Checking tags in {col_label}…")

    items = deps.scoped_items
    if collection.strip():
        items = [it for it in items if _matches_collection(it, collection)]

    tag_counts: Counter[str] = Counter()
    tag_names: dict[str, str] = {}
    for it in items:
        for tag in it.tags or []:
            tag_counts[tag.slug] += 1
            tag_names[tag.slug] = tag.name

    q = query.strip().lower()
    entries = [
        (slug, tag_names[slug], cnt)
        for slug, cnt in tag_counts.most_common()
        if not q or q in slug or q in tag_names[slug].lower()
    ]
    clamped = max(1, min(limit, 150))
    shown = entries[:clamped]
    preview = ", ".join(f"{name} ({cnt})" for _, name, cnt in shown[:8])
    label = f"Checked tags in {col_label}" if collection.strip() else "Checked library tags"
    await deps.record_step(
        "list_tags",
        label,
        detail=preview if preview else "No matching tags",
        count=len(entries),
        start_ts=t0,
    )
    if not shown:
        return f"No tags found for {col_label}" + (f" matching {query!r}." if q else ".")
    body = ", ".join(f"{slug} ({cnt})" for slug, _, cnt in shown)
    return f"Tags in {col_label} ({len(items)} items, showing {len(shown)} of {len(entries)} tags):\n{body}"


async def search_items(
    ctx: RunContext[AskAgentDeps],
    query: str = "",
    collection: str = "",
    exclude_collections: list[str] | None = None,
    tags: list[str] | None = None,
    match_all_tags: bool = False,
    exclude_tags: list[str] | None = None,
    item_type: str = "",
    course: str = "",
    cuisine: str = "",
    ingredient: str = "",
    max_time_minutes: int | None = None,
    favorite_only: bool = False,
    limit: int = 30,
    offset: int = 0,
) -> str:
    """Search or browse saved knowledge items, returning compact metadata cards (title, collection, tags, course, summary).

    Tips:
    - Filter by `collection` slug (e.g. 'recipes', 'coding') to avoid noisy cross-collection hits.
    - Leave `query=""` to browse a collection or tag slice (up to 60 compact cards at a time) for broad or mood/vibe questions.
    - `tags` matches ANY listed tag by default (`match_all_tags=False`); set `match_all_tags=True` to require all listed tags.
    - Use `course`, `cuisine`, `ingredient`, or `max_time_minutes` for recipe queries.
    - After spotting promising items, call `get_item_details` with their IDs to read full recipes/notes before answering.
    """
    t0 = time.perf_counter()
    deps = ctx.deps

    label_parts: list[str] = []
    if collection.strip():
        label_parts.append(_collection_display(deps, collection))
    if tags:
        label_parts.append("tags: " + ", ".join(tags[:5]))
    if course.strip():
        label_parts.append(f"course: {course.strip()}")
    if cuisine.strip():
        label_parts.append(f"cuisine: {cuisine.strip()}")
    if ingredient.strip():
        label_parts.append(f"ingredient: {ingredient.strip()}")
    if max_time_minutes is not None:
        label_parts.append(f"<= {max_time_minutes}m")
    if favorite_only:
        label_parts.append("favorites")
    if query.strip():
        label_parts.append(f'"{query.strip()[:48]}"')
    scope_desc = " · ".join(label_parts) if label_parts else "all scoped notes"
    await deps.emit_status(f"Searching {scope_desc}…")

    candidates = list(deps.scoped_items)

    if collection.strip():
        candidates = [it for it in candidates if _matches_collection(it, collection)]

    if exclude_collections:
        excl_cols = [c for c in exclude_collections if c and c.strip()]
        if excl_cols:
            candidates = [
                it for it in candidates if not any(_matches_collection(it, ec) for ec in excl_cols)
            ]

    if favorite_only:
        candidates = [it for it in candidates if it.is_favorite]

    if item_type.strip():
        want_type = item_type.strip().lower()
        candidates = [it for it in candidates if (it.item_type or "").lower() == want_type]

    if tags:
        want_tags = [slugify(t) for t in tags if t and t.strip()]
        want_raw = [t.strip().lower() for t in tags if t and t.strip()]
        if want_tags:
            filtered: list[KnowledgeItem] = []
            for it in candidates:
                item_tag_slugs = {t.slug for t in (it.tags or [])}
                item_tag_names = {t.name.lower() for t in (it.tags or [])}
                if match_all_tags:
                    ok = all(
                        (s in item_tag_slugs or r in item_tag_names)
                        for s, r in zip(want_tags, want_raw, strict=False)
                    )
                else:
                    ok = any(
                        (s in item_tag_slugs or r in item_tag_names)
                        for s, r in zip(want_tags, want_raw, strict=False)
                    )
                if ok:
                    filtered.append(it)
            candidates = filtered

    if exclude_tags:
        excl_slugs = {slugify(t) for t in exclude_tags if t and t.strip()}
        if excl_slugs:
            candidates = [
                it
                for it in candidates
                if not any(t.slug in excl_slugs for t in (it.tags or []))
            ]

    if course.strip() or cuisine.strip() or ingredient.strip() or max_time_minutes is not None:
        want_course = course.strip().lower()
        want_cuisine = cuisine.strip().lower()
        want_ing = ingredient.strip().lower()
        filtered_recipes: list[KnowledgeItem] = []
        for it in candidates:
            parsed = parse_recipe_json(it.recipe_json)
            if want_course:
                course_val = (parsed.course or "").lower() if parsed else ""
                tag_vals = " ".join(t.name.lower() for t in (it.tags or []))
                if want_course not in course_val and want_course not in tag_vals:
                    continue
            if want_cuisine:
                cuisine_val = (parsed.cuisine or "").lower() if parsed else ""
                tag_vals = " ".join(t.name.lower() for t in (it.tags or []))
                if want_cuisine not in cuisine_val and want_cuisine not in tag_vals:
                    continue
            if want_ing:
                ing_hay = (
                    " ".join(ing.item.lower() for ing in parsed.ingredients)
                    if parsed and parsed.ingredients
                    else _item_blob(it).lower()
                )
                if want_ing not in ing_hay:
                    continue
            if max_time_minutes is not None:
                total_min = _recipe_total_minutes(parsed)
                if total_min is None or total_min > max_time_minutes:
                    continue
            filtered_recipes.append(it)
        candidates = filtered_recipes

    if query.strip():
        candidate_ids = {it.id for it in candidates}
        fts_order: dict[str, int] = {}
        for rank, item_id in enumerate(search_fts_ids_any(deps.session, query, limit=300)):
            if item_id in candidate_ids and item_id not in fts_order:
                fts_order[item_id] = rank
        q_tokens = _tokens(query)
        scored: list[tuple[float, KnowledgeItem]] = []
        for it in candidates:
            overlap = _overlap_score(q_tokens, _item_blob(it))
            if it.id in fts_order:
                fts_score = 1.0 / (1.0 + fts_order[it.id] * 0.08)
            else:
                fts_score = 0.0
            total_score = fts_score + overlap
            if total_score > 0:
                scored.append((total_score, it))
        scored.sort(key=lambda pair: (-pair[0], pair[1].title.lower()))
        ordered = [it for _, it in scored]
    else:
        ordered = sorted(
            candidates,
            key=lambda it: (not it.is_favorite, -(it.item_date.timestamp() if it.item_date else 0.0), it.title.lower()),
        )

    total_matching = len(ordered)
    clamped_limit = max(1, min(limit, 60))
    clamped_offset = max(0, offset)
    page = ordered[clamped_offset : clamped_offset + clamped_limit]
    deps._remember_seen([it.id for it in page])

    detail = (
        f"Showing {clamped_offset + 1}-{clamped_offset + len(page)} of {total_matching} matches"
        if page
        else "No matches"
    )
    await deps.record_step(
        "search_items",
        f"Searched {scope_desc}",
        detail=detail,
        count=total_matching,
        start_ts=t0,
    )

    if not page:
        return (
            f"0 matching items for {scope_desc}. "
            "Try broader tags (check `list_tags` first), clearing `query` to browse the collection, or relaxing filters."
        )

    cards = "\n".join(_compact_item_card(it) for it in page)
    return (
        f"Found {total_matching} matching items (showing {clamped_offset + 1}-{clamped_offset + len(page)}):\n\n"
        f"{cards}"
    )


async def get_item_details(ctx: RunContext[AskAgentDeps], item_ids: list[str]) -> str:
    """Fetch full, untruncated details (including full recipes, ingredients, instructions, and user notes) for specific item IDs."""
    t0 = time.perf_counter()
    deps = ctx.deps
    cleaned_ids = [i.strip() for i in (item_ids or []) if i and i.strip()][:10]
    found: list[KnowledgeItem] = []
    missing: list[str] = []
    for item_id in cleaned_ids:
        item = deps.by_id.get(item_id)
        if item is not None:
            found.append(item)
        else:
            missing.append(item_id)

    titles = [it.title for it in found]
    await deps.emit_status(
        f"Reading {len(found)} full {'note' if len(found) == 1 else 'notes'}…"
        if found
        else "Looking up requested notes…"
    )
    deps._remember_seen([it.id for it in found])
    deps._remember_inspected([it.id for it in found])

    await deps.record_step(
        "get_item_details",
        f"Read {len(found)} full {'note' if len(found) == 1 else 'notes'}",
        detail=", ".join(titles[:5]) + ("…" if len(titles) > 5 else ""),
        count=len(found),
        start_ts=t0,
    )

    if not found:
        return "None of the requested item IDs were found in the current scope."

    docs = [
        _full_item_document(
            it,
            settings=deps.settings,
            vault=deps.vault,
            note_paths=deps.note_paths,
        )
        for it in found
    ]
    out = "\n\n---\n\n".join(docs)
    if missing:
        out += f"\n\n(Not found in scope: {', '.join(missing)})"
    return out


def _build_agent_system_prompt(deps: AskAgentDeps) -> str:
    if deps.vault is not None:
        scope_line = f'Scope: STRICTLY limited to the "{deps.vault.name}" Obsidian vault ({len(deps.scoped_items)} notes).'
    elif deps.pinned_collection_slug:
        col_name = _collection_display(deps, deps.pinned_collection_slug)
        scope_line = f'Scope: STRICTLY limited to the "{col_name}" collection ({len(deps.scoped_items)} notes).'
    else:
        scope_line = f"Scope: All saved knowledge ({len(deps.scoped_items)} non-archived notes across {len(deps.collections_catalog)} collections)."

    catalog_lines = []
    for entry in deps.collections_catalog:
        desc = f" — {entry['description']}" if entry["description"] else ""
        catalog_lines.append(f"- `{entry['slug']}` ({entry['name']}): {entry['count']} items{desc}")
    catalog_block = "\n".join(catalog_lines) if catalog_lines else "(empty)"

    return (
        "You are LifeOrganizer's knowledge assistant. Answer the user's question using ONLY their saved notes, "
        "which you explore with your search tools.\n\n"
        f"{scope_line}\n\n"
        "Available collections in scope:\n"
        f"{catalog_block}\n\n"
        "Search strategy:\n"
        "1. Pick the right collection(s) first based on the catalog above (for example, search `recipes` for food recipes "
        "rather than `cocktails`, or search multiple collections when the question spans them).\n"
        "2. Use `list_tags(collection=...)` to see the exact tags used in a collection before filtering by tags.\n"
        "3. Use `search_items(...)` to scan compact cards (up to 40-60 at a time). For broad, subjective, or mood-based "
        "questions (like 'refreshing summer afternoon snacks' or 'good weekend projects'), do NOT rely solely on a long "
        "keyword string—browse the relevant collection or tag slices with `query=''` so you can judge candidates yourself!\n"
        "4. Before writing your final answer, call `get_item_details(item_ids=[...])` on your top candidates so you have "
        "the complete, untruncated ingredients, steps, links, and user notes.\n"
        "5. Never claim the library only has N notes unless you actually checked the full collection count above. "
        "If nothing matches after checking relevant collections/tags, clearly say what you checked and what is missing.\n"
        "6. Write a clear, well-structured Markdown answer. For each saved note you present or recommend, "
        "make the item's heading or title itself the Markdown link using `[Exact Title](#item-<id>)` "
        "(for example, `### [Pickled Watermelon Rind](#item-abc123)` or `1. **[Pickled Watermelon Rind](#item-abc123)**`). "
        "Do NOT add a separate 'Saved note:' or 'Link:' bullet inside the item's section, and do not repeat the same "
        "item link inside its own description."
    )


def _select_cited_hits(
    deps: AskAgentDeps,
    answer: str,
    *,
    limit: int,
) -> list[dict[str, Any]]:
    answer_low = (answer or "").lower()
    ordered_items: list[KnowledgeItem] = []
    added: set[str] = set()

    def _add(item: KnowledgeItem) -> None:
        if item.id not in added:
            ordered_items.append(item)
            added.add(item.id)

    # 1. Items explicitly linked inline via #item-<id>
    for match in _ITEM_LINK_RE.finditer(answer or ""):
        item = deps.by_id.get(match.group(1))
        if item:
            _add(item)

    # 2. Inspected items explicitly cited by title in the answer
    for item_id in deps.inspected_ids:
        item = deps.by_id.get(item_id)
        if item and item.title.lower() in answer_low:
            _add(item)

    # 3. Other seen items explicitly cited by title in the answer
    for item_id in deps.seen_ids:
        item = deps.by_id.get(item_id)
        if item and item.title.lower() in answer_low:
            _add(item)

    # 4. Remaining inspected items (in case the model paraphrased a title)
    if not ordered_items:
        for item_id in deps.inspected_ids:
            item = deps.by_id.get(item_id)
            if item:
                _add(item)

    # 5. Fallback to top seen items if nothing was inspected or matched
    if not ordered_items:
        for item_id in deps.seen_ids[:limit]:
            item = deps.by_id.get(item_id)
            if item:
                _add(item)

    hits: list[dict[str, Any]] = []
    for idx, item in enumerate(ordered_items[:limit]):
        excerpt = _item_excerpt(
            item,
            settings=deps.settings,
            vault=deps.vault,
            note_paths=deps.note_paths,
        )
        score = max(0.1, 1.0 - (idx * 0.04))
        hits.append(_serialize_hit(item, score=score, excerpt=excerpt))
    return hits


def _build_ask_agent(model: Any, system_prompt: str) -> Agent[AskAgentDeps, str]:
    return Agent(
        model,
        output_type=str,
        deps_type=AskAgentDeps,
        system_prompt=system_prompt,
        tools=[list_tags, search_items, get_item_details],
        retries=2,
    )


def _fallback_retrieval_result(
    session: Session,
    settings: Settings,
    cleaned: str,
    prior: list[ChatTurn],
    *,
    vault: ObsidianVault | None,
    collection: str | None,
    limit: int,
    model_label: str,
    llm_error: str,
    trace: list[dict[str, Any]],
    fallback_hits: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    hits = fallback_hits if fallback_hits else retrieve_for_question(
        session,
        settings,
        _retrieval_query(cleaned, prior),
        vault=vault,
        collection=collection,
        limit=limit,
    )
    if hits:
        bullets = "\n".join(
            f"- [{hit['title']}](#item-{hit['id']}): {hit.get('summary_what') or ''}".rstrip(": ")
            for hit in hits
        )
        answer = (
            "Comprehensive search could not reach the language model, "
            "so these are the closest matching notes:\n\n" + bullets
        )
    else:
        answer = "No matching notes were found for that question."
    return {
        "query": cleaned,
        "mode": "retrieval",
        "answer": answer,
        "model": model_label,
        "llm_error": llm_error,
        "vault_id": vault.id if vault else None,
        "vault_name": vault.name if vault else None,
        "hits": hits,
        "trace": trace,
        "history": prior,
        "collection_ids": parse_id_list(vault.collection_ids_json) if vault else [],
        "tag_slugs": [slugify(s) for s in parse_id_list(vault.tag_slugs_json)] if vault else [],
    }


async def ask_knowledge_stream(
    session: Session,
    settings: Settings,
    query: str,
    *,
    vault: ObsidianVault | None = None,
    collection: str | None = None,
    limit: int = 10,
    complete: CompleteFn | None = None,
    agent_model: Any | None = None,
    history: list[Any] | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Run agentic Ask search and yield live SSE-ready progress, delta, and final events."""
    cleaned = (query or "").strip()
    if not cleaned:
        raise AskSearchError("Query is required")
    prior = normalize_history(history)
    model_label = resolve_ask_model(settings) if agent_model is None else str(agent_model)

    yield {
        "type": "start",
        "model": model_label,
        "vault_name": vault.name if vault else None,
    }

    # Legacy injected `complete` callback path (used by unit tests & custom completers)
    if complete is not None:
        hits = retrieve_for_question(
            session,
            settings,
            _retrieval_query(cleaned, prior),
            vault=vault,
            collection=collection,
            limit=limit,
        )
        system, user = _build_prompt(cleaned, hits, vault_name=vault.name if vault else None)
        try:
            try:
                answer = complete(settings, system, user, prior)
            except TypeError:
                answer = complete(settings, system, user)
            result = {
                "query": cleaned,
                "mode": "llm",
                "answer": answer,
                "model": model_label,
                "llm_error": None,
                "vault_id": vault.id if vault else None,
                "vault_name": vault.name if vault else None,
                "hits": hits,
                "trace": [],
                "history": prior,
                "collection_ids": parse_id_list(vault.collection_ids_json) if vault else [],
                "tag_slugs": [slugify(s) for s in parse_id_list(vault.tag_slugs_json)]
                if vault
                else [],
            }
            if answer:
                yield {"type": "delta", "delta": answer}
            yield {"type": "done", "result": result}
            return
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM comprehensive search failed: %s", exc)
            result = _fallback_retrieval_result(
                session,
                settings,
                cleaned,
                prior,
                vault=vault,
                collection=collection,
                limit=limit,
                model_label=model_label,
                llm_error=str(exc),
                trace=[],
                fallback_hits=hits,
            )
            yield {"type": "done", "result": result}
            return

    scoped = _scope_items(session, vault=vault, collection=collection)
    if not scoped:
        result = {
            "query": cleaned,
            "mode": "llm",
            "answer": "No saved notes exist in the selected scope yet.",
            "model": model_label,
            "llm_error": None,
            "vault_id": vault.id if vault else None,
            "vault_name": vault.name if vault else None,
            "hits": [],
            "trace": [],
            "history": prior,
            "collection_ids": parse_id_list(vault.collection_ids_json) if vault else [],
            "tag_slugs": [slugify(s) for s in parse_id_list(vault.tag_slugs_json)] if vault else [],
        }
        yield {"type": "done", "result": result}
        return

    queue: asyncio.Queue[Any] = asyncio.Queue()

    async def _emit(event: dict[str, Any]) -> None:
        await queue.put(event)

    deps = AskAgentDeps(
        session=session,
        settings=settings,
        vault=vault,
        pinned_collection_slug=collection,
        scoped_items=scoped,
        by_id={it.id: it for it in scoped},
        note_paths=_vault_note_paths(settings, vault),
        collections_catalog=_build_collections_catalog(scoped),
        emit_event=_emit,
    )

    streamed_any_text = False

    async def _event_handler(_ctx: RunContext[AskAgentDeps], event_stream: Any) -> None:
        nonlocal streamed_any_text
        async for ev in event_stream:
            if isinstance(ev, PartStartEvent) and isinstance(ev.part, TextPart):
                if ev.part.content:
                    streamed_any_text = True
                    await queue.put({"type": "delta", "delta": ev.part.content})
            elif isinstance(ev, PartDeltaEvent) and isinstance(ev.delta, TextPartDelta):
                if ev.delta.content_delta:
                    streamed_any_text = True
                    await queue.put({"type": "delta", "delta": ev.delta.content_delta})
            elif isinstance(ev, FunctionToolCallEvent):
                if streamed_any_text:
                    streamed_any_text = False
                    await queue.put({"type": "reset_answer"})

    async def _run_agent_task() -> None:
        try:
            chosen_model: Any
            if agent_model is not None:
                chosen_model = agent_model
            else:
                _ensure_provider_credentials(settings, model_label)
                chosen_model = model_label

            await deps.emit_status("Planning search strategy…")
            agent = _build_ask_agent(chosen_model, _build_agent_system_prompt(deps))
            limits = UsageLimits(
                request_limit=_ASK_REQUEST_LIMIT,
                tool_calls_limit=_ASK_TOOL_CALLS_LIMIT,
            )
            message_history = _history_to_pydantic_messages(prior) if prior else None
            run_result = await agent.run(
                cleaned,
                deps=deps,
                message_history=message_history,
                usage_limits=limits,
                event_stream_handler=_event_handler,
            )
            answer = (run_result.output or "").strip()
            if not answer:
                raise AskSearchError("The model returned an empty answer")
            hits = _select_cited_hits(deps, answer, limit=limit)
            result = {
                "query": cleaned,
                "mode": "llm",
                "answer": answer,
                "model": model_label,
                "llm_error": None,
                "vault_id": vault.id if vault else None,
                "vault_name": vault.name if vault else None,
                "hits": hits,
                "trace": deps.trace,
                "history": prior,
                "collection_ids": parse_id_list(vault.collection_ids_json) if vault else [],
                "tag_slugs": [slugify(s) for s in parse_id_list(vault.tag_slugs_json)]
                if vault
                else [],
            }
            await queue.put({"type": "done", "result": result})
        except (UsageLimitExceeded, Exception) as exc:  # noqa: BLE001
            logger.warning("Agentic Ask search failed: %s", exc)
            partial_hits = _select_cited_hits(deps, "", limit=limit) if deps.seen_ids else None
            result = _fallback_retrieval_result(
                session,
                settings,
                cleaned,
                prior,
                vault=vault,
                collection=collection,
                limit=limit,
                model_label=model_label,
                llm_error=str(exc),
                trace=deps.trace,
                fallback_hits=partial_hits,
            )
            await queue.put({"type": "done", "result": result})
        finally:
            await queue.put(_STREAM_END)

    task = asyncio.create_task(_run_agent_task())
    try:
        while True:
            item = await queue.get()
            if item is _STREAM_END:
                break
            yield item
    finally:
        if not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass


async def ask_knowledge_async(
    session: Session,
    settings: Settings,
    query: str,
    *,
    vault: ObsidianVault | None = None,
    collection: str | None = None,
    limit: int = 10,
    complete: CompleteFn | None = None,
    agent_model: Any | None = None,
    history: list[Any] | None = None,
) -> dict[str, Any]:
    """Run agentic Ask search and return the final response payload."""
    final_result: dict[str, Any] | None = None
    async for event in ask_knowledge_stream(
        session,
        settings,
        query,
        vault=vault,
        collection=collection,
        limit=limit,
        complete=complete,
        agent_model=agent_model,
        history=history,
    ):
        if event.get("type") == "done":
            final_result = event["result"]
    if final_result is None:
        raise AskSearchError("Ask search completed without a final result")
    return final_result


def ask_knowledge(
    session: Session,
    settings: Settings,
    query: str,
    *,
    vault: ObsidianVault | None = None,
    collection: str | None = None,
    limit: int = 10,
    complete: CompleteFn | None = None,
    agent_model: Any | None = None,
    history: list[Any] | None = None,
) -> dict[str, Any]:
    """Synchronous wrapper for CLI, sync callers, and tests."""
    return asyncio.run(
        ask_knowledge_async(
            session,
            settings,
            query,
            vault=vault,
            collection=collection,
            limit=limit,
            complete=complete,
            agent_model=agent_model,
            history=history,
        )
    )
