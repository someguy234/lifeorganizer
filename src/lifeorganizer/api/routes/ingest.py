"""Ingestion, batch import, queue inspection, retry, and re-extraction API routes."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from lifeorganizer.adapters.base import FetchError
from lifeorganizer.api.deps import get_db, require_api_auth
from lifeorganizer.api.schemas import (
    BatchIngestResponse,
    ImportFileResponse,
    IngestionJobDetailResponse,
    IngestionJobResponse,
    IngestResponse,
    JobListResponse,
    SourceListResponse,
)
from lifeorganizer.db.models import Collection, FeedSource, IngestionJob, KnowledgeItem, SourcePost
from lifeorganizer.pipeline.content import ContentSourceType, ContentType
from lifeorganizer.sync.feeds import parse_bookmark_export

router = APIRouter(prefix="/api/v1", tags=["ingest"], dependencies=[Depends(require_api_auth)])


class IngestRequest(BaseModel):
    url: str | None = Field(default=None, min_length=4)
    content: str | None = Field(default=None, min_length=1)
    title: str | None = None
    author: str | None = None
    source_type: ContentSourceType = "text"
    content_type: ContentType = "auto"
    external_id: str | None = None
    published_at: datetime | None = None
    user_hint: str | None = None
    suggested_collection_id: str | None = None
    extractor_backend: Literal["default", "pydantic_ai", "cli_agent"] = "default"
    manual_text: str | None = None
    force_reprocess: bool = False

    @model_validator(mode="after")
    def _require_url_or_content(self) -> IngestRequest:
        has_url = bool(self.url and self.url.strip())
        has_content = bool(self.content and self.content.strip())
        if not has_url and not has_content:
            raise ValueError("Either 'url' or 'content' must be provided")
        return self


class IngestContentRequest(BaseModel):
    content: str = Field(min_length=1)
    title: str | None = None
    author: str | None = None
    source_type: ContentSourceType = "text"
    content_type: ContentType = "auto"
    source_url: str | None = None
    external_id: str | None = None
    published_at: datetime | None = None
    user_hint: str | None = None
    suggested_collection_id: str | None = None
    extractor_backend: Literal["default", "pydantic_ai", "cli_agent"] = "default"
    force_reprocess: bool = False

    @field_validator("content")
    @classmethod
    def _non_blank_content(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("content must not be blank")
        return value


class BatchIngestRequest(BaseModel):
    urls: list[str] = Field(min_length=1, max_length=500)
    suggested_collection_id: str | None = None
    extractor_backend: Literal["default", "pydantic_ai", "cli_agent"] = "default"


class RetryJobRequest(BaseModel):
    force_refetch: bool = False
    manual_text: str | None = None
    extractor_backend: Literal["default", "pydantic_ai", "cli_agent"] | None = None
    model_override: str | None = None


class ReExtractRequest(BaseModel):
    extractor_backend: Literal["default", "pydantic_ai", "cli_agent"] = "default"
    model_override: str | None = None
    user_hint: str | None = None
    replace_approved: bool = False


def _resolve_suggested_collection(db: Session, token: str | None) -> str | None:
    if not token or not token.strip():
        return None
    cleaned = token.strip()
    col = db.scalar(
        select(Collection).where((Collection.id == cleaned) | (Collection.slug == cleaned))
    )
    if col is None:
        raise HTTPException(status_code=400, detail=f"Unknown collection: {cleaned}")
    return col.id


def _serialize_job(
    job: IngestionJob,
    *,
    include_detail: bool = False,
    feed_names: dict[str, str] | None = None,
) -> dict:
    src = job.source_post
    feed_id = src.feed_source_id if src else None
    feed_name = feed_names.get(feed_id) if (feed_id and feed_names) else None
    data = {
        "id": job.id,
        "source_post_id": job.source_post_id,
        "canonical_url": src.canonical_url if src else "",
        "platform": src.platform if src else "web",
        "source_title": src.title if src else None,
        "feed_source_id": feed_id,
        "feed_source_name": feed_name,
        "job_type": job.job_type,
        "status": job.status,
        "extractor_backend": job.extractor_backend,
        "extractor_model": job.extractor_model,
        "model_override": job.model_override,
        "attempts": job.attempts,
        "max_attempts": job.max_attempts,
        "last_stage_completed": job.last_stage_completed,
        "error_code": job.error_code,
        "error_message": job.error_message,
        "items_extracted_count": job.items_extracted_count,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "completed_at": job.completed_at.isoformat() if job.completed_at else None,
    }
    if include_detail:
        data.update(
            {
                "author_handle": src.author_handle if src else None,
                "fetch_warnings": json.loads(src.fetch_warnings_json or "[]") if src else [],
                "artifact_types": [a.artifact_type for a in src.artifacts] if src else [],
                "agent_trace": json.loads(job.agent_trace_json or "[]"),
                "input_tokens": job.input_tokens,
                "output_tokens": job.output_tokens,
                "estimated_cost_usd": job.estimated_cost_usd,
            }
        )
    return data


@router.post(
    "/ingest",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=IngestResponse,
    summary="Ingest a URL or raw content",
)
def ingest_url(
    body: IngestRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Canonicalize, deduplicate, and enqueue a URL or direct content for AI extraction."""
    queue = request.app.state.queue
    col_id = _resolve_suggested_collection(db, body.suggested_collection_id)
    has_url = bool(body.url and body.url.strip())
    has_content = bool(body.content and body.content.strip())
    use_content_flow = has_content and (
        not has_url
        or body.source_type != "text"
        or bool(body.title or body.author or body.external_id)
    )

    try:
        if use_content_flow:
            source, job, is_dup = queue.enqueue_content(
                db,
                content=body.content or "",
                title=body.title,
                author=body.author,
                source_type=body.source_type,
                content_type=body.content_type,
                source_url=body.url,
                external_id=body.external_id,
                published_at=body.published_at,
                user_hint=body.user_hint,
                suggested_collection_id=col_id,
                extractor_backend=body.extractor_backend,
                force_reprocess=body.force_reprocess,
                priority=50,
            )
        else:
            source, job, is_dup = queue.enqueue_url(
                db,
                url=body.url or "",
                user_hint=body.user_hint,
                suggested_collection_id=col_id,
                extractor_backend=body.extractor_backend,
                manual_text=body.manual_text or body.content,
                force_reprocess=body.force_reprocess,
                priority=50,
            )
    except (FetchError, ValueError) as exc:
        detail = exc.message if isinstance(exc, FetchError) else str(exc)
        raise HTTPException(status_code=400, detail=detail) from exc

    return {
        "job_id": job.id if job else None,
        "source_post_id": source.id,
        "canonical_url": source.canonical_url,
        "platform": source.platform,
        "title": source.title,
        "status": job.status if job else "completed",
        "duplicate": is_dup,
    }


