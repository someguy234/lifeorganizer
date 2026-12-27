from __future__ import annotations

import json
from pathlib import Path

import httpx
import respx
from sqlalchemy import select

from lifeorganizer.db.fts import upsert_item_fts
from lifeorganizer.db.models import Collection, KnowledgeItem, ObsidianVault, SourcePost, Tag
from lifeorganizer.search.ask import AskSearchError, ask_knowledge, complete_with_llm
from lifeorganizer.vaults.service import matching_items, rebuild_vault, zip_vault_bytes
from lifeorganizer.workflows.service import slugify


def _seed_item(session, *, collection_slug: str, title: str, summary: str, tags: list[str] | None = None):
    col = session.scalar(select(Collection).where(Collection.slug == collection_slug))
    assert col is not None
    post = session.scalar(select(SourcePost).where(SourcePost.canonical_url == "https://example.com/vault-src"))
    if post is None:
        post = SourcePost(
            platform="web",
            canonical_url="https://example.com/vault-src",
            submitted_url="https://example.com/vault-src",
            title="Vault source",
        )
        session.add(post)
        session.flush()
    item = KnowledgeItem(
        source_post_id=post.id,
        collection_id=col.id,
        title=title,
        topic=title,
        summary_what=summary,
        summary_good_for=f"Useful for {title}",
        source_url=f"https://example.com/{slugify(title)}",
        source_url_confidence="verified",
        details_markdown=f"Details about {title}.",
    )
    session.add(item)
    session.flush()
    attached = []
    for raw in tags or []:
        tag = session.scalar(select(Tag).where(Tag.slug == slugify(raw)))
        if tag is None:
            tag = Tag(slug=slugify(raw), name=raw, collection_id=col.id)
            session.add(tag)
            session.flush()
        attached.append(tag)
    item.tags = attached
    session.flush()
    upsert_item_fts(session, item)
    return item


def test_rebuild_vault_writes_obsidian_notes_for_selected_collections(db_session_factory, settings):
    with db_session_factory() as session:
        coding_item = _seed_item(
            session,
            collection_slug="coding",
            title="Ruff",
            summary="Fast Python linter",
            tags=["python"],
        )
        _seed_item(
            session,
            collection_slug="politics",
            title="Zoning Reform",
            summary="City housing policy debate",
            tags=["housing"],
        )
        coding = session.scalar(select(Collection).where(Collection.slug == "coding"))
        vault = ObsidianVault(
            slug="coding-notes",
            name="Coding Notes",
            collection_ids_json=json.dumps([coding.id]),
            tag_slugs_json="[]",
        )
        session.add(vault)
        session.flush()
        result = rebuild_vault(session, vault, settings)
        session.commit()

        root = Path(result["path"])
        assert result["note_count"] == 1
        assert (root / "Index.md").is_file()
        assert (root / ".obsidian" / "app.json").is_file()
        note = (root / "Coding" / "Ruff.md").read_text(encoding="utf-8")
        assert "Fast Python linter" in note
        assert "[[Tags/python]]" in note
        assert "Zoning Reform" not in note
        assert coding_item.id in (root / ".lifeorg" / "manifest.json").read_text(encoding="utf-8")

        zipped = zip_vault_bytes(vault, settings)
        assert zipped[:2] == b"PK"


def test_vault_auto_includes_new_items_in_selected_topic(db_session_factory, settings, client):
    with db_session_factory() as session:
        coding = session.scalar(select(Collection).where(Collection.slug == "coding"))
        _seed_item(session, collection_slug="coding", title="Ruff", summary="Fast Python linter")
        session.commit()
        coding_id = coding.id

    created = client.post(
        "/api/v1/vaults",
        json={"name": "Dev Stack", "collection_ids": [coding_id], "auto_sync": True},
    )
    assert created.status_code == 201
    vault = created.json()
    assert vault["note_count"] == 1

    with db_session_factory() as session:
        item = _seed_item(
            session,
            collection_slug="coding",
            title="uv",
            summary="Fast Python package manager",
        )
        session.commit()
        item_id = item.id

    patched = client.patch(f"/api/v1/items/{item_id}", json={"user_notes": "Use instead of pip"})
    assert patched.status_code == 200

    listed = client.get("/api/v1/vaults").json()
    assert listed[0]["note_count"] == 2
    notes = client.get(f"/api/v1/vaults/{vault['id']}/notes").json()["items"]
    titles = {n["title"] for n in notes}
    assert "uv" in titles
    content = client.get(
        f"/api/v1/vaults/{vault['id']}/notes/content",
        params={"path": "Coding/uv.md"},
    )
    assert content.status_code == 200
    assert "Use instead of pip" in content.json()["content"]

    download = client.get(f"/api/v1/vaults/{vault['id']}/download")
    assert download.status_code == 200
    assert download.headers["content-type"].startswith("application/zip")
    assert download.content[:2] == b"PK"


