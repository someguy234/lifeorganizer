"""Idempotent seeding of built-in parsing workflows and default collections."""

from __future__ import annotations

import json

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from lifeorganizer.db.fts import ensure_fts_table
from lifeorganizer.db.models import Base, Collection, ParsingWorkflow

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
            "Summarize the technique, trick, or project clearly. Put key steps, materials, tools, "
            "or prerequisites into details_markdown. Keep the original video URL and do not invent repo links."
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


def seed_defaults(session: Session) -> None:
    """Insert built-in workflows and collections if they do not already exist."""
    workflow_by_slug: dict[str, ParsingWorkflow] = {}
    for wf_data in BUILTIN_WORKFLOWS:
        existing = session.scalar(
            select(ParsingWorkflow).where(ParsingWorkflow.slug == wf_data["slug"])
        )
        if existing is None:
            existing = ParsingWorkflow(**wf_data)
            session.add(existing)
            session.flush()
        workflow_by_slug[existing.slug] = existing

    # Only seed built-in collections on a fresh DB so user-merged/deleted categories stay gone.
    has_any_collection = session.scalar(select(Collection.id).limit(1)) is not None
    if not has_any_collection:
        for col_data in BUILTIN_COLLECTIONS:
            wf = workflow_by_slug.get(col_data["workflow_slug"])
            session.add(
                Collection(
                    slug=col_data["slug"],
                    name=col_data["name"],
                    icon=col_data["icon"],
                    description=col_data["description"],
                    extraction_instructions=col_data["extraction_instructions"],
                    workflow_id=wf.id if wf else None,
                    is_builtin=True,
                    auto_created=False,
                    default_view=col_data["default_view"],
                    sort_order=col_data["sort_order"],
                )
            )
    session.flush()


def _ensure_column_migrations(engine: Engine) -> None:
    """Idempotently add new nullable columns to existing SQLite databases."""
    with engine.begin() as conn:
        cols = {
            row[1]
            for row in conn.exec_driver_sql("PRAGMA table_info(knowledge_items)").fetchall()
        }
        if "thumbnail_url" not in cols:
            conn.exec_driver_sql("ALTER TABLE knowledge_items ADD COLUMN thumbnail_url TEXT")


def init_database(engine: Engine) -> None:
    """Create schema tables, FTS5 virtual table, and seed built-in defaults idempotently."""
    Base.metadata.create_all(engine)
    _ensure_column_migrations(engine)
    ensure_fts_table(engine)
    with Session(engine) as session:
        seed_defaults(session)
        session.commit()
