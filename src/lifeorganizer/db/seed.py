"""Idempotent seeding of built-in parsing workflows and default collections."""

from __future__ import annotations

import json
import re

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from lifeorganizer.db.fts import ensure_fts_table
from lifeorganizer.db.models import Base, Collection, CollectionFolder, ParsingWorkflow
from lifeorganizer.db.tags import prune_unused_tags

BUILTIN_WORKFLOWS = [
    {
        "slug": "code-discovery",
        "name": "Code & Utility Discovery",
        "description": "Multi-item extraction for coding libraries and tech utilities with GitHub/web repo verification.",
        "is_default": False,
        "fetch_comments": True,
        "max_comments": 40,
        "transcribe_audio": "auto",
        "extractor_backend": "default",
        "max_agent_turns": 12,
        "max_tool_calls": 20,
        "allow_multi_item_split": True,
        "two_pass_extract": False,
        "system_prompt_addendum": (
            "Extract every distinct coding library, framework, CLI utility, or developer tool mentioned. "
            "Use search_github_repos, web_search, and fetch_url to locate and verify official repositories "
            "even if the transcript contains phonetic transcription errors."
        ),
        "focus_fields_json": json.dumps(
            ["title", "summary_what", "summary_good_for", "source_url", "tags"]
        ),
        "source_resolution_mode": "code_repo",
        "search_providers_json": json.dumps(["github", "web"]),
        "auto_approve_threshold": "never",
        "auto_sync_notion": False,
    },
    {
        "slug": "commentary-themes",
        "name": "Commentary, Politics & Themes",
        "description": "Extracts core topic, neutral summary of arguments, general themes, and cited primary sources.",
        "is_default": False,
        "fetch_comments": True,
        "max_comments": 30,
        "transcribe_audio": "auto",
        "extractor_backend": "default",
        "max_agent_turns": 8,
        "max_tool_calls": 10,
        "allow_multi_item_split": True,
        "two_pass_extract": False,
        "system_prompt_addendum": (
            "Focus on identifying the core topic, a neutral factual summary of what is being discussed, "
            "the main takeaway or argument, general recurring themes, and any explicitly cited reports, "
            "bills, or primary articles. Do not search GitHub for commentary items."
        ),
        "focus_fields_json": json.dumps(
            ["title", "topic", "themes", "summary_what", "summary_good_for", "tags"]
        ),
        "source_resolution_mode": "explicit_only",
        "search_providers_json": json.dumps(["web"]),
        "auto_approve_threshold": "never",
        "auto_sync_notion": False,
    },
    {
        "slug": "tutorial-howto",
        "name": "Tutorials, Magic & Woodworking",
        "description": "Extracts techniques, materials, tools, and step-by-step highlights from instructional videos.",
        "is_default": False,
        "fetch_comments": True,
        "max_comments": 30,
        "transcribe_audio": "auto",
        "extractor_backend": "default",
        "max_agent_turns": 8,
        "max_tool_calls": 10,
        "allow_multi_item_split": True,
        "two_pass_extract": False,
        "system_prompt_addendum": (
            "Summarize the technique, trick, or DIY project clearly. Put key steps, materials, "
            "tools, or prerequisites into details_markdown. Leave resolved_source_url null "
            "(resolution_confidence='none') when the post/video itself is the only source — only "
            "set it for a distinct explicitly linked plans/guide page, and never invent repo links."
        ),
        "focus_fields_json": json.dumps(
            ["title", "summary_what", "summary_good_for", "details_markdown", "tags"]
        ),
        "source_resolution_mode": "explicit_only",
        "search_providers_json": json.dumps([]),
        "auto_approve_threshold": "never",
        "auto_sync_notion": False,
    },
    {
        "slug": "media-recs",
        "name": "Media Recs (TV, Film & Music)",
        "description": "Extracts recommended TV shows, films, albums, and tracks with web review lookups and cover/poster thumbnails.",
        "is_default": False,
        "fetch_comments": True,
        "max_comments": 30,
        "transcribe_audio": "auto",
        "extractor_backend": "default",
        "model_override": None,
        "max_agent_turns": 12,
        "max_tool_calls": 20,
        "allow_multi_item_split": True,
        "two_pass_extract": False,
        "system_prompt_addendum": (
            "Extract each recommended TV show, movie, album, artist, song, or podcast as its own item. "
            "Use web_search to confirm the exact title, release year, streaming/listening platform, and "
            "critic/audience review scores (IMDb, Rotten Tomatoes, Letterboxd, Metacritic, RateYourMusic, Pitchfork). "
            "Set source_url to the canonical IMDb, Letterboxd, Spotify, Bandcamp, or Wikipedia page so cover/poster art can be fetched."
        ),
        "focus_fields_json": json.dumps(
            ["title", "summary_what", "summary_good_for", "details_markdown", "source_url", "tags"]
        ),
        "source_resolution_mode": "code_repo",
        "search_providers_json": json.dumps(["web"]),
        "auto_approve_threshold": "never",
        "auto_sync_notion": False,
    },
    {
        "slug": "recipe-extraction",
        "name": "Recipe & Ingredient Extraction",
        "description": "Extracts structured recipes, separated ingredient amounts/units/items, step-by-step instructions, and macros from videos, comments, and food blogs.",
        "is_default": False,
        "fetch_comments": True,
        "max_comments": 30,
        "transcribe_audio": "auto",
        "extractor_backend": "default",
        "model_override": None,
        "max_agent_turns": 10,
        "max_tool_calls": 15,
        "allow_multi_item_split": True,
        "two_pass_extract": False,
        "system_prompt_addendum": (
            "Extract each distinct recipe as a KnowledgeItem with item_type='recipe' and populate "
            "the structured `recipe` object thoroughly. Check the caption/description first, then "
            "pinned, author, and the first 1-3 comments (creators often post ingredients in the "
            "first comment), then the video transcript. If a caption or comment links directly to "
            "a full recipe webpage, call fetch_url to get exact measurements. Keep `amount` (numeric "
            "when parseable), `unit`, `item` (canonical ingredient name ONLY), `preparation`, and "
            "`aisle` strictly separate whenever possible. Estimate per-serving macros (`nutrition`) "
            "when not stated in the source and set `nutrition.estimated = true` (set `false` only "
            "when explicitly provided by the source). Only set `resolved_source_url` to a direct "
            "recipe webpage URL (never a generic homepage, Linktree, or social media post)."
        ),
        "focus_fields_json": json.dumps(
            ["title", "summary_what", "summary_good_for", "recipe", "details_markdown", "tags"]
        ),
        "source_resolution_mode": "explicit_only",
        "search_providers_json": json.dumps(["web"]),
        "auto_approve_threshold": "never",
        "auto_sync_notion": False,
    },
    {
        "slug": "cocktail-extraction",
        "name": "Cocktail & Drink Extraction",
        "description": "Extracts structured cocktail, mocktail, and drink recipes with fluid bar measurements, glassware, ice, method, garnish, and specs.",
        "is_default": False,
        "fetch_comments": True,
        "max_comments": 30,
        "transcribe_audio": "auto",
        "extractor_backend": "default",
        "model_override": None,
        "max_agent_turns": 10,
        "max_tool_calls": 15,
        "allow_multi_item_split": True,
        "two_pass_extract": False,
        "system_prompt_addendum": (
            "Extract each distinct cocktail, mocktail, syrup, infusion, or specialty drink as a "
            "KnowledgeItem with item_type='cocktail', collection_slug='cocktails', and populate "
            "the structured `recipe` object with `is_cocktail=True`. Check caption/description "
            "first, then pinned, author, and the first 1-3 comments, then the transcript. Default "
            "servings to 1 with servings_unit='cocktail' unless it is a batch/punch. Keep `amount`, "
            "`unit` (`oz`, `ml`, `cl`, `barspoon`, `dash`, `drop`, `part`, etc.), `item` (spirit, "
            "liqueur, juice, or mixer name ONLY), `preparation`, and `aisle` (`spirits_bar` for "
            "liquor/liqueurs/bitters/syrups) strictly separate. Populate `base_spirit`, `method`, "
            "`glassware`, `ice`, `garnish`, and estimated `abv_percent` + `nutrition` (with "
            "`estimated=True` when estimated)."
        ),
        "focus_fields_json": json.dumps(
            ["title", "summary_what", "summary_good_for", "recipe", "details_markdown", "tags"]
        ),
        "source_resolution_mode": "explicit_only",
        "search_providers_json": json.dumps(["web"]),
        "auto_approve_threshold": "never",
        "auto_sync_notion": False,
    },
    {
        "slug": "default-general",
        "name": "Default General Workflow",
        "description": "Balanced fallback workflow assigned to auto-created and newly added collections.",
        "is_default": True,
        "fetch_comments": True,
        "max_comments": 40,
        "transcribe_audio": "auto",
        "extractor_backend": "default",
        "max_agent_turns": 10,
        "max_tool_calls": 15,
        "allow_multi_item_split": True,
        "two_pass_extract": False,
        "system_prompt_addendum": None,
        "focus_fields_json": json.dumps(
            ["title", "topic", "summary_what", "summary_good_for", "tags"]
        ),
        "source_resolution_mode": "explicit_only",
        "search_providers_json": json.dumps(["web"]),
        "auto_approve_threshold": "never",
        "auto_sync_notion": False,
    },
]