@router.post(
    "/ingest/content",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=IngestResponse,
    summary="Ingest raw text or email content",
)
def ingest_content(
    body: IngestContentRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Ingest direct content (email, newsletter, note, or text) without fetching a remote URL."""
    queue = request.app.state.queue
    col_id = _resolve_suggested_collection(db, body.suggested_collection_id)
    try:
        source, job, is_dup = queue.enqueue_content(
            db,
            content=body.content,
            title=body.title,
            author=body.author,
            source_type=body.source_type,
            content_type=body.content_type,
            source_url=body.source_url,
            external_id=body.external_id,
            published_at=body.published_at,
            user_hint=body.user_hint,
            suggested_collection_id=col_id,
            extractor_backend=body.extractor_backend,
            force_reprocess=body.force_reprocess,
            priority=50,
        )
    except (FetchError, ValueError) as exc:
        detail = exc.message if isinstance(exc, FetchError) else str(exc)
        raise HTTPException(status_code=400, detail=detail) from exc

    return {
        "job_id": job.id if job else None,
        "source_post_id": source.id,
        "canonical_url": source.canonical_url,
        "platform": source.platform,
        "title": source.title,
        "status": job.status if job else "completed",
        "duplicate": is_dup,
    }


@router.post(
    "/ingest/batch",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=BatchIngestResponse,
    summary="Ingest multiple URLs",
)
def ingest_batch(
    body: BatchIngestRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    """Enqueue up to 500 URLs in one request, returning counts for enqueued, duplicate, and invalid URLs."""
    queue = request.app.state.queue
    enqueued = 0
    duplicates = 0
    invalid = 0
    jobs: list[dict] = []

    for raw_url in body.urls:
        try:
            source, job, is_dup = queue.enqueue_url(
                db,
                url=raw_url,
                suggested_collection_id=body.suggested_collection_id,
                extractor_backend=body.extractor_backend,
                priority=100,
            )
            if is_dup:
                duplicates += 1
            else:
                enqueued += 1
            jobs.append(
                {
                    "job_id": job.id if job else None,
                    "source_post_id": source.id,
                    "canonical_url": source.canonical_url,
                    "platform": source.platform,
                    "status": job.status if job else "completed",
                    "duplicate": is_dup,
                }
            )
        except FetchError:
            invalid += 1

    return {
        "enqueued_count": enqueued,
        "duplicate_count": duplicates,
        "invalid_count": invalid,
        "jobs": jobs,
    }


@router.post(
    "/ingest/import-file",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ImportFileResponse,
    summary="Import URLs from a bookmark file",
)
async def ingest_import_file(
    request: Request,
    file: UploadFile = File(...),
    suggested_collection_id: str | None = Query(default=None),
    db: Session = Depends(get_db),
) -> dict:
    """Parse an uploaded HTML, JSON, CSV, or plain-text bookmark export and enqueue up to 500 discovered URLs."""
    raw = (await file.read()).decode("utf-8", errors="replace")
    urls = parse_bookmark_export(raw, filename=file.filename or "")
    if not urls:
        raise HTTPException(status_code=400, detail="No valid HTTP(S) URLs found in uploaded file")
    queue = request.app.state.queue
    enqueued = 0
    duplicates = 0
    for u in urls[:500]:
        try:
            _, _, is_dup = queue.enqueue_url(
                db, url=u, suggested_collection_id=suggested_collection_id, priority=100
            )
            if is_dup:
                duplicates += 1
            else:
                enqueued += 1
        except FetchError:
            continue
    return {"discovered": len(urls), "enqueued_count": enqueued, "duplicate_count": duplicates}


@router.get(
    "/jobs",
    response_model=JobListResponse,
    summary="List ingestion jobs",
)
def list_jobs(
    status_filter: str | None = Query(
        default=None,
        alias="status",
        description="Filter jobs by status (e.g. queued, fetching, extracting, completed, failed, needs_review).",
    ),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict:
    """List recent ingestion jobs ordered newest first."""
    stmt = select(IngestionJob)
    count_stmt = select(func.count()).select_from(IngestionJob)
    if status_filter:
        stmt = stmt.where(IngestionJob.status == status_filter)
        count_stmt = count_stmt.where(IngestionJob.status == status_filter)

    total = db.scalar(count_stmt) or 0
    jobs = list(
        db.scalars(
            stmt.order_by(IngestionJob.created_at.desc(), IngestionJob.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    feed_names = {f.id: f.name for f in db.scalars(select(FeedSource)).all()}
    return {"items": [_serialize_job(j, feed_names=feed_names) for j in jobs], "total": total}


@router.get(
    "/jobs/{job_id}",
    response_model=IngestionJobDetailResponse,
    summary="Get ingestion job details",
)
def get_job(job_id: str, db: Session = Depends(get_db)) -> dict:
    """Return full details for an ingestion job including agent trace, warnings, artifacts, and token usage."""
    job = db.get(IngestionJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Ingestion job not found")
    feed_names = {f.id: f.name for f in db.scalars(select(FeedSource)).all()}
    return _serialize_job(job, include_detail=True, feed_names=feed_names)


@router.post(
    "/jobs/{job_id}/retry",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=IngestionJobResponse,
    summary="Retry an ingestion job",
)
def retry_job(
    job_id: str,
    request: Request,
    body: RetryJobRequest | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """Re-queue an existing job, optionally forcing a fresh fetch or providing manual fallback text."""
    queue = request.app.state.queue
    payload = body or RetryJobRequest()
    try:
        job = queue.retry_job(
            db,
            job_id,
            force_refetch=payload.force_refetch,
            manual_text=payload.manual_text,
            extractor_backend=payload.extractor_backend,
            model_override=payload.model_override,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _serialize_job(job)


@router.get(
    "/sources",
    response_model=SourceListResponse,
    summary="List ingested source posts",
)
def list_sources(
    q: str | None = Query(default=None, description="Search canonical URL, title, or author handle."),
    platform: str | None = Query(default=None, description="Filter by source platform (youtube, instagram, bluesky, x, web)."),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> dict:
    """List ingested source posts with their extracted knowledge items and latest job status."""
    stmt = select(SourcePost).options(
        selectinload(SourcePost.items).selectinload(KnowledgeItem.collection),
        selectinload(SourcePost.jobs),
    )
    count_stmt = select(func.count()).select_from(SourcePost)

    if platform:
        stmt = stmt.where(SourcePost.platform == platform)
        count_stmt = count_stmt.where(SourcePost.platform == platform)
    if q and q.strip():
        like = f"%{q.strip()}%"
        cond = or_(
            SourcePost.canonical_url.ilike(like),
            SourcePost.title.ilike(like),
            SourcePost.author_handle.ilike(like),
        )
        stmt = stmt.where(cond)
        count_stmt = count_stmt.where(cond)

    total = db.scalar(count_stmt) or 0
    sources = list(
        db.scalars(
            stmt.order_by(SourcePost.created_at.desc(), SourcePost.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )

    rows = []
    for src in sources:
        sorted_jobs = sorted(
            src.jobs,
            key=lambda j: j.created_at.isoformat() if j.created_at else "",
            reverse=True,
        )
        latest = sorted_jobs[0] if sorted_jobs else None
        sorted_items = sorted(
            src.items,
            key=lambda it: it.created_at.isoformat() if it.created_at else "",
        )
        rows.append(
            {
                "id": src.id,
                "canonical_url": src.canonical_url,
                "platform": src.platform,
                "title": src.title,
                "author_handle": src.author_handle,
                "thumbnail_url": src.thumbnail_url,
                "created_at": src.created_at.isoformat() if src.created_at else None,
                "item_count": len(sorted_items),
                "items": [
                    {
                        "id": it.id,
                        "title": it.title,
                        "collection_slug": it.collection.slug if it.collection else "",
                        "source_url": it.source_url,
                        "source_url_confidence": it.source_url_confidence,
                        "review_status": it.review_status,
                    }
                    for it in sorted_items
                ],
                "latest_job": (
                    {
                        "id": latest.id,
                        "status": latest.status,
                        "extractor_model": latest.extractor_model,
                        "error_code": latest.error_code,
                        "error_message": latest.error_message,
                        "items_extracted_count": latest.items_extracted_count,
                        "attempts": latest.attempts,
                        "created_at": latest.created_at.isoformat() if latest.created_at else None,
                    }
                    if latest
                    else None
                ),
            }
        )

    return {"items": rows, "total": total}


@router.post(
    "/sources/{source_id}/re-extract",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=IngestionJobResponse,
    summary="Re-extract a source post",
)
def re_extract_source(
    source_id: str,
    request: Request,
    body: ReExtractRequest | None = None,
    db: Session = Depends(get_db),
) -> dict:
    """Enqueue a re-extraction job using previously fetched source artifacts."""
    queue = request.app.state.queue
    payload = body or ReExtractRequest()
    source = db.get(SourcePost, source_id)
    if source is None:
        raise HTTPException(status_code=404, detail="Source post not found")
    job = queue.enqueue_re_extract(
        db,
        source_post_id=source.id,
        extractor_backend=payload.extractor_backend,
        model_override=payload.model_override,
        user_hint=payload.user_hint,
    )
    return _serialize_job(job)
