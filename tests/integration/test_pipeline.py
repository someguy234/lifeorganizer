from __future__ import annotations

import asyncio

import httpx
import respx
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from lifeorganizer.adapters.base import (
    FetchConfig,
    FetchedSourcePayload,
    FetchError,
    Platform,
    TranscriptSegment,
)
from lifeorganizer.adapters.registry import AdapterRegistry
from lifeorganizer.db.fts import search_fts_ids
from lifeorganizer.db.models import (
    Collection,
    IngestionJob,
    KnowledgeItem,
    NotionSyncBinding,
    NotionSyncState,
    SourcePost,
)
from lifeorganizer.extraction.base import (
    AgentTraceStep,
    CandidateUrl,
    CollectionSpec,
    ExtractedItemDraft,
    ExtractionResult,
    NormalizedSourceContext,
    ProposedCollection,
)
from lifeorganizer.pipeline.orchestrator import PipelineOrchestrator
from lifeorganizer.pipeline.queue import JobQueue
from lifeorganizer.pipeline.worker import Worker
from lifeorganizer.resolution.verifier import UrlVerifier, VerificationResult
from lifeorganizer.sync.notion_client import NotionClient
from lifeorganizer.sync.notion_publisher import NotionPublisher
from lifeorganizer.workflows.schemas import ParsingWorkflowConfig


class MockAdapter:
    platform = Platform.YOUTUBE

    def __init__(
        self,
        payload: FetchedSourcePayload | None = None,
        error: FetchError | None = None,
    ):
        self._payload = payload
        self._error = error

    def can_handle(self, url: str) -> bool:
        return "youtube.com" in url or "youtu.be" in url

    def canonicalize_url(self, url: str) -> str:
        return url.split("&")[0]

    async def fetch(self, canonical_url: str, *, config: FetchConfig) -> FetchedSourcePayload:
        if self._error:
            raise self._error
        assert self._payload is not None
        return self._payload


class StubExtractor:
    name = "pydantic_ai"

    def __init__(self, result: ExtractionResult):
        self._result = result

    async def extract(
        self,
        source: NormalizedSourceContext,
        collections: list[CollectionSpec],
        existing_tags: list[str],
        *,
        allow_auto_create_categories: bool = True,
        workflow: ParsingWorkflowConfig | None = None,
    ) -> ExtractionResult:
        return self._result


class StubUrlVerifier(UrlVerifier):
    def __init__(self, status_map: dict[str, str]):
        super().__init__()
        self._status_map = status_map

    async def verify(
        self, *, url, agent_confidence, mode, original_post_url=None
    ) -> VerificationResult:
        if mode == "none" or not url:
            return VerificationResult(canonical_url=None, confidence="none")
        status = self._status_map.get(url, "verified")
        if status == "verified":
            return VerificationResult(
                canonical_url=url, confidence="verified", metadata={"stars": 1200}
            )
        return VerificationResult(
            canonical_url=url, confidence="ambiguous", warning="http_404"
        )