BUILTIN_COLLECTIONS = [
    {
        "slug": "coding",
        "name": "Coding",
        "icon": "🧑‍💻",
        "description": "Coding libraries, frameworks, SDKs, AI/agent coding tools, and developer repositories.",
        "extraction_instructions": (
            "Extract each distinct coding library or repository mentioned. Explain what it does and what it is "
            "good for, tag the language/ecosystem (e.g., Python, TypeScript, ClaudeCode, Langchain, UI), "
            "and verify the canonical GitHub repository URL."
        ),
        "workflow_slug": "code-discovery",
        "default_view": "table",
        "sort_order": 10,
    },
    {
        "slug": "tech-utilities",
        "name": "Tech Utilities",
        "icon": "🛠️",
        "description": "Useful CLI tools, desktop/web utilities, self-hosted apps, and workflow productivity software.",
        "extraction_instructions": (
            "Summarize what the utility does, what problem it solves, platform/OS support if mentioned, "
            "and resolve the official homepage or GitHub repository URL."
        ),
        "workflow_slug": "code-discovery",
        "default_view": "table",
        "sort_order": 20,
    },
    {
        "slug": "politics",
        "name": "Politics",
        "icon": "🏛️",
        "description": "Policy, governance, economics, law, elections, geopolitics, and political commentary.",
        "extraction_instructions": (
            "Identify the core topic, summarize neutrally what the post/video is talking about and the main "
            "argument/takeaway, extract 2-5 general themes (e.g., housing-policy, monetary-policy, media-framing), "
            "and preserve any cited reports, bills, or primary articles."
        ),
        "workflow_slug": "commentary-themes",
        "default_view": "table",
        "sort_order": 30,
    },
    {
        "slug": "magic-tricks",
        "name": "Magic Tricks",
        "icon": "🃏",
        "description": "Card tricks, sleight of hand, coin magic, flourishes, and performance tutorials.",
        "extraction_instructions": (
            "Name the trick or sleight, summarize the effect and skill level if apparent, note key moves or "
            "gimmicks in details_markdown, and assign sub-tags like card-tricks, sleight-of-hand, or flourish."
        ),
        "workflow_slug": "tutorial-howto",
        "default_view": "gallery",
        "sort_order": 40,
    },
    {
        "slug": "recipes",
        "name": "Recipes",
        "icon": "🍳",
        "description": "Cooking and baking recipes with structured ingredients, step-by-step instructions, timings, and nutrition.",
        "extraction_instructions": (
            "Extract each recipe with item_type='recipe' and a complete `recipe` object. Check "
            "caption, pinned/author/first 1-3 comments, transcript, and any linked recipe page. "
            "Keep ingredient `amount`, `unit`, `item` (ingredient name only), `preparation`, and "
            "`aisle` cleanly separated. Include numbered instructions with optional `timer_minutes` "
            "and `timestamp_sec`, estimate per-serving macros with `estimated=true` when not "
            "stated, and tag meal type, cuisine, dietary style, and main protein (e.g., dinner, "
            "italian, high-protein, chicken, quick)."
        ),
        "workflow_slug": "recipe-extraction",
        "default_view": "gallery",
        "sort_order": 50,
    },
    {
        "slug": "cocktails",
        "name": "Cocktails & Drinks",
        "icon": "🍸",
        "description": "Cocktails, mocktails, syrups, infusions, and bar specs with fluid measurements, glassware, ice, method, and garnish.",
        "extraction_instructions": (
            "Extract each cocktail, mocktail, syrup, or drink with item_type='cocktail' and a "
            "complete `recipe` object (`is_cocktail=True`). Check caption, pinned/author/first 1-3 "
            "comments, and transcript. Keep `amount`, `unit` (oz, ml, cl, barspoon, dash, part), "
            "`item` (name only), `preparation`, and `aisle` (`spirits_bar` for spirits/liqueurs/"
            "bitters) separate. Populate `base_spirit`, `method`, `glassware`, `ice`, `garnish`, "
            "and estimated `abv_percent` + calories (`estimated=True`). Tag base spirit and style "
            "(e.g., bourbon, gin, mezcal, sour, stirred, tiki, bitter, mocktail)."
        ),
        "workflow_slug": "cocktail-extraction",
        "default_view": "gallery",
        "sort_order": 55,
    },
    {
        "slug": "conceptual-interesting",
        "name": "Conceptual - Interesting",
        "icon": "🧠",
        "description": "Essays, mental models, industry trends, prompting ideas, creative workflows, and notable commentary.",
        "extraction_instructions": (
            "Extract the core idea/topic, why it is interesting or useful, general themes, and concise sub-tags."
        ),
        "workflow_slug": "commentary-themes",
        "default_view": "table",
        "sort_order": 60,
    },
]


