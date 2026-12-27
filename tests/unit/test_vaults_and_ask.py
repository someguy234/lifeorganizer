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


def test_fts_porter_stemming_stop_words_and_legacy_migration(db_session_factory, tmp_path):
    from sqlalchemy import text

    from lifeorganizer.db.engine import create_db_engine
    from lifeorganizer.db.fts import ensure_fts_table, sanitize_fts_query_any, search_fts_ids_any
    from lifeorganizer.db.seed import init_database

    fts_expr = sanitize_fts_query_any("Find me 3 good snacks and appetizers for summer")
    assert '"Find"' not in fts_expr
    assert '"3"' not in fts_expr
    assert '"snacks"*' in fts_expr
    assert '"appetizers"*' in fts_expr

    with db_session_factory() as session:
        item = _seed_item(
            session,
            collection_slug="recipes",
            title="Pickled Watermelon Rind",
            summary="Crisp appetizer and refreshing summer bite",
            tags=["snack", "summer"],
        )
        session.commit()
        ids = search_fts_ids_any(session, "Find me 3 snacks and appetizers")
        assert item.id in ids

    # Verify automatic migration of a legacy non-porter FTS table
    legacy_db = tmp_path / "legacy_fts.db"
    engine = create_db_engine(legacy_db)
    init_database(engine)
    with engine.begin() as conn:
        conn.execute(text("DROP TABLE knowledge_items_fts"))
        conn.execute(
            text(
                """
                CREATE VIRTUAL TABLE knowledge_items_fts USING fts5(
                    knowledge_item_id UNINDEXED,
                    title, topic, themes_text, summary_what,
                    summary_good_for, details_markdown, user_notes, tag_names, source_excerpt
                )
                """
            )
        )
    ensure_fts_table(engine)
    with engine.begin() as conn:
        sql = conn.execute(
            text("SELECT sql FROM sqlite_master WHERE type='table' AND name='knowledge_items_fts'")
        ).scalar_one()
        assert "porter" in sql.lower()
    engine.dispose()


def test_ask_model_env_override_and_health_exposure(client, settings):
    from lifeorganizer.config import Settings

    default_cfg = Settings(
        _env_file=None,
        LIFEORG_AI_MODEL="google:gemini-helium",
        GOOGLE_API_KEY="k",
    )
    assert default_cfg.effective_ask_model == "google:gemini-helium"

    override_cfg = Settings(
        _env_file=None,
        LIFEORG_AI_MODEL="google:gemini-helium",
        LIFEORG_ASK_MODEL="gemini:gemini-2.5-flash",
        GOOGLE_API_KEY="k",
    )
    assert override_cfg.effective_ask_model == "google:gemini-2.5-flash"

    settings.ai_model = "google:gemini-helium"
    settings.ask_model = "google:gemini-2.5-flash"
    health_res = client.get("/api/v1/health")
    assert health_res.status_code == 200
    assert health_res.json()["ask_model"] == "google:gemini-2.5-flash"


def test_agentic_ask_explores_recipes_skips_cocktails_and_reads_full_recipe(
    db_session_factory, settings
):
    from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

    with db_session_factory() as session:
        # Ensure cocktails collection exists
        cocktails_col = session.scalar(select(Collection).where(Collection.slug == "cocktails"))
        if cocktails_col is None:
            cocktails_col = Collection(slug="cocktails", name="Cocktails & Drinks")
            session.add(cocktails_col)
            session.flush()

        for i in range(6):
            _seed_item(
                session,
                collection_slug="cocktails",
                title=f"Refreshing Summer Afternoon Spritz #{i}",
                summary="Crisp refreshing summer afternoon cocktail with citrus and ice",
                tags=["refreshing", "summer"],
            )

        r1 = _seed_item(
            session,
            collection_slug="recipes",
            title="Pickled Watermelon Rind",
            summary="Crisp sweet-tangy summer snack made from watermelon rind",
            tags=["snack", "summer"],
        )
        r2 = _seed_item(
            session,
            collection_slug="recipes",
            title="Apricot Pistachio Pops",
            summary="Chilled fruity summer popsicles with tahini shell",
            tags=["summer", "frozen-dessert"],
        )
        long_steps = [
            {"step": idx, "text": f"Detailed step {idx} " + ("stir gently " * 14)}
            for idx in range(1, 15)
        ]
        long_steps.append({"step": 15, "text": "FINAL_UNTRUNCATED_STEP_MARKER serve cold."})
        r1.recipe_json = json.dumps(
            {
                "is_cocktail": False,
                "course": "snack",
                "ingredients": [{"item": "watermelon rind", "amount": 2, "unit": "cup"}],
                "instructions": long_steps,
            }
        )
        session.flush()
        upsert_item_fts(session, r1)
        session.commit()
        r1_id, r2_id = r1.id, r2.id

        saw_full_marker = {"value": False}

        def scripted_stream(messages, _info: AgentInfo):
            async def _gen():
                tool_returns = [
                    part
                    for msg in messages
                    for part in getattr(msg, "parts", [])
                    if getattr(part, "part_kind", "") == "tool-return"
                ]
                if len(tool_returns) == 0:
                    yield {
                        0: DeltaToolCall(
                            name="list_tags",
                            json_args=json.dumps({"collection": "recipes"}),
                            tool_call_id="c1",
                        )
                    }
                elif len(tool_returns) == 1:
                    yield {
                        0: DeltaToolCall(
                            name="search_items",
                            json_args=json.dumps(
                                {"collection": "recipes", "tags": ["snack", "summer"]}
                            ),
                            tool_call_id="c2",
                        )
                    }
                elif len(tool_returns) == 2:
                    yield {
                        0: DeltaToolCall(
                            name="get_item_details",
                            json_args=json.dumps({"item_ids": [r1_id, r2_id]}),
                            tool_call_id="c3",
                        )
                    }
                else:
                    details_text = str(tool_returns[-1].content)
                    if "FINAL_UNTRUNCATED_STEP_MARKER" in details_text:
                        saw_full_marker["value"] = True
                    yield (
                        "Here are refreshing summer food recipes from your Recipes collection:\n\n"
                        f"1. **[Pickled Watermelon Rind](#item-{r1_id})** — crisp and refreshing.\n"
                        f"2. **[Chilled Apricot Pops](#item-{r2_id})** — chilled fruity pops."
                    )

            return _gen()

        result = ask_knowledge(
            session,
            settings,
            "Find me 3 good food recipes for a summer afternoon. Snacks, appetizers, something refreshing.",
            agent_model=FunctionModel(stream_function=scripted_stream),
        )

    assert result["mode"] == "llm"
    assert saw_full_marker["value"] is True
    assert [s["tool"] for s in result["trace"]] == [
        "list_tags",
        "search_items",
        "get_item_details",
    ]
    hit_titles = [h["title"] for h in result["hits"]]
    assert "Pickled Watermelon Rind" in hit_titles
    assert "Apricot Pistachio Pops" in hit_titles
    assert all("Spritz" not in title for title in hit_titles)


