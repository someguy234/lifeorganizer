from __future__ import annotations

import asyncio
from types import SimpleNamespace

import httpx
import respx
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from lifeorganizer.adapters.base import FetchConfig, FetchedComment, FetchedSourcePayload, Platform
from lifeorganizer.adapters.instagram import InstagramAdapter
from lifeorganizer.adapters.web import WebAdapter
from lifeorganizer.api.app import create_app
from lifeorganizer.config import Settings
from lifeorganizer.db.fts import search_fts_ids
from lifeorganizer.db.models import Collection, KnowledgeItem
from lifeorganizer.db.seed import init_database
from lifeorganizer.extraction.base import (
    ExtractedItemDraft,
    ExtractionResult,
    NormalizedSourceContext,
)
from lifeorganizer.extraction.prompts import build_user_prompt
from lifeorganizer.extraction.tools import AgentToolDeps, read_comments
from lifeorganizer.pipeline.orchestrator import PipelineOrchestrator
from lifeorganizer.pipeline.queue import JobQueue
from lifeorganizer.recipes import (
    RecipeData,
    RecipeIngredient,
    RecipeNutrition,
    RecipeStep,
    extract_schema_org_recipe,
    format_recipe_markdown,
    parse_iso8601_duration_minutes,
    parse_numeric_amount,
)
from lifeorganizer.resolution.http_safe import SsrfSafeHttpClient
from lifeorganizer.resolution.search import SearchClient


def test_recipe_ingredient_and_data_parsing():
    assert parse_numeric_amount("1 1/2") == 1.5
    assert parse_numeric_amount("½") == 0.5
    assert parse_numeric_amount("2¼") == 2.25
    assert parse_numeric_amount("to taste") is None
    assert parse_iso8601_duration_minutes("PT15M") == 15
    assert parse_iso8601_duration_minutes("PT1H30M") == 90

    recipe = RecipeData.model_validate(
        {
            "servings": "4 servings",
            "prep_time_minutes": "PT15M",
            "cook_time_minutes": 25,
            "total_time_minutes": 40,
            "cuisine": "Korean",
            "course": "dinner",
            "ingredient_source": "pinned_comment",
            "ingredients": [
                {
                    "group": "Sauce",
                    "amount": "1 1/2",
                    "unit": "tbsp",
                    "item": "gochujang",
                    "aisle": "sauces",
                },
                {
                    "group": "Main",
                    "amount": 1,
                    "amount_max": 2,
                    "unit": "lb",
                    "item": "chicken thighs",
                    "preparation": "boneless skinless, cubed",
                    "aisle": "poultry",
                },
                {
                    "amount_text": "to taste",
                    "item": "kosher salt",
                    "aisle": "seasoning",
                },
            ],
            "instructions": [
                {"step": 1, "text": "Whisk sauce ingredients together.", "timestamp_sec": 12},
                {"step": 2, "text": "Sear chicken until crispy.", "timer_minutes": 8},
            ],
            "nutrition": {
                "calories": "520 kcal",
                "protein_g": "38g",
                "carbs_g": 42,
                "fat_g": 21,
                "estimated": True,
            },
        }
    )

    assert recipe.servings == 4.0
    assert recipe.prep_time_minutes == 15
    assert recipe.ingredient_source == "comment"
    assert recipe.ingredients[0].amount == 1.5
    assert recipe.ingredients[0].unit == "tbsp"
    assert recipe.ingredients[0].item == "gochujang"
    assert recipe.ingredients[0].aisle == "condiments"
    assert recipe.ingredients[1].aisle == "meat_seafood"
    assert recipe.ingredients[2].amount is None
    assert recipe.ingredients[2].amount_text == "to taste"
    assert recipe.ingredients[2].aisle == "spices"
    assert recipe.nutrition is not None
    assert recipe.nutrition.calories == 520
    assert recipe.nutrition.protein_g == 38.0
    assert recipe.nutrition.estimated is True

    md = format_recipe_markdown(recipe)
    assert "## Ingredients" in md
    assert "### Sauce" in md
    assert "- 1.5 tbsp gochujang" in md
    assert "- 1-2 lb chicken thighs, boneless skinless, cubed" in md
    assert "Nutrition per serving _(estimated)_:" in md
    assert "520 kcal" in md