BUILTIN_FOLDERS = [
    {
        "slug": "food-drink",
        "name": "Food & Drink",
        "icon": "🍽️",
        "sort_order": 10,
    },
    {
        "slug": "projects-hobbies",
        "name": "Projects & Hobbies",
        "icon": "🛠️",
        "sort_order": 20,
    },
    {
        "slug": "media-entertainment",
        "name": "Media & Entertainment",
        "icon": "🎬",
        "sort_order": 30,
    },
]

_STARTER_FOLDER_RULES: list[tuple[str, set[str], set[str]]] = [
    (
        "food-drink",
        {"recipes", "cocktails", "food", "food-dining", "food-stuff", "cooking", "baking"},
        {
            "recipe",
            "recipes",
            "cocktail",
            "cocktails",
            "food",
            "foods",
            "dining",
            "restaurant",
            "restaurants",
            "cooking",
            "baking",
            "drink",
            "drinks",
            "culinary",
            "beverage",
            "beverages",
            "coffee",
            "wine",
            "beer",
            "bar",
            "kitchen",
            "dessert",
            "desserts",
            "meal",
            "meals",
            "snack",
            "snacks",
            "bbq",
            "grill",
            "grocery",
            "groceries",
        },
    ),
    (
        "projects-hobbies",
        {"coding", "magic-tricks", "diy", "woodworking", "home-improvement", "3d-printing"},
        {
            "diy",
            "coding",
            "code",
            "programming",
            "magic",
            "woodworking",
            "craft",
            "crafts",
            "maker",
            "making",
            "carpentry",
            "handyman",
            "electronics",
        },
    ),
    (
        "media-entertainment",
        {"tv-recs", "media-recs", "film-recs", "music-recs", "tv-shows", "music", "film", "movies"},
        {
            "tv",
            "television",
            "music",
            "film",
            "films",
            "movie",
            "movies",
            "cinema",
            "shows",
            "podcast",
            "podcasts",
            "anime",
            "albums",
            "songs",
            "entertainment",
            "watchlist",
        },
    ),
]


