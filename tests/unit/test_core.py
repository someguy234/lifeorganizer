from __future__ import annotations

import asyncio
import json

import httpx
import pytest
import respx
from sqlalchemy import select

from lifeorganizer.config import Settings
from lifeorganizer.db.dedupe import (
    dedupe_knowledge_items_by_source_url,
    find_existing_by_library_url,
    library_url_key,
)
from lifeorganizer.db.models import Collection, KnowledgeItem, SourcePost, Tag
from lifeorganizer.db.seed import BUILTIN_COLLECTIONS
from lifeorganizer.resolution.http_safe import SsrfBlockedError, SsrfSafeHttpClient, clean_url
from lifeorganizer.resolution.search import _extract_ddg_target_url, _relaxed_github_queries
from lifeorganizer.resolution.verifier import UrlVerifier
from lifeorganizer.sync.feeds import parse_bookmark_export
from lifeorganizer.sync.notion_publisher import compute_item_sync_hash
from lifeorganizer.workflows.schemas import WorkflowsYamlBundle
from lifeorganizer.workflows.service import WorkflowService


def test_clean_url_strips_tracking_params():
    raw = "https://github.com/org/repo/?utm_source=twitter&s=20&fbclid=abc#section"
    assert clean_url(raw) == "https://github.com/org/repo"


@pytest.mark.parametrize(
    "blocked_url",
    [
        "http://127.0.0.1/secret",
        "http://localhost:8080/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "file:///etc/passwd",
    ],
)
def test_ssrf_blocks_private_and_non_http_urls(blocked_url: str):
    async def run():
        client = SsrfSafeHttpClient()
        with pytest.raises(SsrfBlockedError):
            await client.get(blocked_url)

    asyncio.run(run())


def test_ssrf_blocks_redirect_to_loopback():
    async def run():
        with respx.mock(assert_all_called=False) as mock:
            mock.get("https://93.184.216.34/start").mock(
                return_value=httpx.Response(302, headers={"Location": "http://127.0.0.1/internal"})
            )
            client = SsrfSafeHttpClient()
            with pytest.raises(SsrfBlockedError):
                await client.get("https://93.184.216.34/start")

    asyncio.run(run())


def test_workflow_yaml_roundtrip_and_auto_category_dedup(db_session_factory):
    svc = WorkflowService()
    with db_session_factory() as session:
        yaml_str = svc.export_yaml(session)
        assert "code-discovery" in yaml_str
        assert "commentary-themes" in yaml_str

        wf_count, col_count = svc.import_yaml(session, yaml_str)
        assert wf_count >= 4
        assert col_count >= len(BUILTIN_COLLECTIONS)

        # Auto-create a new category
        c1 = svc.resolve_or_auto_create_collection(
            session,
            requested_slug="cooking-recipes",
            proposed_name="Cooking Recipes",
            proposed_description="Recipes and culinary techniques",
            policy="enabled",
        )
        assert c1.auto_created is True
        assert c1.slug == "cooking-recipes"

        # Near-duplicate plural/synonym resolves back to same collection instead of creating duplicate
        c2 = svc.resolve_or_auto_create_collection(
            session,
            requested_slug="cooking-recipe",
            proposed_name="Cooking Recipe",
            policy="enabled",
        )
        assert c2.id == c1.id

        # Merging auto-created category into conceptual-interesting works cleanly
        target = session.scalar(
            select(Collection).where(Collection.slug == "conceptual-interesting")
        )
        assert target is not None
        moved, merged_target = svc.merge_collections(
            session, source_id=c1.id, target_id=target.id
        )
        assert moved == 0
        assert merged_target.id == target.id


def test_workflow_schema_validation_rejects_invalid_budget():
    with pytest.raises(Exception):
        WorkflowsYamlBundle.model_validate(
            {
                "workflows": [
                    {"slug": "bad", "name": "Bad", "max_agent_turns": 999}
                ]
            }
        )


