"""Evaluator agent that diagnoses why a needs_review item missed information the user later fixed."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any, Literal

import httpx
from pydantic import BaseModel, Field
from pydantic_ai import Agent, RunContext
from pydantic_ai.usage import UsageLimits
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from lifeorganizer.config import Settings, normalize_ai_model
from lifeorganizer.db.models import (
    Collection,
    ExtractionEvaluation,
    IngestionJob,
    KnowledgeItem,
    SourceArtifact,
    SourcePost,
    utcnow,
)
from lifeorganizer.resolution.search import SearchClient

logger = logging.getLogger(__name__)

_GH_REPO_URL_RE = re.compile(r"https?://(?:www\.)?github\.com/([^/\s?#]+)/([^/\s?#]+)")

RootCauseCategory = Literal[
    "search_tool_failure",
    "search_query_mismatch",
    "rate_limited",
    "missed_in_source_text",
    "url_verification_rejected",
    "prompt_gap",
    "wrong_collection",
    "other",
]


class EvaluationReport(BaseModel):
    root_cause_category: RootCauseCategory = Field(
        description=(
            "Primary root cause: search_tool_failure (e.g. web_search/DDG blocked or API error), "
            "search_query_mismatch (agent searched wrong terms or repo name didn't match query), "
            "rate_limited (GitHub/search 403/429), missed_in_source_text (answer was in caption/transcript/comments), "
            "url_verification_rejected, prompt_gap, wrong_collection, or other."
        )
    )
    summary: str = Field(
        min_length=10,
        max_length=320,
        description="Concise 1-2 sentence explanation of why the initial ingestion missed what the user corrected.",
    )
    diagnosis_markdown: str = Field(
        min_length=20,
        description=(
            "Concrete, evidence-based root cause breakdown referencing the actual tool calls in agent_trace, "
            "the source text, and what your diagnostic probes found."
        ),
    )
    suggested_prompt_fix: str | None = Field(
        default=None,
        description="Specific improvement to extraction prompt or collection instructions, if applicable.",
    )
    suggested_tool_fix: str | None = Field(
        default=None,
        description="Specific improvement to search/fetch/verification tools or config (e.g. GITHUB_TOKEN, query normalization), if applicable.",
    )


@dataclass
class EvaluatorDeps:
    settings: Settings
    evidence: list[dict[str, Any]] = field(default_factory=list)
    transport: httpx.AsyncBaseTransport | None = None


_SYSTEM_PROMPT = """You are LifeOrganizer's Extraction Evaluator Agent.

A user just manually reviewed and corrected a `needs_review` KnowledgeItem that our ingestion pipeline previously extracted.
Your job is to diagnose **why** the initial ingestion missed or got wrong what the user had to fix, so the user can harden the ingestion prompts, workflow settings, and tools over time.

Guidelines:
1. Carefully inspect the user's before/after changes, the source post (caption, transcript, comments), and the initial ingestion job's `agent_trace` (every tool call, arguments, result count, and duration).
2. Use your diagnostic probe tools when a URL/repo was missed:
   - Call `inspect_corrected_url` on a newly supplied `source_url` (especially GitHub repos) to see its real name, description, topics, stars, and creation date.
   - Call `probe_github_search` with 1-2 queries (e.g., the query the original agent tried, and a better query) to see the actual HTTP status code, rate-limit remaining, and whether GitHub actually returns the repo.
   - Call `probe_web_search` if web search returned 0 hits to check which provider is active and whether it's being blocked or returning empty results.