def test_ask_search_uses_vault_notes_and_mocked_llm(db_session_factory, settings):
    with db_session_factory() as session:
        coding = session.scalar(select(Collection).where(Collection.slug == "coding"))
        _seed_item(
            session,
            collection_slug="coding",
            title="Ruff",
            summary="Fast Python linter written in Rust",
            tags=["python"],
        )
        _seed_item(
            session,
            collection_slug="politics",
            title="Zoning Reform",
            summary="City housing policy debate",
        )
        vault = ObsidianVault(
            slug="coding-notes",
            name="Coding Notes",
            collection_ids_json=json.dumps([coding.id]),
        )
        session.add(vault)
        session.flush()
        rebuild_vault(session, vault, settings)
        session.commit()

        def fake_complete(_settings, _system, user: str, _history=None) -> str:
            assert "Ruff" in user
            assert "Zoning Reform" not in user
            return "Ruff is the saved Python linter."

        result = ask_knowledge(
            session,
            settings,
            "Which Python linter did I save?",
            vault=vault,
            complete=fake_complete,
        )
        assert result["mode"] == "llm"
        assert "Ruff" in result["answer"]
        assert result["hits"][0]["title"] == "Ruff"
        scoped = matching_items(session, vault)
        assert {item.title for item in scoped} == {"Ruff"}


def test_openai_ask_omits_temperature_for_reasoning_models(settings):
    settings.ai_model = "openai:gpt-6-luna"
    settings.openai_api_key = "test-key"
    captured: dict = {}

    def _capture(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Ruff is the saved linter."}}]},
        )

    with respx.mock:
        respx.post("https://api.openai.com/v1/chat/completions").mock(side_effect=_capture)
        answer = complete_with_llm(settings, "system", "which python linter?")

    assert answer == "Ruff is the saved linter."
    assert captured["model"] == "gpt-6-luna"
    assert "temperature" not in captured
    assert captured["max_completion_tokens"] == 2000
    assert captured["messages"][0]["role"] == "system"
    assert captured["messages"][-1]["content"] == "which python linter?"


def test_openai_ask_includes_chat_history(settings):
    settings.ai_model = "openai:gpt-6-luna"
    settings.openai_api_key = "test-key"
    captured: dict = {}

    def _capture(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "Ruff is faster."}}]},
        )

    with respx.mock:
        respx.post("https://api.openai.com/v1/chat/completions").mock(side_effect=_capture)
        answer = complete_with_llm(
            settings,
            "system",
            "which one is faster?",
            history=[
                {"role": "user", "content": "which python linter did I save?"},
                {"role": "assistant", "content": "You saved Ruff."},
            ],
        )

    assert answer == "Ruff is faster."
    roles = [msg["role"] for msg in captured["messages"]]
    assert roles == ["system", "user", "assistant", "user"]
    assert captured["messages"][1]["content"] == "which python linter did I save?"
    assert captured["messages"][-1]["content"] == "which one is faster?"


def test_openai_ask_surfaces_api_error_message(settings):
    settings.ai_model = "openai:gpt-6-luna"
    settings.openai_api_key = "test-key"
    with respx.mock:
        respx.post("https://api.openai.com/v1/chat/completions").mock(
            return_value=httpx.Response(
                400,
                json={"error": {"message": "Unsupported parameter: 'temperature'"}},
            )
        )
        try:
            complete_with_llm(settings, "system", "question")
        except AskSearchError as exc:
            assert "Unsupported parameter" in str(exc)
        else:
            raise AssertionError("expected AskSearchError")