def test_notion_hash_is_deterministic_and_changes_on_edit(db_session_factory):
    with db_session_factory() as session:
        col = session.scalar(select(Collection).where(Collection.slug == "coding"))
        assert col is not None
        post = SourcePost(
            platform="youtube",
            canonical_url="https://www.youtube.com/watch?v=abc12345678",
            submitted_url="https://youtu.be/abc12345678",
        )
        session.add(post)
        session.flush()
        tag = Tag(slug="python", name="Python", collection_id=col.id, color="blue")
        session.add(tag)
        session.flush()
        item = KnowledgeItem(
            source_post_id=post.id,
            collection_id=col.id,
            title="Ruff",
            summary_what="Fast Python linter",
            summary_good_for="Linting Python projects",
            source_url="https://github.com/astral-sh/ruff",
        )
        item.tags.append(tag)
        session.add(item)
        session.flush()
        session.refresh(item)

        h1 = compute_item_sync_hash(item)
        h2 = compute_item_sync_hash(item)
        assert h1 == h2

        item.summary_what = "Ultra-fast Rust-based Python linter & formatter"
        h3 = compute_item_sync_hash(item)
        assert h3 != h1


def test_parse_bookmark_export_supports_json_html_csv_txt():
    json_str = json.dumps(
        [{"url": "https://x.com/user/status/1"}, {"link": "https://github.com/astral-sh/uv"}]
    )
    assert len(parse_bookmark_export(json_str, filename="bookmarks.json")) == 2

    html_str = '<a href="https://youtu.be/dQw4w9WgXcQ">Vid</a><a href="https://bsky.app/profile/a/post/1">Bsky</a>'
    assert len(parse_bookmark_export(html_str, filename="bookmarks.html")) == 2

    txt_str = "https://example.com/a\nhttps://example.com/a\nhttps://example.com/b\n"
    assert len(parse_bookmark_export(txt_str, filename="links.txt")) == 2


def test_ddg_redirect_unwrap_and_github_query_relaxation():
    raw = "//duckduckgo.com/l/?uddg=https%3A%2F%2Fgithub.com%2Fmicrosoft%2FTokenEconomizer&rut=abc"
    assert _extract_ddg_target_url(raw) == "https://github.com/microsoft/TokenEconomizer"

    relaxed = _relaxed_github_queries(
        "Microsoft Research TokenEconomizer Token Economizer plugin AI coding agent"
    )
    assert "org:microsoft TokenEconomizer" in relaxed
    assert "TokenEconomizer" in relaxed


def test_url_verifier_rejects_social_post_as_source_url():
    async def run():
        verifier = UrlVerifier()
        res = await verifier.verify(
            url="https://www.instagram.com/example_creator/reel/ABC123xyz/",
            agent_confidence="verified",
            mode="code_repo",
            original_post_url="https://www.instagram.com/example_creator/reel/ABC123xyz/",
        )
        assert res.canonical_url is None
        assert res.confidence == "none"
        assert res.warning == "source_url_matches_post"

    asyncio.run(run())


def test_url_verifier_allows_direct_github_repo_matching_original_url():
    class _FakeResponse:
        status_code = 200

        def json(self):
            return {
                "html_url": "https://github.com/garrytan/gstack",
                "stargazers_count": 4200,
                "language": "TypeScript",
                "license": {"spdx_id": "MIT"},
                "description": "Ship agent-written code you can trust",
                "archived": False,
                "topics": ["claude-code", "agents"],
            }

    class _FakeHttp:
        async def get(self, url: str, headers=None):
            assert url == "https://api.github.com/repos/garrytan/gstack"
            return _FakeResponse()

    async def run():
        verifier = UrlVerifier(http_client=_FakeHttp())
        res = await verifier.verify(
            url="https://github.com/garrytan/gstack",
            agent_confidence="verified",
            mode="code_repo",
            original_post_url="https://github.com/garrytan/gstack",
        )
        assert res.canonical_url == "https://github.com/garrytan/gstack"
        assert res.confidence == "verified"
        assert res.warning is None
        assert res.metadata is not None
        assert res.metadata["stars"] == 4200

    asyncio.run(run())


def test_agent_budget_env_vars_override_defaults(monkeypatch):
    monkeypatch.setenv("LIFEORG_MAX_AGENT_TURNS", "35")
    monkeypatch.setenv("LIFEORG_MAX_TOOL_CALLS", "80")
    cfg = Settings(_env_file=None)
    assert cfg.max_agent_turns == 35
    assert cfg.max_tool_calls == 80


def test_library_url_key_normalizes_github_case_and_trailing_slash():
    assert library_url_key("https://github.com/microsoft/TokenEconomizer/") == (
        "https://github.com/microsoft/tokeneconomizer"
    )
    assert library_url_key("https://www.github.com/Microsoft/TokenEconomizer") == (
        "https://github.com/microsoft/tokeneconomizer"
    )
    assert library_url_key("https://github.com/microsoft/TokenEconomizer/tree/main") == (
        "https://github.com/microsoft/tokeneconomizer"
    )
    assert library_url_key(None) is None


