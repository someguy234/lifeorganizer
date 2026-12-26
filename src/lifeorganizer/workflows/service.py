"""Workflow resolution, YAML export/import, controlled auto-category creation, and collection merge."""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher

import yaml
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from lifeorganizer.db.models import (
    Collection,
    CollectionFolder,
    KnowledgeItem,
    ParsingWorkflow,
    Tag,
)
from lifeorganizer.workflows.schemas import (
    CollectionYamlEntry,
    FolderYamlEntry,
    ParsingWorkflowConfig,
    WorkflowsYamlBundle,
)


def slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", text.lower().strip()).strip("-")
    return cleaned[:75] or "general"


def workflow_model_to_config(wf: ParsingWorkflow) -> ParsingWorkflowConfig:
    return ParsingWorkflowConfig(
        slug=wf.slug,
        name=wf.name,
        description=wf.description,
        is_default=wf.is_default,
        fetch_comments=wf.fetch_comments,
        max_comments=wf.max_comments,
        transcribe_audio=wf.transcribe_audio,  # type: ignore[arg-type]
        extractor_backend=wf.extractor_backend,  # type: ignore[arg-type]
        model_override=wf.model_override,
        max_agent_turns=wf.max_agent_turns,
        max_tool_calls=wf.max_tool_calls,
        allow_multi_item_split=wf.allow_multi_item_split,
        two_pass_extract=wf.two_pass_extract,
        system_prompt_addendum=wf.system_prompt_addendum,
        focus_fields=json.loads(wf.focus_fields_json or "[]"),
        source_resolution_mode=wf.source_resolution_mode,  # type: ignore[arg-type]
        search_providers=json.loads(wf.search_providers_json or '["github","web"]'),
        auto_approve_threshold=wf.auto_approve_threshold,  # type: ignore[arg-type]
        auto_sync_notion=wf.auto_sync_notion,
    )


