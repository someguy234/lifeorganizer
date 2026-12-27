"""Retrieve vault/knowledge notes and answer a natural-language question with an LLM."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from lifeorganizer.config import Settings, normalize_ai_model
from lifeorganizer.db.fts import search_fts_ids_any
from lifeorganizer.db.models import Collection, KnowledgeItem, ObsidianVault
from lifeorganizer.recipes import format_recipe_markdown, parse_recipe_json, recipe_fts_text
from lifeorganizer.vaults.service import matching_items, parse_id_list, read_vault_note, vault_root
from lifeorganizer.workflows.service import slugify

logger = logging.getLogger(__name__)

ChatTurn = dict[str, str]
CompleteFn = Callable[..., str]

_MAX_HISTORY_TURNS = 20
_MAX_HISTORY_CHARS = 8000

_TOKEN_RE = re.compile(r"[A-Za-z0-9_#-]+")


class AskSearchError(RuntimeError):
    """Raised when comprehensive search cannot complete."""


def _tokens(text: str) -> list[str]:
    return [tok.lower() for tok in _TOKEN_RE.findall(text or "")]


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

    hits: list[dict[str, Any]] = []
    note_paths: dict[str, str] = {}
    if vault is not None:
        manifest = vault_root(settings, vault) / ".lifeorg" / "manifest.json"
        if manifest.is_file():
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
                note_paths = {
                    str(n.get("item_id")): str(n.get("path"))
                    for n in data.get("notes") or []
                    if n.get("item_id") and n.get("path")
                }
            except json.JSONDecodeError:
                note_paths = {}

    for idx, item in enumerate(ordered[:limit]):
        excerpt = item.summary_what
        if vault is not None and item.id in note_paths:
            try:
                note = read_vault_note(vault, settings, note_paths[item.id])
                excerpt = note[:1200]
            except Exception:  # noqa: BLE001
                excerpt = item.summary_what
        elif item.recipe_json:
            parsed_recipe = parse_recipe_json(item.recipe_json)
            if parsed_recipe is not None:
                excerpt = f"{item.summary_what}\n\n{format_recipe_markdown(parsed_recipe)}"[:1600]
        score = 1.0 - (idx * 0.04)
        hits.append(_serialize_hit(item, score=score, excerpt=excerpt))
    return hits


def _provider_and_model(settings: Settings) -> tuple[str, str]:
    raw = normalize_ai_model((settings.ai_model or "").strip())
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


def ask_knowledge(
    session: Session,
    settings: Settings,
    query: str,
    *,
    vault: ObsidianVault | None = None,
    collection: str | None = None,
    limit: int = 10,
    complete: CompleteFn | None = None,
    history: list[Any] | None = None,
) -> dict[str, Any]:
    cleaned = (query or "").strip()
    if not cleaned:
        raise AskSearchError("Query is required")
    prior = normalize_history(history)
    hits = retrieve_for_question(
        session,
        settings,
        _retrieval_query(cleaned, prior),
        vault=vault,
        collection=collection,
        limit=limit,
    )
    system, user = _build_prompt(cleaned, hits, vault_name=vault.name if vault else None)
    completer = complete or complete_with_llm
    llm_error: str | None = None
    answer: str
    try:
        try:
            answer = completer(settings, system, user, prior)
        except TypeError:
            answer = completer(settings, system, user)
        mode = "llm"
    except Exception as exc:  # noqa: BLE001 — fall back to retrieved notes
        logger.warning("LLM comprehensive search failed: %s", exc)
        llm_error = str(exc)
        mode = "retrieval"
        if hits:
            bullets = "\n".join(
                f"- {hit['title']}: {hit.get('summary_what') or ''}".rstrip() for hit in hits
            )
            answer = (
                "Comprehensive search could not reach the language model, "
                "so these are the closest matching notes:\n\n" + bullets
            )
        else:
            answer = "No matching notes were found for that question."
    return {
        "query": cleaned,
        "mode": mode,
        "answer": answer,
        "llm_error": llm_error,
        "vault_id": vault.id if vault else None,
        "vault_name": vault.name if vault else None,
        "hits": hits,
        "history": prior,
        "collection_ids": parse_id_list(vault.collection_ids_json) if vault else [],
        "tag_slugs": [slugify(s) for s in parse_id_list(vault.tag_slugs_json)] if vault else [],
    }