def match_starter_folder_slug(slug: str, name: str) -> str | None:
    """Return the starter folder slug for a collection's slug/name, or None for top-level."""
    norm_slug = slug.strip().lower()
    tokens = set(re.findall(r"[a-z0-9]+", f"{norm_slug} {name.lower()}"))
    for folder_slug, exact_slugs, keywords in _STARTER_FOLDER_RULES:
        if norm_slug in exact_slugs or (tokens & keywords):
            return folder_slug
    return None


def seed_defaults(
    session: Session,
    *,
    ensure_collection_slugs: set[str] | None = None,
    seed_starter_folders: bool = False,
) -> None:
    """Insert built-in workflows, collections, and starter sidebar folders if needed."""
    workflow_by_slug: dict[str, ParsingWorkflow] = {}
    newly_added_workflows: set[str] = set()
    for wf_data in BUILTIN_WORKFLOWS:
        existing = session.scalar(
            select(ParsingWorkflow).where(ParsingWorkflow.slug == wf_data["slug"])
        )
        if existing is None:
            existing = ParsingWorkflow(**wf_data)
            session.add(existing)
            session.flush()
            newly_added_workflows.add(existing.slug)
        workflow_by_slug[existing.slug] = existing

    ensured = set(ensure_collection_slugs or ())
    if "cocktail-extraction" in newly_added_workflows:
        ensured.add("cocktails")

    # Only seed all built-in collections on a fresh DB so user-merged/deleted categories stay gone.
    # For newly introduced built-in features during a schema/workflow upgrade, ensure only those slugs once.
    has_any_collection = session.scalar(select(Collection.id).limit(1)) is not None
    has_any_folder = session.scalar(select(CollectionFolder.id).limit(1)) is not None

    folder_by_slug: dict[str, CollectionFolder] = {}
    should_seed_folders = (not has_any_collection and not has_any_folder) or (
        seed_starter_folders and not has_any_folder
    )
    if should_seed_folders:
        for folder_data in BUILTIN_FOLDERS:
            existing_folder = session.scalar(
                select(CollectionFolder).where(CollectionFolder.slug == folder_data["slug"])
            )
            if existing_folder is None:
                existing_folder = CollectionFolder(**folder_data)
                session.add(existing_folder)
                session.flush()
            folder_by_slug[existing_folder.slug] = existing_folder
    else:
        for existing_folder in session.scalars(select(CollectionFolder)).all():
            folder_by_slug[existing_folder.slug] = existing_folder

    for col_data in BUILTIN_COLLECTIONS:
        if has_any_collection:
            if col_data["slug"] not in ensured:
                continue
            existing_col = session.scalar(
                select(Collection).where(Collection.slug == col_data["slug"])
            )
            if existing_col is not None:
                continue
        wf = workflow_by_slug.get(col_data["workflow_slug"])
        matched_folder_slug = match_starter_folder_slug(col_data["slug"], col_data["name"])
        matched_folder = folder_by_slug.get(matched_folder_slug) if matched_folder_slug else None
        session.add(
            Collection(
                slug=col_data["slug"],
                name=col_data["name"],
                icon=col_data["icon"],
                description=col_data["description"],
                extraction_instructions=col_data["extraction_instructions"],
                workflow_id=wf.id if wf else None,
                folder_id=matched_folder.id if matched_folder else None,
                is_builtin=True,
                auto_created=False,
                default_view=col_data["default_view"],
                sort_order=col_data["sort_order"],
            )
        )
    session.flush()

    # On initial folder migration of an existing DB, group matching ungrouped collections into starter folders.
    if should_seed_folders and has_any_collection:
        for col in session.scalars(select(Collection).where(Collection.folder_id.is_(None))).all():
            matched_folder_slug = match_starter_folder_slug(col.slug, col.name)
            if matched_folder_slug and matched_folder_slug in folder_by_slug:
                col.folder_id = folder_by_slug[matched_folder_slug].id
        session.flush()