def test_schema_org_recipe_json_ld_extraction_and_web_adapter():
    html_doc = """
    <html><head><title>Best Garlic Pasta</title>
    <script type="application/ld+json">
    {
      "@context": "https://schema.org",
      "@graph": [
        {
          "@type": "Recipe",
          "name": "Crispy Garlic Butter Pasta",
          "description": "Weeknight garlic butter spaghetti.",
          "author": {"@type": "Person", "name": "Chef Ada"},
          "image": ["https://example.com/images/pasta.jpg"],
          "prepTime": "PT10M",
          "cookTime": "PT15M",
          "totalTime": "PT25M",
          "recipeYield": "4 servings",
          "recipeCuisine": "Italian",
          "recipeCategory": "Dinner",
          "recipeIngredient": [
            "12 oz spaghetti",
            "4 tbsp unsalted butter",
            "6 cloves garlic, thinly sliced"
          ],
          "recipeInstructions": [
            {"@type": "HowToStep", "text": "Boil spaghetti in salted water."},
            {"@type": "HowToStep", "text": "Saute garlic in butter and toss with pasta."}
          ],
          "nutrition": {"calories": "490 kcal", "proteinContent": "14 g"}
        }
      ]
    }
    </script></head><body><p>Long food blog backstory...</p></body></html>
    """
    parsed = extract_schema_org_recipe(html_doc, "https://example.com/pasta")
    assert parsed is not None
    assert parsed["name"] == "Crispy Garlic Butter Pasta"
    assert parsed["author"] == "Chef Ada"
    assert parsed["prep_time_minutes"] == 10
    assert parsed["total_time_minutes"] == 25
    assert len(parsed["ingredients"]) == 3
    assert len(parsed["instructions"]) == 2
    assert parsed["image"] == "https://example.com/images/pasta.jpg"

    async def run_fetch():
        with respx.mock(assert_all_called=False) as mock:
            mock.get("https://93.184.216.34/recipes/garlic-pasta").mock(
                return_value=httpx.Response(200, text=html_doc)
            )
            adapter = WebAdapter(http_client=SsrfSafeHttpClient())
            return await adapter.fetch(
                "https://93.184.216.34/recipes/garlic-pasta", config=FetchConfig()
            )

    payload = asyncio.run(run_fetch())
    assert payload.source_method == "schema_org_recipe"
    assert payload.title == "Crispy Garlic Butter Pasta"
    assert payload.thumbnail_url == "https://example.com/images/pasta.jpg"
    assert payload.caption_text is not None
    assert "6 cloves garlic, thinly sliced" in payload.caption_text


def test_long_first_and_author_comments_not_truncated():
    long_recipe_comment = "Full recipe:\n" + "\n".join(
        f"- {i} tbsp ingredient_{i} finely chopped" for i in range(1, 35)
    )
    assert len(long_recipe_comment) > 900

    comments = [
        FetchedComment(author="random_fan", text="Looks delicious!", likes=500, position=4),
        FetchedComment(
            author="chef_creator",
            text=long_recipe_comment,
            likes=5,
            is_author_reply=True,
            position=0,
        ),
        FetchedComment(author="early_bird", text="First comment note", likes=0, position=1),
    ]
    source = NormalizedSourceContext(
        source_post_id="sp-1",
        canonical_url="https://www.instagram.com/reel/ABC123/",
        platform="instagram",
        caption_text="Recipe in the first comment!",
        comments=comments,
    )

    prompt = build_user_prompt(source)
    # Full ingredient list past 400 chars must be preserved
    assert "ingredient_34 finely chopped" in prompt
    assert "AUTHOR" in prompt
    assert "FIRST#1" in prompt

    deps = AgentToolDeps(
        source=source,
        collections=[],
        existing_tags=[],
        search_client=SearchClient(),
        http_client=SsrfSafeHttpClient(),
    )
    ctx = SimpleNamespace(deps=deps)
    out = read_comments(ctx, filter="first", limit=5)  # type: ignore[arg-type]
    assert "ingredient_34 finely chopped" in out
    assert out.index("chef_creator") < out.index("random_fan")