def test_agentic_ask_enforces_strict_vault_scope(db_session_factory, settings):
    from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

    with db_session_factory() as session:
        coding = session.scalar(select(Collection).where(Collection.slug == "coding"))
        _seed_item(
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
        vault = ObsidianVault(
            slug="coding-only",
            name="Coding Only",
            collection_ids_json=json.dumps([coding.id]),
        )
        session.add(vault)
        session.commit()

        observed_search_outputs: list[str] = []

        def scripted_stream(messages, _info: AgentInfo):
            async def _gen():
                tool_returns = [
                    part
                    for msg in messages
                    for part in getattr(msg, "parts", [])
                    if getattr(part, "part_kind", "") == "tool-return"
                ]
                if len(tool_returns) == 0:
                    yield {
                        0: DeltaToolCall(
                            name="search_items",
                            json_args=json.dumps({"collection": "politics"}),
                            tool_call_id="c1",
                        )
                    }
                elif len(tool_returns) == 1:
                    observed_search_outputs.append(str(tool_returns[-1].content))
                    yield {
                        0: DeltaToolCall(
                            name="search_items",
                            json_args=json.dumps({}),
                            tool_call_id="c2",
                        )
                    }
                else:
                    observed_search_outputs.append(str(tool_returns[-1].content))
                    yield "Only Ruff is in this vault."

            return _gen()

        result = ask_knowledge(
            session,
            settings,
            "What do I have saved?",
            vault=vault,
            agent_model=FunctionModel(stream_function=scripted_stream),
        )

    assert "Zoning Reform" not in "\n".join(observed_search_outputs)
    assert "Ruff" in observed_search_outputs[1]
    assert [h["title"] for h in result["hits"]] == ["Ruff"]


def test_ask_stream_endpoint_emits_sse_events(client, db_session_factory):
    from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

    with db_session_factory() as session:
        _seed_item(
            session,
            collection_slug="recipes",
            title="Pickled Watermelon Rind",
            summary="Refreshing summer snack",
            tags=["snack", "summer"],
        )
        session.commit()

    def stream_fn(messages, _info: AgentInfo):
        async def _gen():
            tool_returns = [
                part
                for msg in messages
                for part in getattr(msg, "parts", [])
                if getattr(part, "part_kind", "") == "tool-return"
            ]
            if len(tool_returns) == 0:
                yield {
                    0: DeltaToolCall(
                        name="search_items",
                        json_args=json.dumps({"collection": "recipes", "tags": ["snack"]}),
                        tool_call_id="call-1",
                    )
                }
            else:
                yield "Try **Pickled "
                yield "Watermelon Rind**!"

        return _gen()

    client.app.state.ask_model_override = FunctionModel(stream_function=stream_fn)
    try:
        res = client.post(
            "/api/v1/search/ask/stream",
            json={"query": "summer snack recipe"},
        )
    finally:
        client.app.state.ask_model_override = None

    assert res.status_code == 200
    assert "text/event-stream" in res.headers["content-type"]
    events = []
    for block in res.text.strip().split("\n\n"):
        for line in block.splitlines():
            if line.startswith("data: "):
                events.append(json.loads(line[6:]))

    types = [ev["type"] for ev in events]
    assert "start" in types
    assert "step" in types
    assert "delta" in types
    assert types[-1] == "done"
    deltas = "".join(ev["delta"] for ev in events if ev["type"] == "delta")
    assert deltas == "Try **Pickled Watermelon Rind**!"
    done_payload = events[-1]["result"]
    assert done_payload["mode"] == "llm"
    assert done_payload["hits"][0]["title"] == "Pickled Watermelon Rind"
    assert len(done_payload["trace"]) == 1
    assert done_payload["trace"][0]["tool"] == "search_items"
