"""Default bounded multi-turn tool-calling extraction agent built on pydantic-ai."""

from __future__ import annotations

from typing import Any

from pydantic_ai import Agent, UsageLimits
from pydantic_ai.exceptions import UsageLimitExceeded

from lifeorganizer.config import normalize_ai_model
from lifeorganizer.extraction.base import (
    AgentBudgetError,
    CollectionSpec,
    ExtractionResult,
    NormalizedSourceContext,
)
from lifeorganizer.extraction.prompts import (
    DEFAULT_INLINE_CAPTION_LIMIT,
    build_system_prompt,
    build_user_prompt,
)
from lifeorganizer.extraction.tools import (
    AgentToolDeps,
    fetch_url,
    list_collections_and_instructions,
    read_comments,
    read_source_text,
    read_transcript_slice,
    search_existing_tags,
    search_github_repos,
    search_transcript,
    web_search,
)
from lifeorganizer.resolution.http_safe import SsrfSafeHttpClient
from lifeorganizer.resolution.search import SearchClient
from lifeorganizer.workflows.schemas import ParsingWorkflowConfig


class PydanticAIExtractorAgent:
    """Provider-agnostic bounded tool-calling agent returning strict ExtractionResult."""

    name = "pydantic_ai"

    def __init__(
        self,
        *,
        model: Any = "anthropic:claude-sonnet-4-5",
        search_client: SearchClient | None = None,
        http_client: SsrfSafeHttpClient | None = None,
        default_max_turns: int = 20,
        default_max_tool_calls: int = 40,
    ) -> None:
        self.model = model
        self.search_client = search_client or SearchClient()
        self.http_client = http_client or SsrfSafeHttpClient()
        self.default_max_turns = default_max_turns
        self.default_max_tool_calls = default_max_tool_calls

    def _build_agent(
        self,
        *,
        model: Any,
        system_prompt: str,
        workflow: ParsingWorkflowConfig | None,
        has_transcript: bool,
        has_comments: bool,
        has_long_source_text: bool = False,
    ) -> Agent[AgentToolDeps, ExtractionResult]:
        tools: list[Any] = [
            list_collections_and_instructions,
            search_existing_tags,
            fetch_url,
        ]
        if has_transcript:
            tools.extend([read_transcript_slice, search_transcript])
        if has_long_source_text:
            tools.append(read_source_text)
        if has_comments:
            tools.append(read_comments)

        # Workflow-gated discovery tools
        res_mode = workflow.source_resolution_mode if workflow else "code_repo"
        providers = set(workflow.search_providers) if workflow else {"github", "web"}
        # If no specific workflow was pinned (pre-triage), allow GitHub/web search so mixed posts work
        if workflow is None or res_mode == "code_repo":
            if "github" in providers:
                tools.append(search_github_repos)
            if "web" in providers:
                tools.append(web_search)
        elif "web" in providers and res_mode == "explicit_only":
            tools.append(web_search)

        return Agent(
            model,
            output_type=ExtractionResult,
            deps_type=AgentToolDeps,
            system_prompt=system_prompt,
            tools=tools,
            retries=2,
        )

    async def extract(
        self,
        source: NormalizedSourceContext,
        collections: list[CollectionSpec],
        existing_tags: list[str],
        *,
        allow_auto_create_categories: bool = True,
        workflow: ParsingWorkflowConfig | None = None,
        model_override: str | None = None,
    ) -> ExtractionResult:
        override = (model_override or "").strip() or (
            workflow.model_override.strip()
            if (workflow and workflow.model_override)
            else ""
        )
        chosen_model = override if (override and isinstance(self.model, str)) else self.model
        if isinstance(chosen_model, str):
            chosen_model = normalize_ai_model(chosen_model)
        system_prompt = build_system_prompt(
            collections,
            existing_tags,
            allow_auto_create_categories=allow_auto_create_categories,
            workflow=workflow,
        )
        user_prompt = build_user_prompt(source)

        agent = self._build_agent(
            model=chosen_model,
            system_prompt=system_prompt,
            workflow=workflow,
            has_transcript=bool(source.transcript_text or source.transcript_segments),
            has_comments=bool(source.comments),
            has_long_source_text=len(source.caption_text or "") > DEFAULT_INLINE_CAPTION_LIMIT,
        )
        deps = AgentToolDeps(
            source=source,
            collections=collections,
            existing_tags=existing_tags,
            search_client=self.search_client,
            http_client=self.http_client,
        )

        max_turns = (
            max(workflow.max_agent_turns, self.default_max_turns)
            if workflow
            else self.default_max_turns
        )
        max_tools = (
            max(workflow.max_tool_calls, self.default_max_tool_calls)
            if workflow
            else self.default_max_tool_calls
        )
        limits = UsageLimits(request_limit=max_turns, tool_calls_limit=max_tools)

        try:
            run_result = await agent.run(user_prompt, deps=deps, usage_limits=limits)
        except UsageLimitExceeded as exc:
            err = AgentBudgetError(f"Extraction agent exceeded turn/tool budget: {exc}")
            err.agent_trace = deps.trace  # type: ignore[attr-defined]
            raise err from exc

        output: ExtractionResult = run_result.output
        usage = run_result.usage
        in_tok = getattr(usage, "input_tokens", None) or getattr(usage, "request_tokens", None)
        out_tok = getattr(usage, "output_tokens", None) or getattr(usage, "response_tokens", None)

        output.agent_trace = deps.trace
        output.extractor_model = str(chosen_model)
        output.input_tokens = int(in_tok) if in_tok is not None else None
        output.output_tokens = int(out_tok) if out_tok is not None else None
        if output.input_tokens is not None and output.output_tokens is not None:
            # Conservative rough estimate ($3/1M input, $15/1M output baseline)
            output.estimated_cost_usd = round(
                (output.input_tokens * 3.0 + output.output_tokens * 15.0) / 1_000_000.0,
                6,
            )
        return output