3. Be concrete and honest. Distinguish between:
   - Tool/infra issues (e.g. GitHub unauthenticated rate limit 403, DuckDuckGo HTML returning 0 hits / bot-blocked, missing GITHUB_TOKEN or BRAVE_SEARCH_API_KEY)
   - Query formulation issues (e.g. agent searched `"RIP GPT"` instead of `rip-gpt-6.3-astra` or didn't try hyphenated/slugified repo names)
   - Source reading issues (e.g. URL was in comments/transcript and agent didn't read them)
   - Prompt/instruction gaps
4. Give crisp, actionable `suggested_prompt_fix` and/or `suggested_tool_fix` recommendations. Leave either null if not relevant.
"""


def _build_evaluator_agent(model_name: str) -> Agent[EvaluatorDeps, EvaluationReport]:
    agent: Agent[EvaluatorDeps, EvaluationReport] = Agent(
        normalize_ai_model(model_name),
        deps_type=EvaluatorDeps,
        output_type=EvaluationReport,
        system_prompt=_SYSTEM_PROMPT,
    )

    @agent.tool
    async def probe_github_search(ctx: RunContext[EvaluatorDeps], query: str) -> str:
        """Run a live GitHub repo search and return HTTP status, rate limit, total_count, and top 5 matches."""
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "LifeOrganizer-Evaluator/0.1",
        }
        if ctx.deps.settings.github_token:
            headers["Authorization"] = f"Bearer {ctx.deps.settings.github_token}"
        try:
            async with httpx.AsyncClient(timeout=10.0, transport=ctx.deps.transport) as client:
                resp = await client.get(
                    "https://api.github.com/search/repositories",
                    params={"q": query, "per_page": 5},
                    headers=headers,
                )
            rate_rem = resp.headers.get("x-ratelimit-remaining")
            if resp.status_code != 200:
                record = {
                    "probe": "github_search",
                    "query": query,
                    "status_code": resp.status_code,
                    "rate_limit_remaining": rate_rem,
                    "body_snippet": resp.text[:250],
                }
                ctx.deps.evidence.append(record)
                return json.dumps(record)

            data = resp.json()
            top = [
                {
                    "full_name": it.get("full_name"),
                    "stars": it.get("stargazers_count"),
                    "description": (it.get("description") or "")[:120],
                    "url": it.get("html_url"),
                }
                for it in (data.get("items") or [])[:5]
            ]
            record = {
                "probe": "github_search",
                "query": query,
                "status_code": 200,
                "rate_limit_remaining": rate_rem,
                "total_count": data.get("total_count", 0),
                "top_hits": top,
            }
            ctx.deps.evidence.append(record)
            return json.dumps(record)
        except Exception as exc:
            record = {"probe": "github_search", "query": query, "error": str(exc)[:200]}
            ctx.deps.evidence.append(record)
            return json.dumps(record)

    @agent.tool
    async def probe_web_search(ctx: RunContext[EvaluatorDeps], query: str) -> str:
        """Run LifeOrganizer's configured WebSearchClient and report active provider and hit count."""
        provider = (
            "brave"
            if ctx.deps.settings.brave_search_api_key
            else "tavily"
            if ctx.deps.settings.tavily_api_key
            else "duckduckgo_html"
        )
        client = SearchClient(
            brave_api_key=ctx.deps.settings.brave_search_api_key,
            tavily_api_key=ctx.deps.settings.tavily_api_key,
            transport=ctx.deps.transport,
        )
        try:
            hits = await client.web_search(query, limit=5)
            record = {
                "probe": "web_search",
                "provider": provider,
                "query": query,
                "hit_count": len(hits),
                "top_hits": [{"title": h.title[:100], "url": h.url} for h in hits[:5]],
            }
            ctx.deps.evidence.append(record)
            return json.dumps(record)
        except Exception as exc:
            record = {"probe": "web_search", "provider": provider, "query": query, "error": str(exc)[:200]}
            ctx.deps.evidence.append(record)
            return json.dumps(record)

    @agent.tool
    async def inspect_corrected_url(ctx: RunContext[EvaluatorDeps], url: str) -> str:
        """Inspect a user-provided URL (especially GitHub repos) to understand its real metadata."""
        m = _GH_REPO_URL_RE.match(url.strip())
        if m:
            owner, repo = m.group(1), m.group(2).removesuffix(".git")
            headers = {
                "Accept": "application/vnd.github+json",
                "User-Agent": "LifeOrganizer-Evaluator/0.1",
            }
            if ctx.deps.settings.github_token:
                headers["Authorization"] = f"Bearer {ctx.deps.settings.github_token}"
            try:
                async with httpx.AsyncClient(timeout=10.0, transport=ctx.deps.transport) as client:
                    resp = await client.get(
                        f"https://api.github.com/repos/{owner}/{repo}",
                        headers=headers,
                    )
                if resp.status_code != 200:
                    record = {
                        "probe": "inspect_github_repo",
                        "url": url,
                        "status_code": resp.status_code,
                        "body_snippet": resp.text[:200],
                    }
                    ctx.deps.evidence.append(record)
                    return json.dumps(record)
                d = resp.json()
                record = {
                    "probe": "inspect_github_repo",
                    "full_name": d.get("full_name"),
                    "description": d.get("description"),
                    "topics": d.get("topics") or [],
                    "stars": d.get("stargazers_count"),
                    "created_at": d.get("created_at"),
                    "pushed_at": d.get("pushed_at"),
                    "archived": d.get("archived"),
                    "language": d.get("language"),
                }
                ctx.deps.evidence.append(record)
                return json.dumps(record)
            except Exception as exc:
                record = {"probe": "inspect_github_repo", "url": url, "error": str(exc)[:200]}
                ctx.deps.evidence.append(record)
                return json.dumps(record)

        try:
            async with httpx.AsyncClient(
                timeout=10.0, follow_redirects=True, transport=ctx.deps.transport
            ) as client:
                resp = await client.get(url)
            title_m = re.search(r"<title[^>]*>(.*?)</title>", resp.text[:8000], re.IGNORECASE | re.DOTALL)
            record = {
                "probe": "inspect_url",
                "url": url,
                "final_url": str(resp.url),
                "status_code": resp.status_code,
                "title": title_m.group(1).strip()[:160] if title_m else None,
            }
            ctx.deps.evidence.append(record)
            return json.dumps(record)
        except Exception as exc:
            record = {"probe": "inspect_url", "url": url, "error": str(exc)[:200]}
            ctx.deps.evidence.append(record)
            return json.dumps(record)

    return agent


def _load_evaluation_context(session: Session, eval_id: str) -> dict[str, Any] | None:
    ev = session.get(ExtractionEvaluation, eval_id)
    if ev is None:
        return None
    item = session.get(KnowledgeItem, ev.knowledge_item_id)
    if item is None:
        return None

    collection = session.get(Collection, item.collection_id)
    source_post = session.get(SourcePost, ev.source_post_id) if ev.source_post_id else None
    job = session.get(IngestionJob, ev.ingestion_job_id) if ev.ingestion_job_id else None

    if job is None and item.source_post_id:
        job = session.scalar(
            select(IngestionJob)
            .where(IngestionJob.source_post_id == item.source_post_id)
            .order_by(IngestionJob.created_at.desc())
            .limit(1)
        )

    artifacts_preview: list[dict[str, str]] = []
    if item.source_post_id:
        arts = list(
            session.scalars(
                select(SourceArtifact).where(SourceArtifact.source_post_id == item.source_post_id)
            ).all()
        )
        for a in arts:
            artifacts_preview.append(
                {
                    "type": a.artifact_type,
                    "text_preview": (a.content_text or "")[:1500],
                }
            )

    return {
        "eval_id": ev.id,
        "changes": json.loads(ev.changes_json or "{}"),
        "item": {
            "id": item.id,
            "title": item.title,
            "source_url": item.source_url,
            "source_url_confidence": item.source_url_confidence,
            "candidate_urls": json.loads(item.candidate_urls_json or "[]"),
            "summary_what": item.summary_what,
            "summary_good_for": item.summary_good_for,
            "collection_slug": collection.slug if collection else None,
            "collection_instructions": (collection.extraction_instructions or "") if collection else "",
        },
        "source_post": (
            {
                "canonical_url": source_post.canonical_url,
                "platform": source_post.platform,
                "title": source_post.title,
                "caption_text": (source_post.caption_text or "")[:2000],
            }
            if source_post
            else None
        ),
        "artifacts": artifacts_preview,
        "ingestion_job": (
            {
                "id": job.id,
                "status": job.status,
                "extractor_backend": job.extractor_backend,
                "extractor_model": job.extractor_model,
                "error_code": job.error_code,
                "error_message": job.error_message,
                "agent_trace": json.loads(job.agent_trace_json or "[]"),
            }
            if job
            else None
        ),
    }


async def run_evaluation(
    *,
    eval_id: str,
    session_factory: sessionmaker[Session],
    settings: Settings,
    transport: httpx.AsyncBaseTransport | None = None,
    agent_override: Any | None = None,
) -> None:
    """Execute the evaluator agent for an ExtractionEvaluation row without holding a DB lock."""
    with session_factory() as session:
        ctx_data = _load_evaluation_context(session, eval_id)

    if ctx_data is None:
        return

    deps = EvaluatorDeps(settings=settings, transport=transport)
    prompt = (
        "Analyze why the initial ingestion missed or mis-extracted what the user just corrected.\n\n"
        f"Context JSON:\n```json\n{json.dumps(ctx_data, indent=2, default=str)}\n```\n\n"
        f"Environment hints: github_token_configured={bool(settings.github_token)}, "
        f"brave_search_configured={bool(settings.brave_search_api_key)}, "
        f"tavily_search_configured={bool(settings.tavily_api_key)}."
    )

    try:
        if agent_override is None:
            settings.export_provider_env()
        agent = agent_override or _build_evaluator_agent(settings.ai_model)
        result = await agent.run(
            prompt,
            deps=deps,
            usage_limits=UsageLimits(request_limit=8, tool_calls_limit=12),
        )
        report: EvaluationReport = result.output

        with session_factory() as session:
            ev = session.get(ExtractionEvaluation, eval_id)
            if ev is not None:
                ev.status = "completed"
                ev.root_cause_category = report.root_cause_category
                ev.summary = report.summary
                ev.diagnosis_markdown = report.diagnosis_markdown
                ev.suggested_prompt_fix = report.suggested_prompt_fix
                ev.suggested_tool_fix = report.suggested_tool_fix
                ev.evidence_json = json.dumps(deps.evidence)
                ev.error_message = None
                ev.completed_at = utcnow()
                session.commit()
    except Exception as exc:
        logger.exception("Evaluator agent failed for evaluation %s", eval_id)
        with session_factory() as session:
            ev = session.get(ExtractionEvaluation, eval_id)
            if ev is not None:
                ev.status = "failed"
                ev.evidence_json = json.dumps(deps.evidence)
                ev.error_message = str(exc)[:1000]
                ev.completed_at = utcnow()
                session.commit()
