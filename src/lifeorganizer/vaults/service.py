"""Generate and keep Obsidian vaults in sync with selected knowledge collections."""

from __future__ import annotations

import json
import logging
import re
import shutil
import zipfile
from collections import defaultdict
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from lifeorganizer.config import Settings
from lifeorganizer.db.models import Collection, KnowledgeItem, ObsidianVault, utcnow
from lifeorganizer.recipes import format_recipe_markdown, parse_recipe_json
from lifeorganizer.workflows.service import slugify

logger = logging.getLogger(__name__)

_UNSAFE_FILENAME = re.compile(r'[\\/:*?"<>|#^[\]]+')
_MANIFEST_REL = ".lifeorg/manifest.json"


class VaultError(ValueError):
    """Raised when a vault path or configuration is invalid."""


def vault_root(settings: Settings, vault: ObsidianVault) -> Path:
    return (settings.vaults_dir.expanduser().resolve() / vault.slug).resolve()


def parse_id_list(raw: str | None) -> list[str]:
    try:
        data = json.loads(raw or "[]")
    except json.JSONDecodeError:
        return []
    return [str(v).strip() for v in data if str(v).strip()]


def serialize_vault(vault: ObsidianVault, settings: Settings) -> dict:
    root = vault_root(settings, vault)
    return {
        "id": vault.id,
        "slug": vault.slug,
        "name": vault.name,
        "collection_ids": parse_id_list(vault.collection_ids_json),
        "tag_slugs": parse_id_list(vault.tag_slugs_json),
        "include_archived": vault.include_archived,
        "auto_sync": vault.auto_sync,
        "last_synced_at": vault.last_synced_at.isoformat() if vault.last_synced_at else None,
        "last_error": vault.last_error,
        "note_count": vault.note_count,
        "path": str(root),
        "created_at": vault.created_at.isoformat() if vault.created_at else None,
        "updated_at": vault.updated_at.isoformat() if vault.updated_at else None,
    }


def unique_vault_slug(session: Session, name: str, *, exclude_id: str | None = None) -> str:
    base = slugify(name) or "vault"
    candidate = base
    n = 2
    while True:
        existing = session.scalar(select(ObsidianVault).where(ObsidianVault.slug == candidate))
        if existing is None or existing.id == exclude_id:
            return candidate
        candidate = f"{base}-{n}"
        n += 1


def _safe_name(value: str, *, fallback: str = "untitled") -> str:
    cleaned = _UNSAFE_FILENAME.sub("-", (value or "").strip()).strip(" .")
    cleaned = re.sub(r"\s+", " ", cleaned)
    return (cleaned[:80] or fallback).rstrip(" .")


def _themes(item: KnowledgeItem) -> list[str]:
    try:
        raw = json.loads(item.themes_json or "[]")
    except json.JSONDecodeError:
        return []
    return [str(t).strip() for t in raw if str(t).strip()]


def _yaml_escape(value: str) -> str:
    if value == "" or any(ch in value for ch in ":#{}[]&*!|>'\"%@`"):
        return json.dumps(value, ensure_ascii=False)
    return value


def _frontmatter(fields: dict[str, object]) -> str:
    lines = ["---"]
    for key, value in fields.items():
        if value is None or value == "" or value == []:
            continue
        if isinstance(value, bool):
            lines.append(f"{key}: {'true' if value else 'false'}")
        elif isinstance(value, list):
            lines.append(f"{key}:")
            for entry in value:
                lines.append(f"  - {_yaml_escape(str(entry))}")
        else:
            lines.append(f"{key}: {_yaml_escape(str(value))}")
    lines.append("---")
    return "\n".join(lines)


def matching_items(session: Session, vault: ObsidianVault) -> list[KnowledgeItem]:
    collection_ids = parse_id_list(vault.collection_ids_json)
    tag_slugs = {slugify(s) for s in parse_id_list(vault.tag_slugs_json)}
    stmt = select(KnowledgeItem).options(
        selectinload(KnowledgeItem.tags),
        selectinload(KnowledgeItem.collection),
        selectinload(KnowledgeItem.source_post),
    )
    if not vault.include_archived:
        stmt = stmt.where(KnowledgeItem.review_status != "archived")
    if collection_ids:
        stmt = stmt.where(KnowledgeItem.collection_id.in_(collection_ids))
    items = list(session.scalars(stmt).all())
    if tag_slugs:
        items = [
            item
            for item in items
            if tag_slugs.intersection({t.slug for t in (item.tags or [])})
        ]
    items.sort(key=lambda it: ((it.collection.name if it.collection else ""), it.title.lower()))
    return items