def test_google_ask_sends_gemini_payload_and_skips_thought_parts(settings):
    settings.ai_model = "google:gemini-helium"
    settings.google_api_key = "AIza-test-key"
    captured: dict = {}
    captured_headers: dict = {}

    def _capture(request: httpx.Request) -> httpx.Response:
        captured.update(json.loads(request.content))
        captured_headers.update(dict(request.headers))
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "role": "model",
                            "parts": [
                                {"text": "Let me think...", "thought": True},
                                {"text": "Ruff is faster."},
                            ],
                        }
                    }
                ]
            },
        )

    with respx.mock:
        respx.post(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-helium:generateContent"
        ).mock(side_effect=_capture)
        answer = complete_with_llm(
            settings,
            "Answer from notes.",
            "which one is faster?",
            history=[
                {"role": "user", "content": "which python linter did I save?"},
                {"role": "assistant", "content": "You saved Ruff."},
            ],
        )

    assert answer == "Ruff is faster."
    assert captured_headers["x-goog-api-key"] == "AIza-test-key"
    assert captured["systemInstruction"] == {"parts": [{"text": "Answer from notes."}]}
    assert [c["role"] for c in captured["contents"]] == ["user", "model", "user"]
    assert captured["contents"][0]["parts"] == [{"text": "which python linter did I save?"}]
    assert captured["contents"][1]["parts"] == [{"text": "You saved Ruff."}]
    assert captured["contents"][2]["parts"] == [{"text": "which one is faster?"}]


def test_google_ask_accepts_legacy_prefixes_and_gemini_key_alias(settings):
    settings.ai_model = "google-gla:gemini-4-neon"
    settings.google_api_key = None
    settings.gemini_api_key = "AIza-gemini-alias"

    with respx.mock:
        route = respx.post(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-neon:generateContent"
        ).mock(
            return_value=httpx.Response(
                200,
                json={"candidates": [{"content": {"parts": [{"text": "Saved Ruff."}]}}]},
            )
        )
        answer = complete_with_llm(settings, "system", "question")

    assert answer == "Saved Ruff."
    assert route.called
    assert route.calls[0].request.headers["x-goog-api-key"] == "AIza-gemini-alias"


def test_google_ask_requires_api_key_and_surfaces_api_error(settings):
    settings.ai_model = "google:gemini-helium"
    settings.google_api_key = None
    settings.gemini_api_key = None

    try:
        complete_with_llm(settings, "system", "question")
    except AskSearchError as exc:
        assert "GOOGLE_API_KEY" in str(exc)
    else:
        raise AssertionError("expected AskSearchError")

    settings.google_api_key = "bad-key"
    with respx.mock:
        respx.post(
            "https://generativelanguage.googleapis.com/v1beta/models/gemini-helium:generateContent"
        ).mock(
            return_value=httpx.Response(
                400,
                json={"error": {"message": "API key not valid."}},
            )
        )
        try:
            complete_with_llm(settings, "system", "question")
        except AskSearchError as exc:
            assert "API key not valid." in str(exc)
        else:
            raise AssertionError("expected AskSearchError")


def test_ask_search_api_falls_back_without_llm(client, db_session_factory, settings):
    with db_session_factory() as session:
        _seed_item(
            session,
            collection_slug="coding",
            title="Ruff",
            summary="Fast Python linter written in Rust",
        )
        session.commit()

    def boom(*_args, **_kwargs):
        raise RuntimeError("no model")

    client.app.state.ask_complete = boom
    res = client.post("/api/v1/search/ask", json={"query": "python linter"})
    assert res.status_code == 200
    body = res.json()
    assert body["mode"] == "retrieval"
    assert any(hit["title"] == "Ruff" for hit in body["hits"])


def test_ask_follow_up_uses_prior_question_for_retrieval(client, db_session_factory, settings):
    with db_session_factory() as session:
        _seed_item(
            session,
            collection_slug="coding",
            title="Ruff",
            summary="Fast Python linter written in Rust",
        )
        session.commit()

    captured: dict = {}

    def fake_complete(_settings, _system, user: str, history=None):
        captured["user"] = user
        captured["history"] = history
        return "Ruff is still the match."

    client.app.state.ask_complete = fake_complete
    res = client.post(
        "/api/v1/search/ask",
        json={
            "query": "tell me more",
            "history": [
                {"role": "user", "content": "which python linter did I save?"},
                {"role": "assistant", "content": "You saved Ruff."},
            ],
        },
    )
    assert res.status_code == 200
    body = res.json()
    assert body["mode"] == "llm"
    assert any(hit["title"] == "Ruff" for hit in body["hits"])
    assert captured["history"][0]["content"] == "which python linter did I save?"
    assert "tell me more" in captured["user"]