def test_instagram_adapter_marks_author_reply_and_position(monkeypatch):
    fake_info = {
        "id": "REEL123",
        "title": "Crispy Chili Oil Noodles",
        "description": "Recipe in comments!",
        "uploader_id": "ChefNoodles",
        "uploader": "Chef Noodles",
        "comments": [
            {"author": "@chefnoodles", "text": "2 tbsp chili crisp, 8 oz ramen noodles", "like_count": 12},
            {"author": "viewer1", "text": "Yum!", "like_count": 200},
        ],
    }
    monkeypatch.setattr(
        "lifeorganizer.adapters.instagram._fetch_ig_ytdlp_sync",
        lambda url, cfg, download_audio: fake_info,
    )
    adapter = InstagramAdapter()
    payload = asyncio.run(
        adapter.fetch(
            "https://www.instagram.com/reel/REEL123/",
            config=FetchConfig(transcribe_audio="never"),
        )
    )
    assert len(payload.comments) == 2
    assert payload.comments[0].is_author_reply is True
    assert payload.comments[0].position == 0
    assert payload.comments[1].is_author_reply is False
    assert payload.comments[1].position == 1


def test_existing_db_migration_adds_recipe_json_and_recipes_collection(tmp_path):
    db_file = tmp_path / "legacy.db"
    engine = create_engine(f"sqlite:///{db_file}")

    # Simulate an existing pre-recipe database where user deleted `magic-tricks`
    init_database(engine)
    with engine.begin() as conn:
        # Remove recipes collection & rebuild table without recipe_json to emulate older DB
        conn.exec_driver_sql("DELETE FROM collections WHERE slug IN ('recipes', 'magic-tricks')")
        conn.exec_driver_sql("ALTER TABLE knowledge_items DROP COLUMN recipe_json")

    # Running init_database again should migrate recipe_json AND seed `recipes`,
    # WITHOUT recreating the user-deleted `magic-tricks` collection.
    init_database(engine)
    with Session(engine) as session:
        slugs = {c.slug for c in session.scalars(select(Collection)).all()}
        assert "recipes" in slugs
        assert "magic-tricks" not in slugs
        recipes_col = session.scalar(select(Collection).where(Collection.slug == "recipes"))
        assert recipes_col is not None
        assert recipes_col.default_view == "gallery"
        assert recipes_col.workflow is not None
        assert recipes_col.workflow.slug == "recipe-extraction"
    engine.dispose()


class _FakeRecipeRegistry:
    def canonicalize(self, url: str):
        return url, Platform.INSTAGRAM

    async def fetch(self, canonical_url: str, *, config: FetchConfig) -> FetchedSourcePayload:
        return FetchedSourcePayload(
            canonical_url=canonical_url,
            platform=Platform.INSTAGRAM,
            title="Honey Gochujang Chicken",
            caption_text="Ingredients are in my first comment!",
            comments=[
                FetchedComment(
                    author="chef",
                    text="2 tbsp gochujang, 2 tbsp honey, 1.5 lb chicken thighs",
                    is_author_reply=True,
                    position=0,
                )
            ],
            source_method="yt_dlp",
        )