def _collection_folder(item: KnowledgeItem) -> str:
    col = item.collection
    if col is None:
        return "Uncategorized"
    return _safe_name(col.name, fallback=col.slug or "Uncategorized")


def _assign_note_paths(items: list[KnowledgeItem]) -> dict[str, str]:
    used: set[str] = set()
    paths: dict[str, str] = {}
    for item in items:
        folder = _collection_folder(item)
        base = _safe_name(item.title, fallback=item.id[:8])
        rel = f"{folder}/{base}.md"
        if rel.lower() in used:
            rel = f"{folder}/{base} ({item.id[:8]}).md"
        used.add(rel.lower())
        paths[item.id] = rel
    return paths


def _wikilink(rel_path: str, label: str | None = None) -> str:
    target = rel_path[:-3] if rel_path.endswith(".md") else rel_path
    if label and label != Path(target).name:
        return f"[[{target}|{label}]]"
    return f"[[{target}]]"


def render_item_note(
    item: KnowledgeItem,
    *,
    note_paths: dict[str, str],
    related: list[KnowledgeItem],
) -> str:
    tags = [t.name for t in (item.tags or [])]
    tag_slugs = [t.slug for t in (item.tags or [])]
    themes = _themes(item)
    col = item.collection
    folder = _collection_folder(item)
    source_post = item.source_post
    source_http_url = (
        source_post.canonical_url
        if (
            source_post
            and source_post.canonical_url
            and source_post.canonical_url.startswith(("http://", "https://"))
        )
        else ""
    )
    parsed_recipe = parse_recipe_json(item.recipe_json)
    fields = {
        "id": item.id,
        "title": item.title,
        "collection": col.slug if col else "",
        "collection_name": col.name if col else "",
        "topic": item.topic or "",
        "item_type": item.item_type,
        "tags": tags,
        "themes": themes,
        "source_url": item.source_url or "",
        "original_post": source_http_url,
        "source_platform": source_post.platform if source_post else "",
        "review_status": item.review_status,
        "favorite": True if item.is_favorite else None,
        "item_date": item.item_date.date().isoformat() if item.item_date else "",
        "aliases": [item.title],
    }
    if parsed_recipe is not None:
        if parsed_recipe.servings is not None:
            fields["servings"] = parsed_recipe.servings
        if parsed_recipe.total_time_minutes is not None:
            fields["total_time_minutes"] = parsed_recipe.total_time_minutes
        if parsed_recipe.cuisine:
            fields["cuisine"] = parsed_recipe.cuisine
        if parsed_recipe.course:
            fields["course"] = parsed_recipe.course
        if parsed_recipe.base_spirit:
            fields["base_spirit"] = parsed_recipe.base_spirit
        if parsed_recipe.method:
            fields["method"] = parsed_recipe.method
        if parsed_recipe.glassware:
            fields["glassware"] = parsed_recipe.glassware
        if parsed_recipe.garnish:
            fields["garnish"] = parsed_recipe.garnish
    lines = [_frontmatter(fields), "", f"# {item.title}", ""]
    if item.topic:
        lines.extend([f"**Topic:** {item.topic}", ""])
    lines.extend(
        [
            f"**What it is:** {item.summary_what}",
            "",
            f"**Good for:** {item.summary_good_for}",
            "",
        ]
    )
    meta: list[str] = []
    if item.source_url:
        meta.append(f"- **Source:** {item.source_url}")
    if source_http_url:
        meta.append(f"- **Original post:** {source_http_url}")
    elif source_post:
        src_label = source_post.title or source_post.platform
        if source_post.author_handle:
            src_label = f"{src_label} ({source_post.author_handle})"
        meta.append(f"- **Original source ({source_post.platform}):** {src_label}")
    if tags:
        tag_links = ", ".join(_wikilink(f"Tags/{_safe_name(t.slug)}", t.name) for t in item.tags)
        meta.append(f"- **Tags:** {tag_links}")
    if themes:
        meta.append(f"- **Themes:** {', '.join(themes)}")
    meta.append(f"- **Collection:** {_wikilink(f'{folder}/_Index', col.name if col else folder)}")
    if meta:
        lines.extend(meta)
        lines.append("")
    details_md = item.details_markdown.strip() if item.details_markdown and item.details_markdown.strip() else ""
    if not details_md and parsed_recipe is not None:
        details_md = format_recipe_markdown(parsed_recipe)
    if details_md:
        lines.extend(["## Details", "", details_md, ""])
    if item.user_notes and item.user_notes.strip():
        lines.extend(["## Notes", "", item.user_notes.strip(), ""])
    if item.provenance_quote:
        lines.extend(["## Provenance", "", f"> {item.provenance_quote.strip()}", ""])
    if related:
        lines.append("## Related")
        lines.append("")
        for other in related:
            rel = note_paths.get(other.id)
            if rel:
                lines.append(f"- {_wikilink(rel, other.title)}")
        lines.append("")
    if tag_slugs:
        lines.append(f"Tags: {' '.join('#' + s for s in tag_slugs)}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _related_items(item: KnowledgeItem, pool: list[KnowledgeItem], *, limit: int = 5) -> list[KnowledgeItem]:
    tag_ids = {t.id for t in (item.tags or [])}
    scored: list[tuple[int, KnowledgeItem]] = []
    for other in pool:
        if other.id == item.id:
            continue
        shared = len(tag_ids.intersection({t.id for t in (other.tags or [])}))
        same_col = 1 if other.collection_id == item.collection_id else 0
        score = shared * 3 + same_col
        if score:
            scored.append((score, other))
    scored.sort(key=lambda pair: (-pair[0], pair[1].title.lower()))
    return [other for _, other in scored[:limit]]


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def _obsidian_config(root: Path) -> None:
    _write(
        root / ".obsidian" / "app.json",
        json.dumps({"alwaysUpdateLinks": True, "newFileLocation": "folder"}, indent=2) + "\n",
    )


def rebuild_vault(session: Session, vault: ObsidianVault, settings: Settings) -> dict:
    """Rewrite the vault directory from the current matching knowledge items."""
    root = vault_root(settings, vault)
    settings.vaults_dir.expanduser().resolve().mkdir(parents=True, exist_ok=True)
    root.mkdir(parents=True, exist_ok=True)

    items = matching_items(session, vault)
    note_paths = _assign_note_paths(items)
    keep: set[Path] = set()

    by_collection: dict[str, list[KnowledgeItem]] = defaultdict(list)
    by_tag: dict[str, list[KnowledgeItem]] = defaultdict(list)
    collection_meta: dict[str, Collection] = {}

    for item in items:
        folder = _collection_folder(item)
        by_collection[folder].append(item)
        if item.collection is not None:
            collection_meta[folder] = item.collection
        for tag in item.tags or []:
            by_tag[tag.slug].append(item)

        rel = note_paths[item.id]
        note_path = root / rel
        _write(
            note_path,
            render_item_note(
                item,
                note_paths=note_paths,
                related=_related_items(item, items),
            ),
        )
        keep.add(note_path.resolve())

    generated = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    index_lines = [
        _frontmatter({"title": vault.name, "vault": vault.slug, "tags": ["lifeorganizer", "index"]}),
        "",
        f"# {vault.name}",
        "",
        f"Generated: {generated}",
        f"Notes: {len(items)}",
        "",
        "Open this folder as an Obsidian vault. Notes stay in sync with the selected LifeOrganizer topics.",
        "",
        "## Collections",
        "",
    ]
    for folder in sorted(by_collection):
        col = collection_meta.get(folder)
        label = col.name if col else folder
        index_lines.append(
            f"- {_wikilink(f'{folder}/_Index', label)} ({len(by_collection[folder])})"
        )
    if by_tag:
        index_lines.extend(["", "## Tags", ""])
        for tag_slug in sorted(by_tag):
            index_lines.append(
                f"- {_wikilink(f'Tags/{_safe_name(tag_slug)}', tag_slug)} ({len(by_tag[tag_slug])})"
            )
    index_path = root / "Index.md"
    _write(index_path, "\n".join(index_lines).rstrip() + "\n")
    keep.add(index_path.resolve())

    readme_path = root / "README.md"
    _write(
        readme_path,
        "\n".join(
            [
                f"# {vault.name}",
                "",
                "This Obsidian vault is generated by LifeOrganizer.",
                "Start at [[Index]].",
                "",
            ]
        ),
    )
    keep.add(readme_path.resolve())

    for folder, col_items in by_collection.items():
        col = collection_meta.get(folder)
        lines = [
            _frontmatter(
                {
                    "title": col.name if col else folder,
                    "collection": col.slug if col else "",
                    "tags": ["lifeorganizer", "collection"],
                }
            ),
            "",
            f"# {col.name if col else folder}",
            "",
        ]
        if col and col.description:
            lines.extend([col.description, ""])
        lines.append("Back to [[Index]]")
        lines.append("")
        for item in sorted(col_items, key=lambda it: it.title.lower()):
            lines.append(f"- {_wikilink(note_paths[item.id], item.title)}")
        col_index = root / folder / "_Index.md"
        _write(col_index, "\n".join(lines).rstrip() + "\n")
        keep.add(col_index.resolve())

    for tag_slug, tag_items in by_tag.items():
        tag_name = next(
            (t.name for item in tag_items for t in (item.tags or []) if t.slug == tag_slug),
            tag_slug,
        )
        lines = [
            _frontmatter({"title": tag_name, "tags": ["lifeorganizer", tag_slug]}),
            "",
            f"# {tag_name}",
            "",
            "Back to [[Index]]",
            "",
        ]
        for item in sorted(tag_items, key=lambda it: it.title.lower()):
            lines.append(f"- {_wikilink(note_paths[item.id], item.title)}")
        tag_path = root / "Tags" / f"{_safe_name(tag_slug)}.md"
        _write(tag_path, "\n".join(lines).rstrip() + "\n")
        keep.add(tag_path.resolve())

    manifest = {
        "vault_id": vault.id,
        "slug": vault.slug,
        "generated_at": generated,
        "notes": [
            {
                "item_id": item.id,
                "path": note_paths[item.id],
                "title": item.title,
                "collection": item.collection.slug if item.collection else "",
            }
            for item in items
        ],
    }
    manifest_path = root / _MANIFEST_REL
    _write(manifest_path, json.dumps(manifest, indent=2) + "\n")
    keep.add(manifest_path.resolve())
    _obsidian_config(root)
    keep.add((root / ".obsidian" / "app.json").resolve())

    for path in root.rglob("*"):
        if not path.is_file():
            continue
        resolved = path.resolve()
        if resolved in keep:
            continue
        if ".obsidian" in path.parts:
            continue
        path.unlink()

    for path in sorted(root.rglob("*"), reverse=True):
        if path.is_dir() and path != root and not any(path.iterdir()):
            path.rmdir()

    vault.note_count = len(items)
    vault.last_synced_at = utcnow()
    vault.last_error = None
    vault.updated_at = utcnow()
    session.flush()
    return {"note_count": len(items), "path": str(root)}


def sync_auto_vaults(
    session: Session,
    settings: Settings,
    *,
    collection_ids: set[str] | None = None,
) -> list[dict]:
    vaults = list(session.scalars(select(ObsidianVault).where(ObsidianVault.auto_sync.is_(True))).all())
    results: list[dict] = []
    for vault in vaults:
        configured = set(parse_id_list(vault.collection_ids_json))
        if collection_ids is not None and configured and configured.isdisjoint(collection_ids):
            continue
        try:
            result = rebuild_vault(session, vault, settings)
            results.append({"id": vault.id, "slug": vault.slug, **result})
        except Exception as exc:  # noqa: BLE001 — vault sync must never fail ingestion
            logger.exception("Failed to sync Obsidian vault %s", vault.slug)
            vault.last_error = str(exc)
            vault.updated_at = utcnow()
            session.flush()
            results.append({"id": vault.id, "slug": vault.slug, "error": str(exc)})
    return results


def maybe_sync_auto_vaults(
    session: Session,
    settings: Settings,
    *,
    collection_ids: set[str] | None = None,
) -> None:
    try:
        sync_auto_vaults(session, settings, collection_ids=collection_ids)
    except Exception:  # noqa: BLE001
        logger.exception("Obsidian vault auto-sync failed")


def list_vault_notes(vault: ObsidianVault, settings: Settings) -> list[dict]:
    root = vault_root(settings, vault)
    manifest_path = root / _MANIFEST_REL
    if not manifest_path.is_file():
        return []
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    notes = data.get("notes") or []
    extra = [
        {"item_id": None, "path": "Index.md", "title": "Index", "collection": ""},
        {"item_id": None, "path": "README.md", "title": "README", "collection": ""},
    ]
    return extra + notes


def read_vault_note(vault: ObsidianVault, settings: Settings, rel_path: str) -> str:
    root = vault_root(settings, vault)
    cleaned = rel_path.replace("\\", "/").lstrip("/")
    if not cleaned or ".." in Path(cleaned).parts:
        raise VaultError("Invalid note path")
    target = (root / cleaned).resolve()
    if root not in target.parents and target != root:
        raise VaultError("Invalid note path")
    if not target.is_file():
        raise VaultError("Note not found")
    return target.read_text(encoding="utf-8")


def zip_vault_bytes(vault: ObsidianVault, settings: Settings) -> bytes:
    root = vault_root(settings, vault)
    if not root.is_dir():
        raise VaultError("Vault has not been generated yet")
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path in sorted(root.rglob("*")):
            if path.is_file():
                zf.write(path, arcname=f"{vault.slug}/{path.relative_to(root).as_posix()}")
    return buf.getvalue()


def delete_vault_files(vault: ObsidianVault, settings: Settings) -> None:
    root = vault_root(settings, vault)
    if root.is_dir():
        shutil.rmtree(root)