def test_dedupe_merges_duplicate_library_urls(db_session_factory):
    with db_session_factory() as session:
        col = session.scalar(select(Collection).where(Collection.slug == "coding"))
        assert col is not None
        p1 = SourcePost(
            platform="instagram",
            canonical_url="https://www.instagram.com/reel/aaa/",
            submitted_url="https://www.instagram.com/reel/aaa/",
        )
        p2 = SourcePost(
            platform="instagram",
            canonical_url="https://www.instagram.com/reel/bbb/",
            submitted_url="https://www.instagram.com/reel/bbb/",
        )
        session.add_all([p1, p2])
        session.flush()
        keep = KnowledgeItem(
            source_post_id=p1.id,
            collection_id=col.id,
            title="TokenEconomizer",
            summary_what="First mention",
            summary_good_for="Cost control",
            source_url="https://github.com/microsoft/TokenEconomizer",
            source_url_confidence="verified",
            review_status="approved",
            user_notes="Keep me",
        )
        drop = KnowledgeItem(
            source_post_id=p2.id,
            collection_id=col.id,
            title="TokenEconomizer",
            summary_what="Second mention",
            summary_good_for="Cost control",
            source_url="https://github.com/Microsoft/TokenEconomizer/",
            source_url_confidence="verified",
            review_status="pending_review",
        )
        session.add_all([keep, drop])
        session.commit()
        keep_id, drop_id = keep.id, drop.id

        found = find_existing_by_library_url(
            session, "https://github.com/microsoft/TokenEconomizer"
        )
        assert found is not None
        assert found.id == keep_id

        result = dedupe_knowledge_items_by_source_url(session)
        session.commit()
        assert result["groups_merged"] == 1
        assert result["items_deleted"] == 1
        assert session.get(KnowledgeItem, keep_id) is not None
        assert session.get(KnowledgeItem, drop_id) is None
        assert (
            session.scalar(
                select(KnowledgeItem).where(
                    KnowledgeItem.source_url.ilike("%TokenEconomizer%")
                )
            )
            is not None
        )


def test_export_knowledge_markdown_groups_by_collection(db_session_factory, tmp_path):
    from lifeorganizer.export.markdown import export_knowledge_markdown, write_knowledge_markdown

    with db_session_factory() as session:
        coding = session.scalar(select(Collection).where(Collection.slug == "coding"))
        utils = session.scalar(select(Collection).where(Collection.slug == "tech-utilities"))
        assert coding is not None and utils is not None
        post = SourcePost(
            platform="web",
            canonical_url="https://example.com/post",
            submitted_url="https://example.com/post",
        )
        session.add(post)
        session.flush()
        session.add_all(
            [
                KnowledgeItem(
                    source_post_id=post.id,
                    collection_id=coding.id,
                    title="Ruff",
                    summary_what="Fast Python linter",
                    summary_good_for="Linting Python",
                    source_url="https://github.com/astral-sh/ruff",
                    source_url_confidence="verified",
                ),
                KnowledgeItem(
                    source_post_id=post.id,
                    collection_id=utils.id,
                    title="uv",
                    summary_what="Fast Python package manager",
                    summary_good_for="Installing deps",
                    source_url="https://github.com/astral-sh/uv",
                    source_url_confidence="verified",
                ),
                KnowledgeItem(
                    source_post_id=post.id,
                    collection_id=coding.id,
                    title="No URL Item",
                    summary_what="Should be excluded by default",
                    summary_good_for="N/A",
                    source_url=None,
                ),
            ]
        )
        session.commit()

        md, count = export_knowledge_markdown(
            session,
            collection_slugs=["coding", "tech-utilities"],
            require_source_url=True,
        )
        assert count == 2
        assert "# LifeOrganizer Stack Catalog" in md
        assert "### Ruff" in md
        assert "https://github.com/astral-sh/ruff" in md
        assert "### uv" in md
        assert "No URL Item" not in md

        out = write_knowledge_markdown(tmp_path / "stack.md", md)
        assert out.read_text(encoding="utf-8") == md