def _ensure_column_migrations(engine: Engine) -> tuple[set[str], bool]:
    """Idempotently add new nullable columns to existing SQLite databases.

    Returns (newly_introduced_collection_slugs, folders_newly_migrated) so existing
    databases receive new defaults once without restoring previously deleted items.
    """
    newly_introduced_collections: set[str] = set()
    folders_newly_migrated = False
    with engine.begin() as conn:
        cols = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(knowledge_items)").fetchall()
        }
        if "thumbnail_url" not in cols:
            conn.exec_driver_sql("ALTER TABLE knowledge_items ADD COLUMN thumbnail_url TEXT")
        if "recipe_json" not in cols:
            conn.exec_driver_sql("ALTER TABLE knowledge_items ADD COLUMN recipe_json TEXT")
            newly_introduced_collections.add("recipes")
        if "is_favorite" not in cols:
            conn.exec_driver_sql(
                "ALTER TABLE knowledge_items ADD COLUMN is_favorite BOOLEAN NOT NULL DEFAULT 0"
            )
        if "review_reason" not in cols:
            conn.exec_driver_sql("ALTER TABLE knowledge_items ADD COLUMN review_reason TEXT")
        if "extractor_model" not in cols:
            conn.exec_driver_sql(
                "ALTER TABLE knowledge_items ADD COLUMN extractor_model VARCHAR(120)"
            )

        job_cols = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(ingestion_jobs)").fetchall()
        }
        if "extractor_model" not in job_cols:
            conn.exec_driver_sql(
                "ALTER TABLE ingestion_jobs ADD COLUMN extractor_model VARCHAR(120)"
            )
        if "model_override" not in job_cols:
            conn.exec_driver_sql(
                "ALTER TABLE ingestion_jobs ADD COLUMN model_override VARCHAR(120)"
            )

        collection_cols = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(collections)").fetchall()
        }
        if "folder_id" not in collection_cols:
            conn.exec_driver_sql(
                "ALTER TABLE collections ADD COLUMN folder_id VARCHAR(36) "
                "REFERENCES collection_folders(id) ON DELETE SET NULL"
            )
            folders_newly_migrated = True
    return newly_introduced_collections, folders_newly_migrated


def init_database(engine: Engine) -> None:
    """Create schema tables, FTS5 virtual table, and seed built-in defaults idempotently."""
    Base.metadata.create_all(engine)
    newly_introduced, folders_migrated = _ensure_column_migrations(engine)
    ensure_fts_table(engine)
    with Session(engine) as session:
        seed_defaults(
            session,
            ensure_collection_slugs=newly_introduced,
            seed_starter_folders=folders_migrated,
        )
        prune_unused_tags(session)
        session.commit()
