"""End-to-end stage-checkpointed pipeline orchestrator: fetch -> transcribe -> extract -> verify -> persist."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from lifeorganizer.adapters.base import (
    FetchConfig,
    FetchedComment,
    FetchError,
    TranscriptSegment,
)
from lifeorganizer.adapters.registry import AdapterRegistry
from lifeorganizer.config import Settings
from lifeorganizer.db.dedupe import find_existing_by_library_url, library_url_key
from lifeorganizer.db.fts import upsert_item_fts
from lifeorganizer.db.models import (
    Collection,
    IngestionJob,
    KnowledgeItem,
    NotionSyncBinding,
    NotionSyncState,
    SourceArtifact,
    SourcePost,
    Tag,
    utcnow,
)
from lifeorganizer.db.tags import prune_unused_tags
from lifeorganizer.extraction.base import (
    CollectionSpec,
    ExtractionResult,
    ExtractorBackend,
    NormalizedSourceContext,
)
from lifeorganizer.extraction.cli_agent_extractor import CliAgentExtractorBackend
from lifeorganizer.extraction.pydantic_ai_agent import PydanticAIExtractorAgent
from lifeorganizer.pipeline.content import extract_urls_from_text, is_http_url
from lifeorganizer.recipes import format_recipe_markdown
from lifeorganizer.resolution.http_safe import SsrfBlockedError, SsrfSafeHttpClient
from lifeorganizer.resolution.search import SearchClient
from lifeorganizer.resolution.verifier import UrlVerifier
from lifeorganizer.transcription.base import (
    TranscriptionBackend,
    TranscriptionError,
    build_transcription_backend,
)
from lifeorganizer.vaults.service import maybe_sync_auto_vaults
from lifeorganizer.workflows.schemas import ParsingWorkflowConfig
from lifeorganizer.workflows.service import WorkflowService, slugify

logger = logging.getLogger(__name__)

TAG_PALETTE = ["blue", "green", "purple", "orange", "pink", "yellow", "brown", "red", "gray"]


def _tag_color(slug: str) -> str:
    return TAG_PALETTE[sum(ord(c) for c in slug) % len(TAG_PALETTE)]


def _describe_verification_warning(warning: str | None) -> str | None:
    if not warning:
        return None
    if warning == "github_repo_404":
        return "Extracted GitHub repository URL returned 404 (not found) — verify or fix Source URL."
    if warning == "github_verify_unavailable":
        return "Could not reach GitHub API to verify the repository URL — confirm Source URL."
    if warning == "source_url_matches_post":
        return "Extracted Source URL pointed back to the social media post instead of an external project/recipe page."
    if warning == "social_post_not_repo":
        return "Only a social media post link was found instead of a code repository or project homepage."
    if warning == "reachability_check_failed":
        return "Could not reach the extracted Source URL to verify it — check that the link works."
    if warning == "ssrf_blocked":
        return "Extracted Source URL was blocked by URL safety checks — verify Source URL."
    if warning in ("invalid_url", "invalid_url_scheme"):
        return "Extracted Source URL was malformed — verify or fix Source URL."
    if warning.startswith("http_"):
        code = warning.removeprefix("http_")
        return f"Extracted Source URL returned HTTP {code} — check that the link is valid."
    return f"Source URL verification warning ({warning}) — confirm Source URL."


class PipelineOrchestrator:
    def __init__(
        self,
        *,
        settings: Settings,
        registry: AdapterRegistry | None = None,
        transcription_backend: TranscriptionBackend | None = None,
        extractor_backends: dict[str, ExtractorBackend] | None = None,
        http_client: SsrfSafeHttpClient | None = None,
        verifier: UrlVerifier | None = None,
        workflow_service: WorkflowService | None = None,
        notion_publisher: Any | None = None,
    ) -> None:
        self.settings = settings
        self.settings.export_provider_env()
        self.registry = registry or AdapterRegistry()
        self.http_client = http_client or SsrfSafeHttpClient()
        self.search_client = SearchClient(
            github_token=settings.github_token,
            brave_api_key=settings.brave_search_api_key,
            tavily_api_key=settings.tavily_api_key,
        )
        self.verifier = verifier or UrlVerifier(
            http_client=self.http_client, github_token=settings.github_token
        )
        self.workflow_service = workflow_service or WorkflowService()
        self.transcription_backend = (
            transcription_backend
            if transcription_backend is not None
            else build_transcription_backend(settings)
        )
        self.extractor_backends: dict[str, ExtractorBackend] = extractor_backends or {
            "pydantic_ai": PydanticAIExtractorAgent(
                model=settings.ai_model,
                search_client=self.search_client,
                http_client=self.http_client,
                default_max_turns=settings.max_agent_turns,
                default_max_tool_calls=settings.max_tool_calls,
            ),
            "cli_agent": CliAgentExtractorBackend(
                cli_cmd=settings.cli_agent_cmd,
                timeout_sec=settings.cli_agent_timeout_sec,
            ),
        }
        self.notion_publisher = notion_publisher

    def _select_backend(
        self, job: IngestionJob, workflow: ParsingWorkflowConfig | None
    ) -> ExtractorBackend:
        choice = job.extractor_backend
        if choice == "default" and workflow and workflow.extractor_backend != "default":
            choice = workflow.extractor_backend
        if choice == "default":
            choice = self.settings.extractor_backend
        if choice not in self.extractor_backends:
            choice = next(iter(self.extractor_backends))
        return self.extractor_backends[choice]

    async def process_job(self, session: Session, job: IngestionJob) -> None:
        source = session.get(SourcePost, job.source_post_id)
        if source is None:
            raise FetchError("not_found", f"SourcePost {job.source_post_id} not found")

        suggested_col = (
            session.get(Collection, job.suggested_collection_id)
            if job.suggested_collection_id
            else None
        )
        initial_workflow = self.workflow_service.get_effective_workflow(session, suggested_col)

        # Stage 1: Fetch (skip remote scraping if re-extracting, already checkpointed, or direct/manual content)
        has_manual = any(
            a.artifact_type in ("user_pasted_text", "submitted_content") for a in source.artifacts
        )
        is_direct_content = has_manual or not is_http_url(source.canonical_url)
        if (
            job.job_type == "full_ingest"
            and job.last_stage_completed not in ("fetched", "transcribed", "extracted")
            and is_direct_content
        ):
            raw_urls: list[str] = []
            for art in source.artifacts:
                if art.artifact_type == "submitted_content" and art.structured_json:
                    try:
                        meta = json.loads(art.structured_json)
                        for u in meta.get("explicit_urls") or []:
                            if u not in raw_urls:
                                raw_urls.append(u)
                    except Exception:
                        pass
                elif art.artifact_type in ("user_pasted_text", "submitted_content"):
                    for u in extract_urls_from_text(art.content_text):
                        if u not in raw_urls:
                            raw_urls.append(u)
            if not raw_urls and source.caption_text:
                raw_urls = extract_urls_from_text(source.caption_text)

            expanded_urls: list[str] = []
            for raw_url in raw_urls[:25]:
                try:
                    expanded = await self.http_client.expand_url(raw_url)
                    if expanded not in expanded_urls:
                        expanded_urls.append(expanded)
                except SsrfBlockedError:
                    continue
                except Exception:
                    if raw_url not in expanded_urls:
                        expanded_urls.append(raw_url)

            if expanded_urls:
                session.add(
                    SourceArtifact(
                        source_post_id=source.id,
                        artifact_type="raw_metadata",
                        content_text=source.title or "",
                        structured_json=json.dumps({"explicit_urls": expanded_urls}),
                        source_method=f"direct_{source.platform}",
                    )
                )
            job.last_stage_completed = "fetched"
            session.commit()
        elif (
            job.job_type == "full_ingest"
            and job.last_stage_completed not in ("fetched", "transcribed", "extracted")
        ):
            job.status = "fetching"
            session.commit()

            fetch_cfg = FetchConfig(
                fetch_comments=initial_workflow.fetch_comments,
                max_comments=initial_workflow.max_comments,
                transcribe_audio=initial_workflow.transcribe_audio,
                cache_dir=self.settings.cache_dir,
                instagram_cookies_file=self.settings.instagram_cookies_file,
                x_cookies_file=self.settings.x_cookies_file,
                github_token=self.settings.github_token,
                enable_agent_reach=self.settings.enable_agent_reach,
            )
            payload = await self.registry.fetch(source.canonical_url, config=fetch_cfg)

            # Expand explicit URLs BEFORE opening the SQLite write transaction
            expanded_urls: list[str] = []
            for raw_url in payload.explicit_urls[:25]:
                try:
                    expanded = await self.http_client.expand_url(raw_url)
                    if expanded not in expanded_urls:
                        expanded_urls.append(expanded)
                except SsrfBlockedError:
                    continue

            source.external_id = payload.external_id or source.external_id
            source.author_handle = payload.author_handle or source.author_handle
            source.author_name = payload.author_name or source.author_name
            source.title = payload.title or source.title
            source.caption_text = payload.caption_text or source.caption_text
            source.thumbnail_url = payload.thumbnail_url or source.thumbnail_url
            source.duration_seconds = payload.duration_seconds or source.duration_seconds
            source.published_at = payload.published_at or source.published_at
            source.fetch_warnings_json = json.dumps(payload.warnings)

            session.add(
                SourceArtifact(
                    source_post_id=source.id,
                    artifact_type="raw_metadata",
                    content_text=payload.caption_text or payload.title or "",
                    structured_json=json.dumps({"explicit_urls": expanded_urls}),
                    source_method=payload.source_method,
                )
            )
            if payload.transcript_text:
                session.add(
                    SourceArtifact(
                        source_post_id=source.id,
                        artifact_type="transcript",
                        content_text=payload.transcript_text,
                        structured_json=json.dumps(
                            [s.model_dump() for s in payload.transcript_segments]
                        ),
                        source_method=payload.source_method,
                    )
                )
            if payload.comments:
                session.add(
                    SourceArtifact(
                        source_post_id=source.id,
                        artifact_type="comments",
                        content_text="\n".join(
                            f"{c.author or 'anon'}: {c.text}" for c in payload.comments
                        ),
                        structured_json=json.dumps([c.model_dump() for c in payload.comments]),
                        source_method=payload.source_method,
                    )
                )
            if payload.thread_replies:
                session.add(
                    SourceArtifact(
                        source_post_id=source.id,
                        artifact_type="thread_replies",
                        content_text="\n\n".join(payload.thread_replies),
                        structured_json=json.dumps(payload.thread_replies),
                        source_method=payload.source_method,
                    )
                )
            job.last_stage_completed = "fetched"
            session.commit()

            # Stage 2: Audio transcription fallback if needed
            if (
                payload.needs_audio_transcription
                and payload.audio_temp_path
                and not payload.transcript_text
            ):
                audio_file = Path(payload.audio_temp_path)
                if self.transcription_backend is not None and audio_file.is_file():
                    job.status = "transcribing"
                    session.commit()
                    try:
                        tr = await self.transcription_backend.transcribe(audio_file)
                        if tr.text:
                            session.add(
                                SourceArtifact(
                                    source_post_id=source.id,
                                    artifact_type="transcript",
                                    content_text=tr.text,
                                    structured_json=json.dumps(
                                        [s.model_dump() for s in tr.segments]
                                    ),
                                    source_method=tr.source_method,
                                )
                            )
                        job.last_stage_completed = "transcribed"
                        session.commit()
                    except TranscriptionError as exc:
                        logger.warning("Transcription failed for %s: %s", source.canonical_url, exc)
                        warnings = json.loads(source.fetch_warnings_json or "[]")
                        warnings.append("transcription_failed")
                        source.fetch_warnings_json = json.dumps(warnings)
                        session.commit()
                    finally:
                        try:
                            audio_file.unlink(missing_ok=True)
                        except OSError:
                            pass
                else:
                    warnings = json.loads(source.fetch_warnings_json or "[]")
                    warnings.append("transcription_unavailable")
                    source.fetch_warnings_json = json.dumps(warnings)
                    session.commit()

        # Build normalized context from persisted artifacts
        session.refresh(source)
        ctx = self._build_source_context(source, job, suggested_col)

        # Stage 3: Bounded AI Extraction Agent
        job.status = "extracting"
        all_collections = list(
            session.scalars(select(Collection).order_by(Collection.sort_order, Collection.slug)).all()
        )
        col_specs = [
            CollectionSpec(
                slug=c.slug,
                name=c.name,
                description=c.description,
                extraction_instructions=c.extraction_instructions,
                workflow_slug=self.workflow_service.get_effective_workflow(session, c).slug,
                source_resolution_mode=self.workflow_service.get_effective_workflow(
                    session, c
                ).source_resolution_mode,
                focus_fields=self.workflow_service.get_effective_workflow(session, c).focus_fields,
            )
            for c in all_collections
        ]
        existing_tags = list(session.scalars(select(Tag.name).limit(100)).all())
        session.commit()

        backend = self._select_backend(job, initial_workflow if suggested_col else None)
        extract_kwargs: dict[str, Any] = {
            "allow_auto_create_categories": self.settings.auto_create_categories != "disabled",
            "workflow": initial_workflow if suggested_col else None,
        }
        if job.model_override:
            extract_kwargs["model_override"] = job.model_override
        extraction: ExtractionResult = await backend.extract(
            ctx,
            col_specs,
            existing_tags,
            **extract_kwargs,
        )

        # Record observability trace & token metrics
        job.extractor_model = (extraction.extractor_model or "").strip() or None
        job.agent_trace_json = json.dumps([s.model_dump() for s in extraction.agent_trace])
        job.input_tokens = extraction.input_tokens
        job.output_tokens = extraction.output_tokens
        job.estimated_cost_usd = extraction.estimated_cost_usd
        job.last_stage_completed = "extracted"

        # Stage 4: Deterministic Post-Agent URL Verification & Persistence
        job.status = "resolving"

        # Resolve target collections + workflows first and commit so URL verification HTTP calls
        # do NOT hold an open SQLite write lock.
        resolved_targets: list[tuple[Any, Collection, ParsingWorkflowConfig]] = []
        for draft in extraction.items:
            proposed = draft.proposed_collection
            col = self.workflow_service.resolve_or_auto_create_collection(
                session,
                requested_slug=draft.collection_slug,
                proposed_name=proposed.name if proposed else None,
                proposed_icon=proposed.icon if proposed else None,
                proposed_description=proposed.description if proposed else None,
                proposed_instructions=proposed.suggested_instructions if proposed else None,
                policy=self.settings.auto_create_categories,
            )
            item_wf = self.workflow_service.get_effective_workflow(session, col)
            resolved_targets.append((draft, col, item_wf))
        session.commit()

        # Verify all candidate URLs outside any open DB write transaction
        verified_items: list[tuple[Any, Collection, ParsingWorkflowConfig, Any]] = []
        for draft, col, item_wf in resolved_targets:
            candidate_url = draft.resolved_source_url
            if (
                not candidate_url
                and draft.mentioned_urls
                and item_wf.source_resolution_mode == "code_repo"
            ):
                candidate_url = draft.mentioned_urls[0]
            verification = await self.verifier.verify(
                url=candidate_url,
                agent_confidence=draft.resolution_confidence,
                mode=item_wf.source_resolution_mode,
                original_post_url=source.canonical_url,
            )
            verified_items.append((draft, col, item_wf, verification))

        # On re-extract, preserve approved items & user notes; replace only unapproved items
        removed_tag_ids: set[str] = set()
        if job.job_type == "re_extract":
            for old_item in list(source.items):
                if old_item.review_status != "approved" and not old_item.user_notes:
                    removed_tag_ids.update(t.id for t in (old_item.tags or []))
                    session.delete(old_item)
            session.flush()

        any_needs_review = False
        created_items: list[tuple[KnowledgeItem, Collection, ParsingWorkflowConfig]] = []
        seen_library_keys: set[str] = set()
        skipped_duplicates = 0

        for draft, col, item_wf, verification in verified_items:
            library_key = library_url_key(verification.canonical_url)
            if library_key:
                if library_key in seen_library_keys:
                    skipped_duplicates += 1
                    logger.info(
                        "Skipping duplicate library within job %s: %s",
                        job.id,
                        verification.canonical_url,
                    )
                    continue
                existing_item = find_existing_by_library_url(
                    session, verification.canonical_url
                )
                if existing_item is not None:
                    skipped_duplicates += 1
                    logger.info(
                        "Skipping duplicate library %s (already on item %s / %s)",
                        verification.canonical_url,
                        existing_item.id,
                        existing_item.title,
                    )
                    seen_library_keys.add(library_key)
                    continue
                seen_library_keys.add(library_key)

            review_status = "pending_review"
            review_reasons: list[str] = []
            # For non-code_repo workflows (e.g., recipes, cocktails, tutorials, commentary),
            # having no separate external source_url because the post itself is the source is normal.
            benign_self_link = (
                item_wf.source_resolution_mode != "code_repo"
                and verification.warning in ("source_url_matches_post", "social_post_not_repo")
            )
            if verification.warning and not benign_self_link:
                desc = _describe_verification_warning(verification.warning)
                if desc:
                    review_reasons.append(desc)
            if verification.confidence == "ambiguous":
                if draft.candidate_urls:
                    review_reasons.append(
                        f"Source URL is ambiguous — pick from {len(draft.candidate_urls)} candidate URL(s) or enter the right link."
                    )
                else:
                    review_reasons.append(
                        "Source URL confidence is ambiguous — verify or update the Source URL."
                    )
            if (
                item_wf.source_resolution_mode == "code_repo"
                and draft.item_type in ("coding_library", "tech_utility")
                and not verification.canonical_url
            ):
                review_reasons.append(
                    "No verified GitHub repository or official homepage URL was found."
                )
            if (
                (draft.item_type in ("recipe", "cocktail") or col.slug in ("recipes", "cocktails"))
                and (draft.recipe is None or not draft.recipe.ingredients)
            ):
                review_reasons.append(
                    "No structured ingredients were extracted — check the video/comments or add ingredients."
                )
            if col.auto_created and self.settings.auto_create_categories == "review_required":
                review_reasons.append(
                    f"Assigned to newly auto-created collection '{col.name}' — confirm or move to an existing category."
                )

            if review_reasons:
                review_status = "needs_review"
                any_needs_review = True
            elif item_wf.auto_approve_threshold == "always":
                review_status = "approved"
            elif (
                item_wf.auto_approve_threshold == "verified_only"
                and verification.confidence == "verified"
            ):
                review_status = "approved"

            review_reason_text = " ".join(dict.fromkeys(review_reasons)) if review_reasons else None

            recipe_obj = draft.recipe
            if recipe_obj is not None and (
                draft.item_type == "cocktail" or col.slug == "cocktails"
            ):
                recipe_obj = recipe_obj.model_copy(update={"is_cocktail": True})
            recipe_json_str = recipe_obj.model_dump_json() if recipe_obj is not None else None
            details_md = draft.details_markdown
            if recipe_obj is not None and not (details_md and details_md.strip()):
                details_md = format_recipe_markdown(recipe_obj)

            item = KnowledgeItem(
                source_post_id=source.id,
                collection_id=col.id,
                title=draft.title[:200],
                topic=draft.topic[:200] if draft.topic else None,
                item_type=draft.item_type,
                summary_what=draft.summary_what,
                summary_good_for=draft.summary_good_for,
                themes_json=json.dumps([t.strip() for t in draft.themes if t.strip()]),
                details_markdown=details_md,
                recipe_json=recipe_json_str,
                source_url=verification.canonical_url,
                thumbnail_url=verification.thumbnail_url,
                source_url_confidence=verification.confidence,
                candidate_urls_json=json.dumps([c.model_dump() for c in draft.candidate_urls]),
                source_url_metadata_json=(
                    json.dumps(verification.metadata) if verification.metadata else None
                ),
                provenance_quote=draft.provenance_quote,
                provenance_timestamp_sec=draft.provenance_timestamp_sec,
                review_status=review_status,
                review_reason=review_reason_text,
                extractor_model=job.extractor_model,
                item_date=source.published_at or utcnow(),
            )
            session.add(item)
            session.flush()

            # Attach normalized sub-tags
            attached_tags: list[Tag] = []
            seen_tag_slugs: set[str] = set()
            for raw_tag in draft.tags[:8]:
                t_slug = slugify(raw_tag)
                if not t_slug or t_slug in seen_tag_slugs:
                    continue
                seen_tag_slugs.add(t_slug)
                tag_obj = session.scalar(select(Tag).where(Tag.slug == t_slug))
                if tag_obj is None:
                    tag_obj = Tag(
                        slug=t_slug,
                        name=raw_tag.strip()[:80],
                        collection_id=col.id,
                        color=_tag_color(t_slug),
                    )
                    session.add(tag_obj)
                    session.flush()
                attached_tags.append(tag_obj)
            item.tags = attached_tags
            session.flush()

            # Sync FTS5 index
            upsert_item_fts(session, item)
            created_items.append((item, col, item_wf))

        if removed_tag_ids:
            prune_unused_tags(session, removed_tag_ids)

        job.items_extracted_count = len(created_items)
        if skipped_duplicates:
            logger.info(
                "Job %s created %s items, skipped %s duplicate libraries",
                job.id,
                len(created_items),
                skipped_duplicates,
            )
        job.status = "needs_review" if any_needs_review else "completed"
        job.locked_by = None
        job.locked_at = None
        job.completed_at = utcnow()
        job.updated_at = utcnow()
        session.commit()

        # Non-blocking Notion auto-sync after committing local DB writes
        for item, col, item_wf in created_items:
            await self._maybe_auto_sync_notion(session, item, col, item_wf)
        session.commit()

        maybe_sync_auto_vaults(session, self.settings)
        session.commit()

    def _build_source_context(
        self,
        source: SourcePost,
        job: IngestionJob,
        suggested_col: Collection | None,
    ) -> NormalizedSourceContext:
        transcript_text: str | None = None
        transcript_segments: list[TranscriptSegment] = []
        comments: list[FetchedComment] = []
        thread_replies: list[str] = []
        explicit_urls: list[str] = []
        submitted_urls: list[str] = []
        submitted_texts: list[str] = []
        pasted_texts: list[str] = []

        for art in source.artifacts:
            if art.artifact_type == "transcript":
                transcript_text = art.content_text
                if art.structured_json:
                    try:
                        transcript_segments = [
                            TranscriptSegment.model_validate(s)
                            for s in json.loads(art.structured_json)
                        ]
                    except Exception:
                        pass
            elif art.artifact_type == "comments" and art.structured_json:
                try:
                    comments = [
                        FetchedComment.model_validate(c)
                        for c in json.loads(art.structured_json)
                    ]
                except Exception:
                    pass
            elif art.artifact_type == "thread_replies" and art.structured_json:
                try:
                    thread_replies = list(json.loads(art.structured_json))
                except Exception:
                    pass
            elif art.artifact_type == "raw_metadata" and art.structured_json:
                try:
                    meta = json.loads(art.structured_json)
                    for u in meta.get("explicit_urls") or []:
                        if u not in explicit_urls:
                            explicit_urls.append(u)
                except Exception:
                    pass
            elif art.artifact_type == "submitted_content":
                submitted_texts.append(art.content_text)
                if art.structured_json:
                    try:
                        meta = json.loads(art.structured_json)
                        for u in meta.get("explicit_urls") or []:
                            if u not in submitted_urls:
                                submitted_urls.append(u)
                    except Exception:
                        pass
            elif art.artifact_type == "user_pasted_text":
                pasted_texts.append(art.content_text)

        if not explicit_urls and submitted_urls:
            explicit_urls = submitted_urls

        caption = source.caption_text or (submitted_texts[-1] if submitted_texts else "")
        if pasted_texts:
            caption = "\n\n".join([p for p in [caption, *pasted_texts] if p])

        return NormalizedSourceContext(
            source_post_id=source.id,
            canonical_url=source.canonical_url,
            platform=source.platform,
            author_handle=source.author_handle,
            author_name=source.author_name,
            title=source.title,
            caption_text=caption or None,
            transcript_text=transcript_text,
            transcript_segments=transcript_segments,
            comments=comments,
            thread_replies=thread_replies,
            explicit_urls=explicit_urls,
            user_hint=job.user_hint,
            suggested_collection_slug=suggested_col.slug if suggested_col else None,
        )

    async def _maybe_auto_sync_notion(
        self,
        session: Session,
        item: KnowledgeItem,
        col: Collection,
        wf: ParsingWorkflowConfig,
    ) -> None:
        if self.notion_publisher is None or not self.settings.notion_api_key:
            return
        binding = session.scalar(
            select(NotionSyncBinding).where(
                NotionSyncBinding.collection_id == col.id,
                NotionSyncBinding.enabled.is_(True),
            )
        )
        if binding is None:
            return
        should_sync = (
            binding.sync_mode == "auto_all"
            or (binding.sync_mode == "auto_on_approve" and item.review_status == "approved")
            or (wf.auto_sync_notion and item.review_status == "approved")
        )
        if not should_sync:
            return
        try:
            existing_state = session.scalar(
                select(NotionSyncState).where(
                    NotionSyncState.knowledge_item_id == item.id,
                    NotionSyncState.binding_id == binding.id,
                )
            )
            await self.notion_publisher.sync_item(session, item, binding, existing_state)
        except Exception as exc:
            logger.warning("Non-blocking Notion auto-sync failed for item %s: %s", item.id, exc)
