from __future__ import annotations

import asyncio
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from lifeorganizer.adapters.registry import AdapterRegistry
from lifeorganizer.db.fts import search_fts_ids
from lifeorganizer.db.models import IngestionJob, KnowledgeItem
from lifeorganizer.export.markdown import export_knowledge_markdown
from lifeorganizer.extraction.base import (
    CollectionSpec,
    ExtractedItemDraft,
    ExtractionResult,
    NormalizedSourceContext,
)
from lifeorganizer.extraction.prompts import DEFAULT_INLINE_CAPTION_LIMIT, build_user_prompt
from lifeorganizer.pipeline.content import (
    looks_like_html,
    normalize_submitted_content,
    parse_author,
)
from lifeorganizer.pipeline.orchestrator import PipelineOrchestrator
from lifeorganizer.pipeline.queue import JobQueue
from lifeorganizer.resolution.verifier import UrlVerifier, VerificationResult
from lifeorganizer.sync.notion_publisher import NotionPublisher
from lifeorganizer.vaults.service import render_item_note
from lifeorganizer.workflows.schemas import ParsingWorkflowConfig


def test_normalize_html_email_preserves_links_and_strips_styles():
    html_email = """
    <html>
      <head><style>.hidden { display: none; }</style></head>
      <body>
        <p>Hi there,</p>
        <p>Check out <a href="https://github.com/astral-sh/uv?utm_source=email">uv</a> for Python.</p>
        <ul>
          <li>Also read <a href="https://example.com/guide">the packaging guide</a>.</li>
        </ul>
        <script>alert("ignore me");</script>
      </body>
    </html>
    """
    text, urls, resolved_type = normalize_submitted_content(html_email)
    assert resolved_type == "html"
    assert "display: none" not in text
    assert "alert(" not in text
    assert "uv (https://github.com/astral-sh/uv)" in text
    assert "the packaging guide (https://example.com/guide)" in text
    assert urls == [
        "https://github.com/astral-sh/uv",
        "https://example.com/guide",
    ]


def test_auto_html_detection_does_not_mangle_plain_email_angle_brackets():
    plain_email = (
        "From: Alice <alice@example.com>\n"
        "See <https://github.com/astral-sh/ruff> and note that 3 < 5 > 2."
    )
    assert looks_like_html(plain_email) is False
    text, urls, resolved_type = normalize_submitted_content(plain_email)
    assert resolved_type == "plain"
    assert text == plain_email
    assert urls == ["https://github.com/astral-sh/ruff"]


def test_parse_author_formats():
    assert parse_author("Jane Doe <jane@example.com>") == ("Jane Doe", "jane@example.com")
    assert parse_author("digest@newsletter.io") == (None, "digest@newsletter.io")
    assert parse_author("Jane Doe") == ("Jane Doe", "Jane Doe")
    assert parse_author("   ") == (None, None)


