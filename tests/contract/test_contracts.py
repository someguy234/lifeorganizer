from __future__ import annotations

import asyncio
import json
from unittest.mock import patch

import httpx
import respx
from pydantic_ai.models.test import TestModel

from lifeorganizer.adapters.base import FetchConfig, Platform
from lifeorganizer.adapters.bluesky import BlueskyAdapter
from lifeorganizer.adapters.web import WebAdapter
from lifeorganizer.adapters.youtube import YouTubeAdapter
from lifeorganizer.extraction.base import (
    CollectionSpec,
    ExtractedItemDraft,
    ExtractionResult,
    NormalizedSourceContext,
)
from lifeorganizer.extraction.cli_agent_extractor import CliAgentExtractorBackend
from lifeorganizer.extraction.pydantic_ai_agent import PydanticAIExtractorAgent
from lifeorganizer.resolution.http_safe import SsrfSafeHttpClient
from lifeorganizer.workflows.schemas import ParsingWorkflowConfig


def test_api_health_and_seeded_collections_contract(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert "agent_reach_available" in body

    cols = client.get("/api/v1/collections")
    assert cols.status_code == 200
    slugs = {c["slug"] for c in cols.json()}
    assert {
        "coding",
        "tech-utilities",
        "politics",
        "magic-tricks",
        "conceptual-interesting",
    }.issubset(slugs)


def test_api_ingest_dedup_and_workflows_contract(client):
    r1 = client.post("/api/v1/ingest", json={"url": "https://github.com/astral-sh/uv"})
    assert r1.status_code == 202
    data1 = r1.json()
    assert data1["duplicate"] is False
    assert data1["job_id"]

    r2 = client.post(
        "/api/v1/ingest", json={"url": "https://github.com/astral-sh/uv?utm_source=x"}
    )
    assert r2.status_code == 202
    assert r2.json()["duplicate"] is True

    sources = client.get("/api/v1/sources")
    assert sources.status_code == 200
    src_body = sources.json()
    assert src_body["total"] == 1
    assert src_body["items"][0]["canonical_url"] == "https://github.com/astral-sh/uv"
    assert src_body["items"][0]["item_count"] == 0
    assert src_body["items"][0]["latest_job"]["id"] == data1["job_id"]

    wfs = client.get("/api/v1/workflows")
    assert wfs.status_code == 200
    wf_slugs = {w["slug"] for w in wfs.json()}
    assert "code-discovery" in wf_slugs
    assert "commentary-themes" in wf_slugs

    exported = client.get("/api/v1/workflows/export")
    assert exported.status_code == 200
    assert "workflows:" in exported.text

    # Verify compiled React SPA is served at root
    root = client.get("/")
    assert root.status_code == 200
    assert "LifeOrganizer" in root.text


def test_youtube_canonicalize_and_bluesky_adapter_contract():
    yt = YouTubeAdapter()
    assert yt.can_handle("https://youtu.be/dQw4w9WgXcQ?t=42")
    assert yt.canonicalize_url("https://youtu.be/dQw4w9WgXcQ?t=42") == (
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    )

    bsky = BlueskyAdapter()
    assert bsky.can_handle("https://bsky.app/profile/alice.bsky.social/post/3kabc")

    async def run_bsky():
        with respx.mock(assert_all_called=False) as mock:
            mock.get(
                "https://public.api.bsky.app/xrpc/com.atproto.identity.resolveHandle"
            ).mock(return_value=httpx.Response(200, json={"did": "did:plc:alice123"}))
            mock.get(
                "https://public.api.bsky.app/xrpc/app.bsky.feed.getPostThread"
            ).mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "thread": {
                            "post": {
                                "author": {"handle": "alice.bsky.social"},
                                "record": {
                                    "text": "Check out https://github.com/astral-sh/uv for Python!",
                                    "createdAt": "2026-03-01T12:00:00Z",
                                },
                            },
                            "replies": [
                                {
                                    "post": {
                                        "author": {"handle": "bob.bsky.social"},
                                        "record": {"text": "Love uv!"},
                                    }
                                }
                            ],
                        }
                    },
                )
            )
            payload = await bsky.fetch(
                "https://bsky.app/profile/alice.bsky.social/post/3kabc",
                config=FetchConfig(),
            )
            assert payload.platform == Platform.BLUESKY
            assert payload.author_handle in ("alice.bsky.social", "@alice.bsky.social")
            assert "https://github.com/astral-sh/uv" in payload.explicit_urls
            assert len(payload.comments) >= 1

    asyncio.run(run_bsky())