class _FakeRecipeExtractor:
    name = "pydantic_ai"

    async def extract(self, source, collections, existing_tags, **kwargs) -> ExtractionResult:
        return ExtractionResult(
            items=[
                ExtractedItemDraft(
                    title="Honey Gochujang Chicken",
                    collection_slug="recipes",
                    item_type="recipe",
                    summary_what="Sticky sweet-and-spicy seared chicken thighs.",
                    summary_good_for="Fast 25-minute high-protein weeknight dinner.",
                    tags=["dinner", "korean", "chicken"],
                    recipe=RecipeData(
                        servings=4,
                        servings_unit="servings",
                        prep_time_minutes=10,
                        cook_time_minutes=15,
                        total_time_minutes=25,
                        cuisine="Korean",
                        course="dinner",
                        ingredient_source="comment",
                        ingredients=[
                            RecipeIngredient(
                                amount=2, unit="tbsp", item="gochujang", aisle="condiments"
                            ),
                            RecipeIngredient(
                                amount=1.5,
                                unit="lb",
                                item="chicken thighs",
                                preparation="cut into bite-size pieces",
                                aisle="meat_seafood",
                            ),
                        ],
                        instructions=[
                            RecipeStep(step=1, text="Whisk gochujang and honey."),
                            RecipeStep(step=2, text="Sear chicken and glaze.", timer_minutes=8),
                        ],
                        nutrition=RecipeNutrition(
                            calories=430,
                            protein_g=36,
                            carbs_g=24,
                            fat_g=20,
                            estimated=True,
                        ),
                    ),
                )
            ],
            extractor_model="test-fake",
        )


def test_recipe_pipeline_fts_and_api_patch(settings: Settings):
    from fastapi.testclient import TestClient

    orch = PipelineOrchestrator(
        settings=settings,
        registry=_FakeRecipeRegistry(),  # type: ignore[arg-type]
        extractor_backends={"pydantic_ai": _FakeRecipeExtractor()},
    )
    app = create_app(settings=settings, start_worker=False, orchestrator=orch)
    queue = JobQueue(registry=_FakeRecipeRegistry())  # type: ignore[arg-type]

    with app.state.session_factory() as session:
        _, job, _ = queue.enqueue_url(session, url="https://www.instagram.com/reel/RECIPE1/")
        session.commit()
        assert job is not None
        asyncio.run(orch.process_job(session, job))

        item = session.scalar(select(KnowledgeItem))
        assert item is not None
        assert item.item_type == "recipe"
        assert item.recipe_json is not None
        assert item.details_markdown is not None
        assert "gochujang" in item.details_markdown
        # FTS5 indexes ingredient names
        assert item.id in search_fts_ids(session, "gochujang")
        item_id = item.id

    with TestClient(app) as client:
        res = client.get(f"/api/v1/items/{item_id}")
        assert res.status_code == 200
        body = res.json()
        assert body["recipe"]["servings"] == 4.0
        assert body["recipe"]["ingredients"][0]["amount"] == 2.0
        assert body["recipe"]["ingredients"][0]["item"] == "gochujang"
        assert body["recipe"]["nutrition"]["estimated"] is True

        # Update structured ingredients via PATCH and verify details_markdown + FTS5 refresh
        updated_recipe = body["recipe"]
        updated_recipe["ingredients"].append(
            {"amount": 3, "unit": "clove", "item": "black garlic", "aisle": "produce"}
        )
        patch_res = client.patch(f"/api/v1/items/{item_id}", json={"recipe": updated_recipe})
        assert patch_res.status_code == 200
        patched = patch_res.json()
        assert len(patched["recipe"]["ingredients"]) == 3
        assert "black garlic" in (patched["details_markdown"] or "")

        search_res = client.get("/api/v1/items", params={"q": "black garlic"})
        assert search_res.status_code == 200
        assert search_res.json()["total"] == 1

        # Toggle favorite via PATCH and filter via ?favorite=true/false
        assert client.get("/api/v1/items", params={"favorite": "true"}).json()["total"] == 0
        fav_res = client.patch(f"/api/v1/items/{item_id}", json={"is_favorite": True})
        assert fav_res.status_code == 200
        assert fav_res.json()["is_favorite"] is True
        assert client.get("/api/v1/items", params={"favorite": "true"}).json()["total"] == 1
        assert client.get("/api/v1/items", params={"favorite": "false"}).json()["total"] == 0
        unfav_res = client.patch(f"/api/v1/items/{item_id}", json={"is_favorite": False})
        assert unfav_res.status_code == 200
        assert unfav_res.json()["is_favorite"] is False


