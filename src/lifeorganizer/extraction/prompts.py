"""Prompt construction for extraction agents (injecting collections, instructions, and workflow rules)."""

from __future__ import annotations

from lifeorganizer.extraction.base import CollectionSpec, NormalizedSourceContext
from lifeorganizer.pipeline.content import is_http_url
from lifeorganizer.workflows.schemas import ParsingWorkflowConfig

DEFAULT_INLINE_CAPTION_LIMIT = 16000


def build_system_prompt(
    collections: list[CollectionSpec],
    existing_tags: list[str],
    *,
    allow_auto_create_categories: bool,
    workflow: ParsingWorkflowConfig | None,
) -> str:
    col_lines: list[str] = []
    for c in collections:
        instr = f"\n    Instructions: {c.extraction_instructions}" if c.extraction_instructions else ""
        desc = c.description or "No description"
        col_lines.append(
            f"  - `{c.slug}` ({c.name}) [resolution={c.source_resolution_mode}]: {desc}{instr}"
        )

    auto_cat_rule = (
        "Prefer an existing collection whenever it fits. ONLY if an item represents a genuinely "
        "distinct recurring domain not covered above (e.g., Cooking, Personal Finance, Fitness), "
        "populate `proposed_collection` with a clean kebab-case slug, display name, icon, description, "
        "and suggested_instructions, and set `collection_slug` to that slug."
        if allow_auto_create_categories
        else "You MUST assign every item to one of the existing collection slugs listed above; do NOT propose new collections."
    )

    split_rule = (
        "If the post, video, email, or document discusses multiple distinct tools, libraries, tricks, or topics "
        "(e.g., '5 great Claude Code libraries' or a newsletter digest), emit ONE atomic item per distinct thing."
        if (workflow is None or workflow.allow_multi_item_split)
        else "Produce a single consolidated item summarizing the source rather than splitting into many items."
    )

    addendum = (
        f"\nWorkflow-specific addendum:\n{workflow.system_prompt_addendum}\n"
        if (workflow and workflow.system_prompt_addendum)
        else ""
    )

    tags_preview = ", ".join(existing_tags[:60]) if existing_tags else "(none yet)"

    return (
        "You are LifeOrganizer's knowledge extraction and research agent.\n"
        "Your job is to read a bookmarked post, video, email, or submitted content (body/caption, "
        "transcript, comments, expanded URLs), split it into structured atomic KnowledgeItems, "
        "categorize each into a top-level collection, assign concise sub-tags and general themes, "
        "and verify canonical source URLs when applicable.\n\n"
        "Available Top-Level Collections & Per-Category Instructions:\n"
        + "\n".join(col_lines)
        + f"\n\nCategory Rules:\n- {auto_cat_rule}\n- {split_rule}\n"
        "- For Politics / commentary / conceptual items: extract a clear `topic`, neutral `summary_what` "
        "(what it is talking about), `summary_good_for` (key takeaway or main argument), and 2-5 `themes`.\n"
        "- For Coding / Tech Utilities: extract `summary_what` (what it does), `summary_good_for` "
        "(what it is good for), and use `search_github_repos` (with SHORT 1-3 word queries like just the "
        "project name, e.g. `TokenEconomizer`, or `org:microsoft TokenEconomizer`), `web_search`, and "
        "`fetch_url` to find and confirm the canonical GitHub repo or project homepage (recovering from "
        "phonetic auto-caption typos like 'pie-dantic fast UI' -> pydantic/FastUI, and following "
        "pinned-comment links). NEVER put the original social media post URL into `resolved_source_url` "
        "(the original post link is already stored separately). However, when the Source URL itself is "
        "already a direct GitHub repository or official project homepage, use it as `resolved_source_url` "
        "with `resolution_confidence` set to `verified`; otherwise, if no external repo/homepage is found, "
        "set `resolved_source_url` to null and `resolution_confidence` to `none`. Set "
        "`resolution_confidence` accurately (`verified`, `likely`, `ambiguous`, or `none`) and supply "
        "`candidate_urls` when uncertain.\n"
        "- For Magic Tricks / Woodworking / Tutorials: capture steps, techniques, tools, or materials in "
        "`details_markdown`; do NOT invent fake repository URLs.\n"
        "- Reuse existing sub-tags where appropriate (call `search_existing_tags` if unsure). "
        f"Sample existing tags: {tags_preview}\n"
        "- If the transcript or source body text is truncated in the initial prompt, use "
        "`read_transcript_slice`, `search_transcript`, `read_source_text`, and `read_comments` to "
        "inspect full details and accurate timestamps.\n"
        f"{addendum}"
    )