def test_dotenv_exports_openai_key_for_pydantic_ai(tmp_path, monkeypatch):
    import os

    from pydantic_ai import Agent

    from lifeorganizer.config import load_env_into_environ

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "OPENAI_API_KEY=sk-test-dotenv-key\nANTHROPIC_API_KEY=\n",
        encoding="utf-8",
    )

    loaded = load_env_into_environ(env_file)
    assert loaded == env_file
    assert os.environ.get("OPENAI_API_KEY") == "sk-test-dotenv-key"
    # Blank placeholder values in .env should NOT pollute os.environ
    assert "ANTHROPIC_API_KEY" not in os.environ

    # Verify pydantic-ai accepts the OpenAI model string without UserError
    agent = Agent("openai:gpt-4o-mini")
    assert agent is not None


def test_dotenv_exports_google_key_and_normalizes_google_models(tmp_path, monkeypatch):
    import os

    from pydantic_ai import Agent

    from lifeorganizer.config import load_env_into_environ, normalize_ai_model
    from lifeorganizer.extraction.evaluator import _build_evaluator_agent

    for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY", "LIFEORG_AI_MODEL"):
        monkeypatch.delenv(var, raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text(
        "GOOGLE_API_KEY=AIza-test-google-key\nANTHROPIC_API_KEY=\nOPENAI_API_KEY=\n",
        encoding="utf-8",
    )

    loaded = load_env_into_environ(env_file)
    assert loaded == env_file
    assert os.environ.get("GOOGLE_API_KEY") == "AIza-test-google-key"
    assert "ANTHROPIC_API_KEY" not in os.environ

    cfg = Settings(_env_file=env_file)
    assert cfg.google_api_key == "AIza-test-google-key"
    assert cfg.effective_google_api_key == "AIza-test-google-key"
    assert cfg.anthropic_api_key is None
    assert cfg.openai_api_key is None
    assert cfg.ai_model == "google:gemini-helium"

    assert normalize_ai_model("google:gemini-helium") == "google:gemini-helium"
    assert normalize_ai_model("google-gla:gemini-3.5-flash-lite") == "google:gemini-3.5-flash-lite"
    assert normalize_ai_model("gemini:gemini-4-neon") == "google:gemini-4-neon"
    assert normalize_ai_model("gemini-4-neon") == "google:gemini-4-neon"

    # Verify pydantic-ai accepts the Google model string without UserError
    agent = Agent(cfg.ai_model)
    assert agent is not None
    evaluator_agent = _build_evaluator_agent("google-gla:gemini-4-neon")
    assert evaluator_agent is not None


def test_settings_supports_gemini_api_key_alias_and_explicit_model(monkeypatch):
    import os

    for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GOOGLE_API_KEY", "GEMINI_API_KEY", "LIFEORG_AI_MODEL"):
        monkeypatch.delenv(var, raising=False)

    cfg = Settings(
        _env_file=None,
        GEMINI_API_KEY="AIza-gemini-alias",
        LIFEORG_AI_MODEL="gemini:gemini-4-neon",
    )
    assert cfg.google_api_key is None
    assert cfg.gemini_api_key == "AIza-gemini-alias"
    assert cfg.effective_google_api_key == "AIza-gemini-alias"
    assert cfg.ai_model == "google:gemini-4-neon"

    cfg.export_provider_env()
    assert os.environ.get("GEMINI_API_KEY") == "AIza-gemini-alias"
    assert "GOOGLE_API_KEY" not in os.environ


def test_delete_and_patch_item_updates_tag_counts_and_prunes_empty_tags(client):
    app = client.app
    with app.state.session_factory() as session:
        coding = session.scalar(select(Collection).where(Collection.slug == "coding"))
        recipes = session.scalar(select(Collection).where(Collection.slug == "recipes"))
        assert coding is not None and recipes is not None

        post = SourcePost(
            platform="web",
            canonical_url="https://example.com/tag-pruning",
            submitted_url="https://example.com/tag-pruning",
        )
        session.add(post)
        session.flush()

        shared_tag = Tag(slug="shared", name="shared", collection_id=coding.id, color="blue")
        only_one_tag = Tag(slug="only-one", name="only-one", collection_id=coding.id, color="red")
        recipe_tag = Tag(slug="chicken", name="chicken", collection_id=recipes.id, color="yellow")
        session.add_all([shared_tag, only_one_tag, recipe_tag])
        session.flush()

        item1 = KnowledgeItem(
            source_post_id=post.id,
            collection_id=coding.id,
            title="Item One",
            summary_what="First item",
            summary_good_for="Testing",
            tags=[shared_tag, only_one_tag],
        )
        item2 = KnowledgeItem(
            source_post_id=post.id,
            collection_id=recipes.id,
            title="Item Two",
            summary_what="Second item",
            summary_good_for="Testing",
            tags=[shared_tag, recipe_tag],
        )
        session.add_all([item1, item2])
        session.commit()
        item1_id = item1.id
        item2_id = item2.id

    # Initially: shared=2 globally, 1 in coding, 1 in recipes
    all_tags = {t["slug"]: t["item_count"] for t in client.get("/api/v1/tags").json()}
    assert all_tags == {"shared": 2, "only-one": 1, "chicken": 1}

    coding_tags = {
        t["slug"]: t["item_count"]
        for t in client.get("/api/v1/tags", params={"collection": "coding"}).json()
    }
    assert coding_tags == {"shared": 1, "only-one": 1}

    # Deleting item1 should decrement `shared` to 1 and prune `only-one` completely
    res = client.delete(f"/api/v1/items/{item1_id}")
    assert res.status_code == 204

    all_tags = {t["slug"]: t["item_count"] for t in client.get("/api/v1/tags").json()}
    assert all_tags == {"shared": 1, "chicken": 1}
    # Coding collection now has no items, so `shared` should not appear under coding even though
    # Tag.collection_id originally pointed at coding.
    assert client.get("/api/v1/tags", params={"collection": "coding"}).json() == []

    with app.state.session_factory() as session:
        remaining_slugs = set(session.scalars(select(Tag.slug)).all())
        assert remaining_slugs == {"shared", "chicken"}

    # Removing `chicken` via PATCH should prune `chicken` while keeping `shared`
    patch_res = client.patch(f"/api/v1/items/{item2_id}", json={"tags": ["shared"]})
    assert patch_res.status_code == 200
    all_tags = {t["slug"]: t["item_count"] for t in client.get("/api/v1/tags").json()}
    assert all_tags == {"shared": 1}
    with app.state.session_factory() as session:
        assert set(session.scalars(select(Tag.slug)).all()) == {"shared"}

    # Deleting item2 should prune the last remaining tag (`shared`)
    res2 = client.delete(f"/api/v1/items/{item2_id}")
    assert res2.status_code == 204
    assert client.get("/api/v1/tags").json() == []
    with app.state.session_factory() as session:
        assert session.scalars(select(Tag)).all() == []


def test_init_database_prunes_dangling_tag_links_and_orphan_tags(tmp_path):
    import sqlite3

    from sqlalchemy.orm import Session

    from lifeorganizer.db.engine import create_db_engine
    from lifeorganizer.db.seed import init_database

    db_path = tmp_path / "orphan_tags.db"
    engine = create_db_engine(db_path)
    init_database(engine)

    with Session(engine) as session:
        recipes = session.scalar(select(Collection).where(Collection.slug == "recipes"))
        assert recipes is not None
        post = SourcePost(
            platform="instagram",
            canonical_url="https://www.instagram.com/reel/ORPHAN1/",
            submitted_url="https://www.instagram.com/reel/ORPHAN1/",
        )
        session.add(post)
        session.flush()
        tag = Tag(slug="chicken", name="chicken", collection_id=recipes.id, color="yellow")
        session.add(tag)
        session.flush()
        item = KnowledgeItem(
            source_post_id=post.id,
            collection_id=recipes.id,
            title="Ghost Recipe",
            summary_what="Will be raw-deleted",
            summary_good_for="Testing",
            tags=[tag],
        )
        session.add(item)
        session.commit()
        item_id = item.id
    engine.dispose()

    # Simulate raw sqlite3 delete without PRAGMA foreign_keys=ON
    raw = sqlite3.connect(db_path)
    raw.execute("DELETE FROM knowledge_items WHERE id = ?", (item_id,))
    raw.commit()
    raw.close()

    # Re-initializing the database should remove dangling join rows and prune the orphan tag
    engine2 = create_db_engine(db_path)
    init_database(engine2)
    with Session(engine2) as session:
        assert session.scalars(select(Tag)).all() == []
    engine2.dispose()

    verify = sqlite3.connect(db_path)
    assert verify.execute("PRAGMA foreign_key_check").fetchall() == []
    assert verify.execute("SELECT COUNT(*) FROM knowledge_item_tags").fetchone()[0] == 0
    verify.close()
