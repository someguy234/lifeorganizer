"""Configurable ParsingWorkflow CRUD + declarative YAML export/import routes."""

from __future__ import annotations

import json

from fastapi import APIRouter, Body, Depends, HTTPException, Response, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from lifeorganizer.api.deps import get_db, require_api_auth
from lifeorganizer.api.schemas import WorkflowImportResponse, WorkflowResponse
from lifeorganizer.db.models import Collection, ParsingWorkflow
from lifeorganizer.workflows.schemas import ParsingWorkflowConfig
from lifeorganizer.workflows.service import WorkflowService, slugify, workflow_model_to_config

router = APIRouter(prefix="/api/v1", tags=["workflows"], dependencies=[Depends(require_api_auth)])
_service = WorkflowService()


def _serialize_workflow(wf: ParsingWorkflow) -> dict:
    cfg = workflow_model_to_config(wf)
    return {
        "id": wf.id,
        **cfg.model_dump(mode="json"),
        "created_at": wf.created_at.isoformat() if wf.created_at else None,
        "updated_at": wf.updated_at.isoformat() if wf.updated_at else None,
    }


@router.get(
    "/workflows",
    response_model=list[WorkflowResponse],
    summary="List parsing workflows",
)
def list_workflows(db: Session = Depends(get_db)) -> list[dict]:
    """List all configured extraction/parsing workflows ordered by slug."""
    wfs = list(db.scalars(select(ParsingWorkflow).order_by(ParsingWorkflow.slug)).all())
    return [_serialize_workflow(w) for w in wfs]


@router.post(
    "/workflows",
    status_code=status.HTTP_201_CREATED,
    response_model=WorkflowResponse,
    summary="Create a parsing workflow",
)
def create_workflow(body: ParsingWorkflowConfig, db: Session = Depends(get_db)) -> dict:
    """Create a new parsing workflow configuration."""
    slug = slugify(body.slug or body.name)
    if db.scalar(select(ParsingWorkflow).where(ParsingWorkflow.slug == slug)) is not None:
        raise HTTPException(status_code=400, detail=f"Workflow slug {slug!r} already exists")
    if body.is_default:
        db.execute(update(ParsingWorkflow).values(is_default=False))

    wf = ParsingWorkflow(
        slug=slug,
        name=body.name.strip(),
        description=body.description,
        is_default=body.is_default,
        fetch_comments=body.fetch_comments,
        max_comments=body.max_comments,
        transcribe_audio=body.transcribe_audio,
        extractor_backend=body.extractor_backend,
        model_override=body.model_override,
        max_agent_turns=body.max_agent_turns,
        max_tool_calls=body.max_tool_calls,
        allow_multi_item_split=body.allow_multi_item_split,
        two_pass_extract=body.two_pass_extract,
        system_prompt_addendum=body.system_prompt_addendum,
        focus_fields_json=json.dumps(body.focus_fields),
        source_resolution_mode=body.source_resolution_mode,
        search_providers_json=json.dumps(body.search_providers),
        auto_approve_threshold=body.auto_approve_threshold,
        auto_sync_notion=body.auto_sync_notion,
    )
    db.add(wf)
    db.flush()
    return _serialize_workflow(wf)


@router.get(
    "/workflows/export",
    summary="Export workflows as YAML",
    responses={
        200: {
            "description": "Declarative YAML bundle of all workflows and collections.",
            "content": {"application/yaml": {"schema": {"type": "string"}}},
        }
    },
)
def export_workflows_yaml(db: Session = Depends(get_db)) -> Response:
    """Export all workflows and collection bindings as a declarative YAML document."""
    yaml_text = _service.export_yaml(db)
    return Response(content=yaml_text, media_type="application/yaml")


@router.post(
    "/workflows/import",
    response_model=WorkflowImportResponse,
    summary="Import workflows from YAML",
)
def import_workflows_yaml(
    raw_yaml: str = Body(..., media_type="application/yaml"),
    db: Session = Depends(get_db),
) -> dict:
    """Upsert workflows and collection links from a declarative YAML bundle."""
    try:
        wf_count, col_count = _service.import_yaml(db, raw_yaml)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"workflows_upserted": wf_count, "collections_updated": col_count}


@router.patch(
    "/workflows/{workflow_id}",
    response_model=WorkflowResponse,
    summary="Update a parsing workflow",
)
def update_workflow(
    workflow_id: str, body: dict, db: Session = Depends(get_db)
) -> dict:
    """Partially update an existing workflow by ID or slug."""
    wf = db.scalar(
        select(ParsingWorkflow).where(
            (ParsingWorkflow.id == workflow_id) | (ParsingWorkflow.slug == workflow_id)
        )
    )
    if wf is None:
        raise HTTPException(status_code=404, detail="Workflow not found")

    merged = {**workflow_model_to_config(wf).model_dump(), **body}
    try:
        validated = ParsingWorkflowConfig.model_validate(merged)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if validated.is_default:
        db.execute(
            update(ParsingWorkflow)
            .where(ParsingWorkflow.id != wf.id)
            .values(is_default=False)
        )

    wf.name = validated.name
    wf.description = validated.description
    wf.is_default = validated.is_default
    wf.fetch_comments = validated.fetch_comments
    wf.max_comments = validated.max_comments
    wf.transcribe_audio = validated.transcribe_audio
    wf.extractor_backend = validated.extractor_backend
    wf.model_override = validated.model_override
    wf.max_agent_turns = validated.max_agent_turns
    wf.max_tool_calls = validated.max_tool_calls
    wf.allow_multi_item_split = validated.allow_multi_item_split
    wf.two_pass_extract = validated.two_pass_extract
    wf.system_prompt_addendum = validated.system_prompt_addendum
    wf.focus_fields_json = json.dumps(validated.focus_fields)
    wf.source_resolution_mode = validated.source_resolution_mode
    wf.search_providers_json = json.dumps(validated.search_providers)
    wf.auto_approve_threshold = validated.auto_approve_threshold
    wf.auto_sync_notion = validated.auto_sync_notion
    db.flush()
    return _serialize_workflow(wf)


@router.delete(
    "/workflows/{workflow_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a parsing workflow",
)
def delete_workflow(workflow_id: str, db: Session = Depends(get_db)) -> Response:
    """Delete a non-default parsing workflow and clear references from collections."""
    wf = db.scalar(
        select(ParsingWorkflow).where(
            (ParsingWorkflow.id == workflow_id) | (ParsingWorkflow.slug == workflow_id)
        )
    )
    if wf is None:
        raise HTTPException(status_code=404, detail="Workflow not found")
    if wf.is_default:
        raise HTTPException(status_code=400, detail="Cannot delete the default workflow")
    db.execute(
        update(Collection).where(Collection.workflow_id == wf.id).values(workflow_id=None)
    )
    db.delete(wf)
    db.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