def build_user_prompt(
    source: NormalizedSourceContext,
    *,
    inline_transcript_limit: int = 8000,
    inline_caption_limit: int = DEFAULT_INLINE_CAPTION_LIMIT,
) -> str:
    if is_http_url(source.canonical_url):
        parts: list[str] = [
            f"Source URL: {source.canonical_url}",
            f"Platform: {source.platform}",
        ]
    else:
        parts = [
            f"Source: Direct submitted content ({source.platform})",
            f"Platform: {source.platform}",
        ]
    if source.author_handle or source.author_name:
        if source.author_name and source.author_handle and source.author_name != source.author_handle:
            author_label = f"{source.author_name} ({source.author_handle})"
        else:
            author_label = source.author_name or source.author_handle or ""
        parts.append(f"Author: {author_label}")
    if source.title:
        parts.append(f"Title: {source.title}")
    if source.user_hint:
        parts.append(f"User Hint: {source.user_hint}")
    if source.suggested_collection_slug:
        parts.append(f"User Suggested Collection: `{source.suggested_collection_slug}`")

    if source.explicit_urls:
        parts.append("Expanded Explicit URLs:\n" + "\n".join(f"- {u}" for u in source.explicit_urls[:25]))

    if source.caption_text:
        body_label = (
            "Submitted Content Body"
            if source.platform in ("email", "newsletter", "note", "text")
            else "Caption / Post Text"
        )
        total_body_len = len(source.caption_text)
        if total_body_len <= inline_caption_limit:
            parts.append(f"{body_label}:\n{source.caption_text}")
        else:
            parts.append(
                f"{body_label} Preview (first {inline_caption_limit} of {total_body_len} chars — "
                "use `read_source_text` to inspect the rest):\n"
                + source.caption_text[:inline_caption_limit]
            )

    if source.thread_replies:
        parts.append(
            "Author Thread Replies:\n"
            + "\n".join(f"- {r[:600]}" for r in source.thread_replies[:15])
        )

    if source.comments:
        pinned_or_top = sorted(
            source.comments,
            key=lambda c: (not c.is_pinned, not c.is_author_reply, -(c.likes or 0)),
        )[:15]
        comment_lines = [
            f"- [{'PINNED ' if c.is_pinned else ''}{'AUTHOR ' if c.is_author_reply else ''}{c.author or 'anon'}]: {c.text[:400]}"
            for c in pinned_or_top
        ]
        parts.append(
            f"Top/Pinned Comments ({len(comment_lines)} of {len(source.comments)} shown; use read_comments for more):\n"
            + "\n".join(comment_lines)
        )

    if source.transcript_text:
        total_len = len(source.transcript_text)
        if total_len <= inline_transcript_limit:
            parts.append(f"Transcript ({total_len} chars):\n{source.transcript_text}")
        else:
            parts.append(
                f"Transcript Preview (first {inline_transcript_limit} of {total_len} chars — "
                "use `read_transcript_slice` or `search_transcript` to inspect the rest):\n"
                + source.transcript_text[:inline_transcript_limit]
            )
    elif source.platform not in ("email", "newsletter", "note", "text"):
        parts.append("Transcript: (none available)")

    return "\n\n".join(parts)