def test_api_ingest_content_endpoint_dedup_and_validation(client):
    # Minimal payload
    r1 = client.post(
        "/api/v1/ingest/content",
        json={"content": "Check out https://github.com/astral-sh/uv for fast Python packaging."},
    )
    assert r1.status_code == 202
    body1 = r1.json()
    assert body1["duplicate"] is False
    assert body1["platform"] == "text"
    assert body1["canonical_url"].startswith("content://text/")
    assert body1["job_id"]

    # Identical content deduplicates
    r2 = client.post(
        "/api/v1/ingest/content",
        json={"content": "Check out https://github.com/astral-sh/uv for fast Python packaging."},
    )
    assert r2.status_code == 202
    assert r2.json()["duplicate"] is True
    assert r2.json()["source_post_id"] == body1["source_post_id"]

    # Email payload with metadata, external_id, and collection slug
    r3 = client.post(
        "/api/v1/ingest/content",
        json={
            "content": "<p>Try <a href='https://github.com/astral-sh/ruff'>ruff</a>!</p>",
            "title": "Weekly Python Digest #12",
            "author": "Python Weekly <news@pythonweekly.com>",
            "source_type": "email",
            "content_type": "html",
            "external_id": "<msg-12@pythonweekly.com>",
            "published_at": "2026-12-20T15:00:00Z",
            "suggested_collection_id": "coding",
        },
    )
    assert r3.status_code == 202
    body3 = r3.json()
    assert body3["duplicate"] is False
    assert body3["platform"] == "email"
    assert body3["title"] == "Weekly Python Digest #12"
    assert body3["canonical_url"].startswith("content://email/")

    # Same external_id deduplicates even if body text differs slightly
    r4 = client.post(
        "/api/v1/ingest/content",
        json={
            "content": "Updated email body text",
            "source_type": "email",
            "external_id": "<msg-12@pythonweekly.com>",
        },
    )
    assert r4.status_code == 202
    assert r4.json()["duplicate"] is True
    assert r4.json()["source_post_id"] == body3["source_post_id"]

    # force_reprocess creates a new job
    r5 = client.post(
        "/api/v1/ingest/content",
        json={
            "content": "Updated email body text",
            "source_type": "email",
            "external_id": "<msg-12@pythonweekly.com>",
            "force_reprocess": True,
        },
    )
    assert r5.status_code == 202
    assert r5.json()["duplicate"] is False
    assert r5.json()["job_id"] != body3["job_id"]

    # Sources list filters by platform=email and includes title/author
    sources = client.get("/api/v1/sources?platform=email")
    assert sources.status_code == 200
    assert sources.json()["total"] == 1
    assert sources.json()["items"][0]["title"] == "Weekly Python Digest #12"
    assert sources.json()["items"][0]["author_handle"] == "news@pythonweekly.com"

    # Jobs list includes source_title
    jobs = client.get("/api/v1/jobs")
    assert jobs.status_code == 200
    email_jobs = [j for j in jobs.json()["items"] if j["platform"] == "email"]
    assert email_jobs
    assert email_jobs[0]["source_title"] == "Weekly Python Digest #12"

    # Validation errors
    assert client.post("/api/v1/ingest/content", json={"content": "   "}).status_code == 422
    assert (
        client.post(
            "/api/v1/ingest/content",
            json={"content": "Valid text", "source_url": "ftp://not-http.example"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/v1/ingest/content",
            json={"content": "Valid text", "suggested_collection_id": "nonexistent-slug"},
        ).status_code
        == 400
    )


def test_api_ingest_endpoint_also_accepts_content_without_url(client):
    r_bad = client.post("/api/v1/ingest", json={})
    assert r_bad.status_code == 422

    r_ok = client.post(
        "/api/v1/ingest",
        json={
            "content": "Here is an email body recommending DuckDB (https://duckdb.org).",
            "title": "Data tools email",
            "source_type": "email",
        },
    )
    assert r_ok.status_code == 202
    body = r_ok.json()
    assert body["platform"] == "email"
    assert body["title"] == "Data tools email"
    assert body["canonical_url"].startswith("content://email/")


def test_content_ingestion_end_to_end_pipeline_exports_and_notion(settings, db_session_factory):
    captured_contexts: list[NormalizedSourceContext] = []

    class FailingAdapterRegistry(AdapterRegistry):
        async def fetch(self, canonical_url: str, *, config):  # type: ignore[override]
            raise AssertionError(f"Remote fetch should not be called for direct content: {canonical_url}")

    class StubHttpClient:
        async def expand_url(self, url: str) -> str:
            if url == "https://short.example/uv":
                return "https://github.com/astral-sh/uv"
            return url

    class RecordingExtractor:
        name = "pydantic_ai"

        async def extract(
            self,
            source: NormalizedSourceContext,
            collections: list[CollectionSpec],
            existing_tags: list[str],
            *,
            allow_auto_create_categories: bool = True,
            workflow: ParsingWorkflowConfig | None = None,
        ) -> ExtractionResult:
            captured_contexts.append(source)
            return ExtractionResult(
                items=[
                    ExtractedItemDraft(
                        title="uv",
                        collection_slug="coding",
                        item_type="coding_library",
                        summary_what="Fast Python package manager.",
                        summary_good_for="Replacing pip and virtualenv.",
                        tags=["python"],
                        resolved_source_url="https://github.com/astral-sh/uv",
                        resolution_confidence="verified",
                    )
                ],
                extractor_model="test-model",
            )

    class StubVerifier(UrlVerifier):
        async def verify(self, *, url, agent_confidence, mode, original_post_url=None):
            if url == "https://github.com/astral-sh/uv":
                return VerificationResult(canonical_url=url, confidence="verified")
            return VerificationResult(canonical_url=None, confidence="none")

    queue = JobQueue(registry=FailingAdapterRegistry())
    orchestrator = PipelineOrchestrator(
        settings=settings,
        registry=FailingAdapterRegistry(),
        http_client=StubHttpClient(),  # type: ignore[arg-type]
        extractor_backends={"pydantic_ai": RecordingExtractor()},
        verifier=StubVerifier(),
    )

    email_html = (
        "<p>Hey team,</p>"
        "<p>Try <a href='https://short.example/uv'>uv</a> for Python projects.</p>"
    )
    with db_session_factory() as session:
        source, job, dup = queue.enqueue_content(
            session,
            content=email_html,
            title="Python Tooling Recommendation",
            author="Alice <alice@example.com>",
            source_type="email",
            published_at=datetime(2026, 12, 22, 10, 0, tzinfo=UTC),
        )
        assert dup is False
        assert job is not None
        session.commit()
        job_id = job.id
        source_id = source.id

    with db_session_factory() as session:
        job = session.get(IngestionJob, job_id)
        assert job is not None
        asyncio.run(orchestrator.process_job(session, job))
        session.commit()

    assert len(captured_contexts) == 1
    ctx = captured_contexts[0]
    assert ctx.platform == "email"
    assert ctx.title == "Python Tooling Recommendation"
    assert ctx.author_name == "Alice"
    assert ctx.author_handle == "alice@example.com"
    assert "https://github.com/astral-sh/uv" in ctx.explicit_urls
    assert ctx.caption_text and "uv (https://short.example/uv)" in ctx.caption_text

    # Prompt formatting avoids showing content:// as a fetchable Source URL
    prompt = build_user_prompt(ctx)
    assert "Source: Direct submitted content (email)" in prompt
    assert "content://" not in prompt
    assert "Submitted Content Body:" in prompt

    with db_session_factory() as session:
        job = session.get(IngestionJob, job_id)
        assert job is not None
        assert job.status == "completed"
        assert job.items_extracted_count == 1

        item = session.scalar(
            select(KnowledgeItem)
            .options(
                selectinload(KnowledgeItem.source_post),
                selectinload(KnowledgeItem.collection),
                selectinload(KnowledgeItem.tags),
            )
            .where(KnowledgeItem.source_post_id == source_id)
        )
        assert item is not None
        assert item.title == "uv"
        assert item.id in search_fts_ids(session, "package manager")

        # Notion publisher does NOT send synthetic content:// URI to Notion URL property
        publisher = NotionPublisher(client=None)  # type: ignore[arg-type]
        props = publisher.build_properties(item, {})
        assert props["URL"] == {"url": "https://github.com/astral-sh/uv"}
        assert "Original Post" not in props
        blocks = publisher.build_body_blocks(item)
        block_texts = " ".join(
            b.get("paragraph", {}).get("rich_text", [{}])[0].get("text", {}).get("content", "")
            for b in blocks
            if b.get("type") == "paragraph"
        )
        assert "Original Source (email): Python Tooling Recommendation by alice@example.com" in block_texts
        assert "content://" not in block_texts

        # Markdown export and Obsidian vault notes format email source cleanly
        md, count = export_knowledge_markdown(session, collection_slugs=["coding"])
        assert count == 1
        assert "**Original source (email):** Python Tooling Recommendation (alice@example.com)" in md
        assert "content://" not in md

        note = render_item_note(item, note_paths={item.id: "Coding/uv.md"}, related=[])
        assert "source_platform: email" in note
        assert "**Original source (email):** Python Tooling Recommendation (alice@example.com)" in note
        assert "content://" not in note


def test_long_content_prompt_signals_read_source_text_tool():
    long_body = "x" * (DEFAULT_INLINE_CAPTION_LIMIT + 500)
    ctx = NormalizedSourceContext(
        source_post_id="sp-long",
        canonical_url="content://email/abc123",
        platform="email",
        title="Long Newsletter",
        caption_text=long_body,
    )
    prompt = build_user_prompt(ctx)
    assert "read_source_text" in prompt
    assert f"first {DEFAULT_INLINE_CAPTION_LIMIT} of {len(long_body)} chars" in prompt