def test_web_adapter_github_readme_contract():
    web = WebAdapter(http_client=SsrfSafeHttpClient(resolve_dns=False))

    async def run():
        with respx.mock(assert_all_called=False) as mock:
            mock.get("https://api.github.com/repos/astral-sh/uv").mock(
                return_value=httpx.Response(
                    200,
                    json={
                        "full_name": "astral-sh/uv",
                        "description": "An extremely fast Python package manager",
                        "stargazers_count": 50000,
                        "language": "Rust",
                        "topics": ["python", "packaging"],
                        "owner": {"login": "astral-sh"},
                        "created_at": "2024-02-15T00:00:00Z",
                    },
                )
            )
            mock.get("https://api.github.com/repos/astral-sh/uv/readme").mock(
                return_value=httpx.Response(200, text="# uv\nFast Python installer.")
            )
            payload = await web.fetch("https://github.com/astral-sh/uv", config=FetchConfig())
            assert payload.title and payload.title.startswith("astral-sh/uv")
            assert payload.caption_text and "Stars: 50000" in payload.caption_text

    asyncio.run(run())


def test_pydantic_ai_agent_contract_with_test_model():
    async def run():
        agent = PydanticAIExtractorAgent(model=TestModel(call_tools=[]))
        ctx = NormalizedSourceContext(
            source_post_id="sp-1",
            platform="youtube",
            canonical_url="https://www.youtube.com/watch?v=abc12345678",
            title="Top 2 Python CLI Tools",
            caption_text="We talk about uv and ruff.",
            transcript_text="00:00:05 uv is a fast package manager. 00:01:00 ruff is a fast linter.",
            explicit_urls=["https://github.com/astral-sh/uv"],
        )
        wf = ParsingWorkflowConfig(
            slug="coding-deep",
            name="Coding Deep",
            max_agent_turns=4,
            max_tool_calls=6,
        )
        cols = [CollectionSpec(slug="coding", name="Coding", description="Code tools")]
        result = await agent.extract(ctx, cols, ["python"], workflow=wf)
        assert isinstance(result, ExtractionResult)
        assert result.extractor_model != ""

    asyncio.run(run())


def test_cli_agent_extractor_contract():
    mock_result = ExtractionResult(
        items=[
            ExtractedItemDraft(
                title="uv",
                collection_slug="coding",
                summary_what="Fast Python package manager",
                summary_good_for="Replacing pip and virtualenv",
                tags=["python", "cli"],
                resolved_source_url="https://github.com/astral-sh/uv",
            )
        ]
    )

    class FakeProc:
        returncode = 0

        async def communicate(self, _input: bytes):
            payload = {"structured_output": mock_result.model_dump()}
            return json.dumps(payload).encode(), b""

    async def fake_exec(*args, **kwargs):
        return FakeProc()

    async def run():
        backend = CliAgentExtractorBackend(cli_cmd="claude")
        ctx = NormalizedSourceContext(
            source_post_id="sp-2",
            platform="web",
            canonical_url="https://github.com/astral-sh/uv",
            title="uv",
            caption_text="Fast Python tool",
        )
        wf = ParsingWorkflowConfig(slug="default-general", name="General")
        cols = [CollectionSpec(slug="coding", name="Coding")]
        with (
            patch("shutil.which", return_value="/usr/bin/claude"),
            patch("asyncio.create_subprocess_exec", side_effect=fake_exec),
        ):
            res = await backend.extract(ctx, cols, ["python"], workflow=wf)
            assert len(res.items) == 1
            assert res.items[0].title == "uv"

    asyncio.run(run())