def test_cocktail_schema_markdown_and_upgrade_migration(tmp_path):
    cocktail = RecipeData.model_validate(
        {
            "is_cocktail": True,
            "servings": 1,
            "servings_unit": "cocktail",
            "base_spirit": "Mezcal",
            "method": "Stirred",
            "glassware": "Nick & Nora",
            "ice": "None (up)",
            "garnish": "Expressed grapefruit peel",
            "abv_percent": "26%",
            "ingredients": [
                {"amount": 1.5, "unit": "oz", "item": "mezcal", "aisle": "spirits"},
                {"amount": 0.75, "unit": "oz", "item": "sweet vermouth", "aisle": "liqueur"},
                {"amount": 2, "unit": "dash", "item": "orange bitters", "aisle": "bitters"},
            ],
            "instructions": [
                {"step": 1, "text": "Stir with ice for 30 seconds and strain into chilled glass."}
            ],
        }
    )
    assert cocktail.is_cocktail is True
    assert cocktail.abv_percent == 26.0
    assert cocktail.ingredients[0].aisle == "spirits_bar"
    assert cocktail.ingredients[1].aisle == "spirits_bar"
    assert cocktail.ingredients[2].aisle == "spirits_bar"

    md = format_recipe_markdown(cocktail)
    assert "**Base Spirit:** Mezcal" in md
    assert "**Method:** Stirred" in md
    assert "**Glassware:** Nick & Nora" in md
    assert "**Garnish:** Expressed grapefruit peel" in md
    assert "**ABV:** ~26%" in md

    # Simulate an existing DB that already has `recipes` + `recipe_json` but not `cocktails` yet
    db_file = tmp_path / "upgrade_cocktails.db"
    engine = create_engine(f"sqlite:///{db_file}")
    init_database(engine)
    with engine.begin() as conn:
        conn.exec_driver_sql("DELETE FROM collections WHERE slug IN ('cocktails', 'magic-tricks')")
        conn.exec_driver_sql("DELETE FROM parsing_workflows WHERE slug = 'cocktail-extraction'")

    # Re-running init_database adds `cocktail-extraction` + `cocktails`, without restoring `magic-tricks`
    init_database(engine)
    with Session(engine) as session:
        slugs = {c.slug for c in session.scalars(select(Collection)).all()}
        assert "cocktails" in slugs
        assert "recipes" in slugs
        assert "magic-tricks" not in slugs
        col = session.scalar(select(Collection).where(Collection.slug == "cocktails"))
        assert col is not None
        assert col.default_view == "gallery"
        assert col.workflow is not None
        assert col.workflow.slug == "cocktail-extraction"

    # Deleting cocktails afterwards should stay deleted on subsequent restarts
    with engine.begin() as conn:
        conn.exec_driver_sql("DELETE FROM collections WHERE slug = 'cocktails'")
    init_database(engine)
    with Session(engine) as session:
        slugs_after = {c.slug for c in session.scalars(select(Collection)).all()}
        assert "cocktails" not in slugs_after
    engine.dispose()