def test_end_to_end_pipeline_multi_item_verification_auto_category_and_fts(
    settings, db_session_factory
):
    payload = FetchedSourcePayload(
        platform=Platform.YOUTUBE,
        canonical_url="https://www.youtube.com/watch?v=multi123456",
        title="3 Picks: uv, MysteryLib, and Sourdough Starter Tips",
        author_handle="@creator",
        caption_text="Caption mentioning uv and sourdough.",
        transcript_text="00:00:10 uv is fast. 00:02:00 MysteryLib maybe on github. 00:05:00 Sourdough fermentation.",
        transcript_segments=[TranscriptSegment(start_sec=10.0, text="uv is fast")],
        explicit_urls=["https://github.com/astral-sh/uv"],
        source_method="mock",
    )

    extraction = ExtractionResult(
        items=[
            ExtractedItemDraft(
                title="uv",
                collection_slug="coding",
                item_type="coding_library",
                summary_what="Fast Python package and project manager written in Rust.",
                summary_good_for="Instant virtualenvs and pip replacement.",
                tags=["python", "tooling"],
                themes=["developer-experience"],
                resolved_source_url="https://github.com/astral-sh/uv",
                resolution_confidence="verified",
                provenance_quote="uv is fast",
                provenance_timestamp_sec=10,
            ),
            ExtractedItemDraft(
                title="MysteryLib",
                collection_slug="coding",
                item_type="coding_library",
                summary_what="An unverified CLI library mentioned briefly.",
                summary_good_for="Terminal UI prototyping.",
                tags=["cli"],
                resolved_source_url="https://github.com/nobody/missing-repo",
                resolution_confidence="likely",
                candidate_urls=[
                    CandidateUrl(
                        url="https://github.com/alt/mysterylib",
                        title="alt/mysterylib",
                        reason="Possible match",
                        score=0.6,
                    )
                ],
            ),
            ExtractedItemDraft(
                title="Sourdough Overnight Fermentation",
                collection_slug="baking-recipes",
                proposed_collection=ProposedCollection(
                    slug="baking-recipes",
                    name="Baking Recipes",
                    description="Bread baking techniques and recipes",
                ),
                item_type="concept",
                topic="Artisan sourdough hydration",
                summary_what="Cold-retarding sourdough dough overnight improves crust and digestibility.",
                summary_good_for="Weekend home bread baking.",
                tags=["sourdough", "fermentation"],
                themes=["food-science"],
                resolved_source_url=None,
                resolution_confidence="none",
            ),
        ],
        extractor_model="test-model",
        agent_trace=[
            AgentTraceStep(
                turn=1,
                tool="search_github_repos",
                args_summary="query=uv",
                result_summary="Found astral-sh/uv",
                duration_ms=45,
            )
        ],
        input_tokens=420,
        output_tokens=180,
        estimated_cost_usd=0.0021,
    )

    registry = AdapterRegistry(adapters=[MockAdapter(payload=payload)])
    verifier = StubUrlVerifier(
        {
            "https://github.com/astral-sh/uv": "verified",
            "https://github.com/nobody/missing-repo": "404",
        }
    )
    orchestrator = PipelineOrchestrator(
        settings=settings,
        registry=registry,
        extractor_backends={"pydantic_ai": StubExtractor(extraction)},
        verifier=verifier,
    )
    queue = JobQueue(registry=registry)

    with db_session_factory() as session:
        _, job, dup = queue.enqueue_url(
            session, url="https://www.youtube.com/watch?v=multi123456"
        )
        assert dup is False
        assert job is not None
        session.commit()
        job_id = job.id

    with db_session_factory() as session:
        job = session.get(IngestionJob, job_id)
        assert job is not None
        asyncio.run(orchestrator.process_job(session, job))
        session.commit()

    with db_session_factory() as session:
        job = session.get(IngestionJob, job_id)
        assert job is not None
        assert job.status in ("completed", "needs_review")
        assert job.items_extracted_count == 3
        assert job.extractor_model == "test-model"
        assert job.input_tokens == 420
        assert job.agent_trace_json and "search_github_repos" in job.agent_trace_json

        items = session.scalars(
            select(KnowledgeItem).options(selectinload(KnowledgeItem.collection))
        ).all()
        assert len(items) == 3

        by_title = {i.title: i for i in items}
        assert by_title["uv"].source_url_confidence == "verified"
        assert by_title["uv"].extractor_model == "test-model"

        # 404 repo automatically routed to needs_review!
        assert by_title["MysteryLib"].source_url_confidence == "ambiguous"
        assert by_title["MysteryLib"].review_status == "needs_review"

        # Auto-created collection worked!
        assert by_title["Sourdough Overnight Fermentation"].collection.slug == "baking-recipes"
        assert by_title["Sourdough Overnight Fermentation"].collection.auto_created is True

        # FTS5 search finds items by summary/topic/theme
        fts_ids = search_fts_ids(session, "sourdough")
        assert by_title["Sourdough Overnight Fermentation"].id in fts_ids


def test_queue_fail_fast_on_non_retryable_auth_error(settings, db_session_factory):
    err = FetchError(
        "auth_required",
        "Instagram post requires login; paste caption manually.",
        retryable=False,
    )
    registry = AdapterRegistry(adapters=[MockAdapter(error=err)])
    orchestrator = PipelineOrchestrator(
        settings=settings,
        registry=registry,
        extractor_backends={"pydantic_ai": StubExtractor(ExtractionResult(items=[]))},
    )
    queue = JobQueue(registry=registry)

    with db_session_factory() as session:
        _, job, _ = queue.enqueue_url(
            session, url="https://www.youtube.com/watch?v=private9999"
        )
        assert job is not None
        session.commit()
        job_id = job.id

    with db_session_factory() as session:
        claimed = queue.claim_next(session, worker_id="test-worker")
        assert claimed is not None and claimed.id == job_id
        try:
            asyncio.run(orchestrator.process_job(session, claimed))
        except FetchError as exc:
            queue.mark_failed(
                session,
                claimed,
                error_code=exc.code,
                error_message=exc.message,
                retryable=exc.retryable,
            )
        session.commit()

    with db_session_factory() as session:
        job = session.get(IngestionJob, job_id)
        assert job is not None
        assert job.status == "failed"
        assert job.error_code == "auth_required"
        assert job.attempts == 1  # Failed immediately without retry loop