class WorkflowService:
    def get_default_workflow(self, session: Session) -> ParsingWorkflow:
        wf = session.scalar(
            select(ParsingWorkflow).where(ParsingWorkflow.is_default.is_(True))
        )
        if wf is None:
            wf = session.scalar(select(ParsingWorkflow).limit(1))
        if wf is None:
            wf = ParsingWorkflow(
                slug="default-general",
                name="Default General Workflow",
                is_default=True,
            )
            session.add(wf)
            session.flush()
        return wf

    def get_effective_workflow(
        self, session: Session, collection: Collection | None
    ) -> ParsingWorkflowConfig:
        wf = None
        if collection is not None and collection.workflow_id:
            wf = session.get(ParsingWorkflow, collection.workflow_id)
        if wf is None:
            wf = self.get_default_workflow(session)
        cfg = workflow_model_to_config(wf)
        if collection is not None and collection.source_resolution_mode:
            cfg = cfg.model_copy(
                update={"source_resolution_mode": collection.source_resolution_mode}
            )
        return cfg

    def resolve_or_auto_create_collection(
        self,
        session: Session,
        *,
        requested_slug: str,
        proposed_name: str | None = None,
        proposed_icon: str | None = None,
        proposed_description: str | None = None,
        proposed_instructions: str | None = None,
        policy: str = "enabled",
    ) -> Collection:
        """Resolve an existing collection (with fuzzy anti-fragmentation matching) or auto-create."""
        norm_slug = slugify(requested_slug)
        exact = session.scalar(select(Collection).where(Collection.slug == norm_slug))
        if exact is not None:
            return exact

        existing_all = list(session.scalars(select(Collection)).all())

        # Anti-fragmentation check: match high-similarity slug/name before creating a duplicate
        target_name = (proposed_name or requested_slug).strip().lower()
        for col in existing_all:
            if col.name.strip().lower() == target_name:
                return col
            if SequenceMatcher(None, col.slug, norm_slug).ratio() >= 0.85:
                return col

        if policy == "disabled":
            fallback = session.scalar(
                select(Collection).where(Collection.slug == "conceptual-interesting")
            )
            if fallback is not None:
                return fallback
            if existing_all:
                return existing_all[0]

        default_wf = self.get_default_workflow(session)
        new_col = Collection(
            slug=norm_slug,
            name=(proposed_name or norm_slug.replace("-", " ").title()).strip()[:120],
            icon=proposed_icon or "📁",
            description=proposed_description,
            extraction_instructions=proposed_instructions,
            workflow_id=default_wf.id,
            auto_created=True,
            is_builtin=False,
            default_view="table",
            sort_order=100 + len(existing_all) * 10,
        )
        session.add(new_col)
        session.flush()
        return new_col

    def merge_collections(
        self, session: Session, *, source_id: str, target_id: str
    ) -> tuple[int, Collection]:
        if source_id == target_id:
            raise ValueError("Source and target collections must differ")
        source = session.get(Collection, source_id)
        target = session.get(Collection, target_id)
        if source is None or target is None:
            raise ValueError("Source or target collection not found")

        res = session.execute(
            update(KnowledgeItem)
            .where(KnowledgeItem.collection_id == source.id)
            .values(collection_id=target.id)
        )
        moved_items = res.rowcount or 0

        session.execute(
            update(Tag)
            .where(Tag.collection_id == source.id)
            .values(collection_id=target.id)
        )
        session.delete(source)
        session.flush()
        return moved_items, target

    def export_yaml(self, session: Session) -> str:
        workflows = list(
            session.scalars(select(ParsingWorkflow).order_by(ParsingWorkflow.slug)).all()
        )
        wf_slug_by_id = {w.id: w.slug for w in workflows}
        folders = list(
            session.scalars(
                select(CollectionFolder).order_by(CollectionFolder.sort_order, CollectionFolder.slug)
            ).all()
        )
        folder_slug_by_id = {f.id: f.slug for f in folders}
        collections = list(
            session.scalars(select(Collection).order_by(Collection.sort_order, Collection.slug)).all()
        )
        bundle = WorkflowsYamlBundle(
            version=1,
            workflows=[workflow_model_to_config(w) for w in workflows],
            folders=[
                FolderYamlEntry(
                    slug=f.slug,
                    name=f.name,
                    icon=f.icon,
                    sort_order=f.sort_order,
                )
                for f in folders
            ],
            collections=[
                CollectionYamlEntry(
                    slug=c.slug,
                    name=c.name,
                    icon=c.icon,
                    description=c.description,
                    extraction_instructions=c.extraction_instructions,
                    workflow_slug=wf_slug_by_id.get(c.workflow_id) if c.workflow_id else None,
                    folder_slug=folder_slug_by_id.get(c.folder_id) if c.folder_id else None,
                    source_resolution_mode=c.source_resolution_mode,  # type: ignore[arg-type]
                    default_view=c.default_view,  # type: ignore[arg-type]
                )
                for c in collections
            ],
        )
        return yaml.safe_dump(
            bundle.model_dump(mode="json"),
            sort_keys=False,
            allow_unicode=True,
        )

    def import_yaml(self, session: Session, raw_yaml: str) -> tuple[int, int]:
        try:
            parsed = yaml.safe_load(raw_yaml)
        except yaml.YAMLError as exc:
            raise ValueError(f"Invalid YAML syntax: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ValueError("YAML root must be a mapping")

        bundle = WorkflowsYamlBundle.model_validate(parsed)

        workflows_upserted = 0
        wf_by_slug: dict[str, ParsingWorkflow] = {
            w.slug: w for w in session.scalars(select(ParsingWorkflow)).all()
        }

        # Ensure at most one default workflow if bundle specifies one
        if any(w.is_default for w in bundle.workflows):
            for existing_wf in wf_by_slug.values():
                existing_wf.is_default = False

        for wf_cfg in bundle.workflows:
            existing = wf_by_slug.get(wf_cfg.slug)
            fields = {
                "name": wf_cfg.name,
                "description": wf_cfg.description,
                "is_default": wf_cfg.is_default,
                "fetch_comments": wf_cfg.fetch_comments,
                "max_comments": wf_cfg.max_comments,
                "transcribe_audio": wf_cfg.transcribe_audio,
                "extractor_backend": wf_cfg.extractor_backend,
                "model_override": wf_cfg.model_override,
                "max_agent_turns": wf_cfg.max_agent_turns,
                "max_tool_calls": wf_cfg.max_tool_calls,
                "allow_multi_item_split": wf_cfg.allow_multi_item_split,
                "two_pass_extract": wf_cfg.two_pass_extract,
                "system_prompt_addendum": wf_cfg.system_prompt_addendum,
                "focus_fields_json": json.dumps(wf_cfg.focus_fields),
                "source_resolution_mode": wf_cfg.source_resolution_mode,
                "search_providers_json": json.dumps(wf_cfg.search_providers),
                "auto_approve_threshold": wf_cfg.auto_approve_threshold,
                "auto_sync_notion": wf_cfg.auto_sync_notion,
            }
            if existing is None:
                existing = ParsingWorkflow(slug=wf_cfg.slug, **fields)
                session.add(existing)
                session.flush()
                wf_by_slug[existing.slug] = existing
            else:
                for k, v in fields.items():
                    setattr(existing, k, v)
            workflows_upserted += 1

        folder_by_slug: dict[str, CollectionFolder] = {
            f.slug: f for f in session.scalars(select(CollectionFolder)).all()
        }
        for folder_cfg in bundle.folders:
            existing_folder = folder_by_slug.get(folder_cfg.slug)
            if existing_folder is None:
                existing_folder = CollectionFolder(
                    slug=folder_cfg.slug,
                    name=folder_cfg.name,
                    icon=folder_cfg.icon,
                    sort_order=folder_cfg.sort_order,
                )
                session.add(existing_folder)
                session.flush()
                folder_by_slug[existing_folder.slug] = existing_folder
            else:
                existing_folder.name = folder_cfg.name
                existing_folder.icon = folder_cfg.icon
                existing_folder.sort_order = folder_cfg.sort_order

        collections_updated = 0
        for col_cfg in bundle.collections:
            col = session.scalar(select(Collection).where(Collection.slug == col_cfg.slug))
            wf_id = (
                wf_by_slug[col_cfg.workflow_slug].id
                if col_cfg.workflow_slug and col_cfg.workflow_slug in wf_by_slug
                else None
            )
            folder_id = (
                folder_by_slug[col_cfg.folder_slug].id
                if col_cfg.folder_slug and col_cfg.folder_slug in folder_by_slug
                else None
            )
            if col is None:
                col = Collection(
                    slug=col_cfg.slug,
                    name=col_cfg.name,
                    icon=col_cfg.icon,
                    description=col_cfg.description,
                    extraction_instructions=col_cfg.extraction_instructions,
                    workflow_id=wf_id,
                    folder_id=folder_id,
                    source_resolution_mode=col_cfg.source_resolution_mode,
                    default_view=col_cfg.default_view,
                )
                session.add(col)
            else:
                col.name = col_cfg.name
                col.icon = col_cfg.icon
                col.description = col_cfg.description
                col.extraction_instructions = col_cfg.extraction_instructions
                if wf_id is not None:
                    col.workflow_id = wf_id
                if col_cfg.folder_slug is not None or bundle.folders:
                    col.folder_id = folder_id
                col.source_resolution_mode = col_cfg.source_resolution_mode
                col.default_view = col_cfg.default_view
            collections_updated += 1

        session.flush()
        return workflows_upserted, collections_updated