def test_needs_review_reason_persisted_and_inferred_for_legacy_items(settings: Settings):
    from fastapi.testclient import TestClient

    from lifeorganizer.db.models import SourcePost

    class _MissingIngredientsExtractor:
        name = "pydantic_ai"

        async def extract(self, source, collections, existing_tags, **kwargs) -> ExtractionResult:
            return ExtractionResult(
                items=[
                    ExtractedItemDraft(
                        title="Silent Reel Pasta",
                        collection_slug="recipes",
                        item_type="recipe",
                        summary_what="Creamy pasta shown with no written recipe.",
                        summary_good_for="Quick dinner.",
                        recipe=RecipeData(ingredients=[], instructions=[]),
                    )
                ],
                extractor_model="test-fake",
            )

    orch = PipelineOrchestrator(
        settings=settings,
        registry=_FakeRecipeRegistry(),  # type: ignore[arg-type]
        extractor_backends={"pydantic_ai": _MissingIngredientsExtractor()},
    )
    app = create_app(settings=settings, start_worker=False, orchestrator=orch)
    queue = JobQueue(registry=_FakeRecipeRegistry())  # type: ignore[arg-type]

    with app.state.session_factory() as session:
        _, job, _ = queue.enqueue_url(session, url="https://www.instagram.com/reel/NOING1/")
        session.commit()
        assert job is not None
        asyncio.run(orch.process_job(session, job))
        recipe_item = session.scalar(select(KnowledgeItem))
        assert recipe_item is not None
        assert recipe_item.review_status == "needs_review"
        assert recipe_item.review_reason is not None
        assert "ingredients" in recipe_item.review_reason.lower()
        recipe_item_id = recipe_item.id

        # Also create a legacy needs_review coding item with review_reason=None
        coding_col = session.scalar(select(Collection).where(Collection.slug == "coding"))
        assert coding_col is not None
        sp = SourcePost(
            canonical_url="https://example.com/legacy-post",
            submitted_url="https://example.com/legacy-post",
            platform="web",
            title="Legacy post",
        )
        session.add(sp)
        session.flush()
        legacy_item = KnowledgeItem(
            source_post_id=sp.id,
            collection_id=coding_col.id,
            title="LegacyLib",
            item_type="coding_library",
            summary_what="A coding library.",
            summary_good_for="Testing legacy review inference.",
            source_url=None,
            source_url_confidence="none",
            review_status="needs_review",
            review_reason=None,
        )
        session.add(legacy_item)
        session.commit()
        legacy_id = legacy_item.id

    with TestClient(app) as client:
        # Newly ingested recipe has stored review_reason
        r1 = client.get(f"/api/v1/items/{recipe_item_id}").json()
        assert "ingredients" in (r1["review_reason"] or "").lower()

        # Legacy item without stored review_reason gets an inferred reason automatically
        r2 = client.get(f"/api/v1/items/{legacy_id}").json()
        assert "GitHub repository" in (r2["review_reason"] or "")

        # Approving clears review_reason
        r3 = client.patch(f"/api/v1/items/{recipe_item_id}", json={"review_status": "approved"}).json()
        assert r3["review_status"] == "approved"
        assert r3["review_reason"] is None


def test_recipe_without_external_source_url_does_not_need_review(settings: Settings):
    class _PostOnlyRecipeExtractor:
        name = "pydantic_ai"

        async def extract(self, source, collections, existing_tags, **kwargs) -> ExtractionResult:
            return ExtractionResult(
                items=[
                    ExtractedItemDraft(
                        title="Crispy Smash Tacos",
                        collection_slug="recipes",
                        item_type="recipe",
                        summary_what="Crispy tortilla smash burger tacos.",
                        summary_good_for="15-minute weeknight dinner.",
                        # Agent echoes post URL and mentions a linktree — neither should flag needs_review
                        resolved_source_url=source.canonical_url,
                        mentioned_urls=["https://linktr.ee/chef"],
                        recipe=RecipeData(
                            servings=4,
                            ingredients=[
                                RecipeIngredient(amount=1, unit="lb", item="ground beef"),
                                RecipeIngredient(amount=8, item="small flour tortillas"),
                            ],
                            instructions=[RecipeStep(step=1, text="Smash beef onto tortillas and sear.")],
                        ),
                    )
                ],
                extractor_model="test-fake",
            )

    orch = PipelineOrchestrator(
        settings=settings,
        registry=_FakeRecipeRegistry(),  # type: ignore[arg-type]
        extractor_backends={"pydantic_ai": _PostOnlyRecipeExtractor()},
    )
    app = create_app(settings=settings, start_worker=False, orchestrator=orch)
    queue = JobQueue(registry=_FakeRecipeRegistry())  # type: ignore[arg-type]

    with app.state.session_factory() as session:
        _, job, _ = queue.enqueue_url(session, url="https://www.instagram.com/reel/TACOS1/")
        session.commit()
        assert job is not None
        asyncio.run(orch.process_job(session, job))
        item = session.scalar(select(KnowledgeItem))
        assert item is not None
        assert item.source_url is None
        assert item.review_status == "pending_review"
        assert item.review_reason is None
        assert job.status == "completed"