def test_idempotent_notion_sync_create_skip_and_update(db_session_factory):
    with db_session_factory() as session:
        col = session.scalar(select(Collection).where(Collection.slug == "coding"))
        assert col is not None
        post = SourcePost(
            platform="web",
            canonical_url="https://github.com/astral-sh/ruff",
            submitted_url="https://github.com/astral-sh/ruff",
        )
        session.add(post)
        session.flush()
        item = KnowledgeItem(
            source_post_id=post.id,
            collection_id=col.id,
            title="Ruff",
            summary_what="Fast Python linter",
            summary_good_for="Instant linting in CI",
            source_url="https://github.com/astral-sh/ruff",
            review_status="approved",
        )
        session.add(item)
        binding = NotionSyncBinding(
            collection_id=col.id,
            notion_database_id="db-123",
            sync_mode="manual",
            enabled=True,
        )
        session.add(binding)
        session.commit()
        item_id = item.id
        binding_id = binding.id

    async def run_sync():
        with respx.mock(assert_all_called=False) as mock:
            create_route = mock.post("https://api.notion.com/v1/pages").mock(
                return_value=httpx.Response(
                    200,
                    json={"id": "page-abc", "url": "https://notion.so/page-abc"},
                )
            )
            update_route = mock.patch("https://api.notion.com/v1/pages/page-abc").mock(
                return_value=httpx.Response(200, json={"id": "page-abc"})
            )

            client = NotionClient(api_key="secret_test")
            publisher = NotionPublisher(client)
            present_props = {"Name", "Tags", "Date", "URL"}

            # 1st sync -> creates 1 page
            with db_session_factory() as session:
                it = session.get(KnowledgeItem, item_id)
                bd = session.get(NotionSyncBinding, binding_id)
                assert it is not None and bd is not None
                r1 = await publisher.sync_item(
                    session, it, bd, None, present_props=present_props
                )
                session.commit()
                assert r1.action == "created"
                assert create_route.call_count == 1

            # 2nd sync unchanged -> 0 duplicates, skipped
            with db_session_factory() as session:
                it = session.get(KnowledgeItem, item_id)
                bd = session.get(NotionSyncBinding, binding_id)
                st = session.scalar(
                    select(NotionSyncState).where(
                        NotionSyncState.knowledge_item_id == item_id
                    )
                )
                assert it is not None and bd is not None and st is not None
                r2 = await publisher.sync_item(
                    session, it, bd, st, present_props=present_props
                )
                assert r2.action == "skipped"
                assert create_route.call_count == 1

            # Edit item locally -> 3rd sync updates in place
            with db_session_factory() as session:
                it = session.get(KnowledgeItem, item_id)
                bd = session.get(NotionSyncBinding, binding_id)
                st = session.scalar(
                    select(NotionSyncState).where(
                        NotionSyncState.knowledge_item_id == item_id
                    )
                )
                assert it is not None and bd is not None and st is not None
                it.summary_what = "Updated description of Ruff"
                session.flush()
                r3 = await publisher.sync_item(
                    session, it, bd, st, present_props=present_props
                )
                session.commit()
                assert r3.action == "updated"
                assert update_route.call_count == 1

    asyncio.run(run_sync())


def test_concurrent_workers_do_not_hit_sqlite_database_locked(settings, db_session_factory):
    class SlowAdapter:
        platform = Platform.YOUTUBE

        def can_handle(self, url: str) -> bool:
            return "youtube.com" in url

        def canonicalize_url(self, url: str) -> str:
            return url

        async def fetch(self, canonical_url: str, *, config: FetchConfig) -> FetchedSourcePayload:
            await asyncio.sleep(0.05)
            return FetchedSourcePayload(
                platform=Platform.YOUTUBE,
                canonical_url=canonical_url,
                title=f"Video {canonical_url[-2:]}",
                caption_text="Demo caption",
                source_method="mock",
            )

    class SlowExtractor:
        name = "pydantic_ai"

        async def extract(
            self, source, collections, existing_tags, *, allow_auto_create_categories=True, workflow=None
        ) -> ExtractionResult:
            await asyncio.sleep(0.05)
            return ExtractionResult(
                items=[
                    ExtractedItemDraft(
                        title=f"Item {source.canonical_url[-2:]}",
                        collection_slug="coding",
                        item_type="coding_library",
                        summary_what="Demo tool",
                        summary_good_for="Testing concurrency",
                        tags=["python"],
                    )
                ],
                extractor_model="test-model",
            )

    registry = AdapterRegistry(adapters=[SlowAdapter()])
    verifier = StubUrlVerifier({})
    orchestrator = PipelineOrchestrator(
        settings=settings,
        registry=registry,
        extractor_backends={"pydantic_ai": SlowExtractor()},
        verifier=verifier,
    )
    queue = JobQueue(registry=registry)

    with db_session_factory() as session:
        for i in range(6):
            queue.enqueue_url(session, url=f"https://www.youtube.com/watch?v=concurrent{i:02d}")
        session.commit()

    async def run_concurrent():
        worker = Worker(
            session_factory=db_session_factory,
            queue=queue,
            orchestrator=orchestrator,
            concurrency=3,
            poll_interval_sec=0.02,
        )
        await worker.start()
        for _ in range(100):
            with db_session_factory() as session:
                done = session.scalars(
                    select(IngestionJob).where(
                        IngestionJob.status.in_(["completed", "needs_review", "failed"])
                    )
                ).all()
                if len(done) == 6:
                    break
            await asyncio.sleep(0.05)
        await worker.stop()

    asyncio.run(run_concurrent())

    with db_session_factory() as session:
        jobs = session.scalars(select(IngestionJob)).all()
        assert len(jobs) == 6
        assert all(j.status in ("completed", "needs_review") for j in jobs), [
            (j.status, j.error_code, j.error_message) for j in jobs
        ]


def test_retry_and_reextract_model_override_exposed_via_api(client, settings):
    class RecordingModelExtractor:
        name = "pydantic_ai"

        def __init__(self) -> None:
            self.seen_overrides: list[str | None] = []

        async def extract(
            self,
            source,
            collections,
            existing_tags,
            *,
            allow_auto_create_categories=True,
            workflow=None,
            model_override=None,
        ):
            self.seen_overrides.append(model_override)
            used = model_override or "openai:gpt-6-luna"
            return ExtractionResult(
                items=[
                    ExtractedItemDraft(
                        collection_slug="coding",
                        title="Ruff",
                        summary_what="Fast Python linter.",
                        summary_good_for="Linting Python code.",
                        source_url="https://github.com/astral-sh/ruff",
                        source_url_confidence="verified",
                        tags=["python"],
                    )
                ],
                extractor_model=used,
                input_tokens=100,
                output_tokens=50,
            )

    payload = FetchedSourcePayload(
        platform=Platform.YOUTUBE,
        canonical_url="https://www.youtube.com/watch?v=modeltrack1",
        title="Ruff Demo",
        caption_text="Check out Ruff on GitHub.",
        source_method="mock",
    )
    extractor = RecordingModelExtractor()
    app = client.app
    orch = PipelineOrchestrator(
        settings=settings,
        registry=AdapterRegistry(adapters=[MockAdapter(payload=payload)]),
        verifier=StubUrlVerifier({}),
        extractor_backends={"pydantic_ai": extractor},
    )

    with app.state.session_factory() as session:
        src, job, _ = app.state.queue.enqueue_url(
            session, url="https://www.youtube.com/watch?v=modeltrack1"
        )
        session.commit()
        job_id, src_id = job.id, src.id

    with app.state.session_factory() as session:
        job = session.get(IngestionJob, job_id)
        asyncio.run(orch.process_job(session, job))
        session.commit()

    jobs_res = client.get("/api/v1/jobs").json()
    assert jobs_res["items"][0]["extractor_model"] == "openai:gpt-6-luna"

    items_res = client.get("/api/v1/items").json()
    assert items_res["items"][0]["extractor_model"] == "openai:gpt-6-luna"

    # Retry with a Google model override (legacy alias normalized to google:)
    retry_res = client.post(
        f"/api/v1/jobs/{job_id}/retry",
        json={"model_override": "gemini:gemini-4-neon"},
    )
    assert retry_res.status_code == 202
    assert retry_res.json()["model_override"] == "google:gemini-4-neon"

    with app.state.session_factory() as session:
        job = session.get(IngestionJob, job_id)
        asyncio.run(orch.process_job(session, job))
        session.commit()

    assert extractor.seen_overrides == [None, "google:gemini-4-neon"]
    job_detail = client.get(f"/api/v1/jobs/{job_id}").json()
    assert job_detail["extractor_model"] == "google:gemini-4-neon"

    items_after = client.get("/api/v1/items").json()
    assert items_after["items"][0]["extractor_model"] == "google:gemini-4-neon"

    # Re-extract source with model_override stores it on the newly queued job
    reextract_res = client.post(
        f"/api/v1/sources/{src_id}/re-extract",
        json={"model_override": "google:gemini-helium"},
    )
    assert reextract_res.status_code == 202
    assert reextract_res.json()["model_override"] == "google:gemini-helium"
