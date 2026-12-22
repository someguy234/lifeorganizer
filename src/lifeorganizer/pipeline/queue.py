"""Durable SQLite-backed job queue with deduplication, exponential backoff, and stale lease recovery."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from lifeorganizer.adapters.base import NON_RETRYABLE_FETCH_ERRORS
from lifeorganizer.adapters.registry import AdapterRegistry
from lifeorganizer.db.models import IngestionJob, SourceArtifact, SourcePost, utcnow

STALE_LEASE_MINUTES = 10
NON_RETRYABLE_ERROR_CODES = frozenset(NON_RETRYABLE_FETCH_ERRORS)


class JobQueue:
    def __init__(self, registry: AdapterRegistry | None = None) -> None:
        self.registry = registry or AdapterRegistry()

    def enqueue_url(
        self,
        session: Session,
        *,
        url: str,
        user_hint: str | None = None,
        suggested_collection_id: str | None = None,
        extractor_backend: str = "default",
        manual_text: str | None = None,
        force_reprocess: bool = False,
        priority: int = 50,
        feed_source_id: str | None = None,
    ) -> tuple[SourcePost, IngestionJob | None, bool]:
        """Canonicalize and enqueue a URL. Returns (source_post, job_or_existing, is_duplicate)."""
        canonical_url, platform = self.registry.canonicalize(url)
        existing = session.scalar(
            select(SourcePost).where(SourcePost.canonical_url == canonical_url)
        )

        if existing is not None:
            if manual_text:
                session.add(
                    SourceArtifact(
                        source_post_id=existing.id,
                        artifact_type="user_pasted_text",
                        content_text=manual_text,
                        source_method="manual",
                    )
                )
            if not force_reprocess:
                latest_job = session.scalar(
                    select(IngestionJob)
                    .where(IngestionJob.source_post_id == existing.id)
                    .order_by(IngestionJob.created_at.desc())
                    .limit(1)
                )
                return existing, latest_job, True

            job = IngestionJob(
                source_post_id=existing.id,
                job_type="re_extract" if not manual_text else "full_ingest",
                status="queued",
                priority=priority,
                extractor_backend=extractor_backend,
                user_hint=user_hint,
                suggested_collection_id=suggested_collection_id,
                run_after=utcnow(),
            )
            session.add(job)
            session.flush()
            return existing, job, False

        source_post = SourcePost(
            canonical_url=canonical_url,
            submitted_url=url.strip(),
            platform=platform.value,
            feed_source_id=feed_source_id,
        )
        session.add(source_post)
        session.flush()

        if manual_text:
            session.add(
                SourceArtifact(
                    source_post_id=source_post.id,
                    artifact_type="user_pasted_text",
                    content_text=manual_text,
                    source_method="manual",
                )
            )

        job = IngestionJob(
            source_post_id=source_post.id,
            job_type="full_ingest",
            status="queued",
            priority=priority,
            extractor_backend=extractor_backend,
            user_hint=user_hint,
            suggested_collection_id=suggested_collection_id,
            run_after=utcnow(),
        )
        session.add(job)
        session.flush()
        return source_post, job, False

    def enqueue_re_extract(
        self,
        session: Session,
        *,
        source_post_id: str,
        extractor_backend: str = "default",
        user_hint: str | None = None,
        suggested_collection_id: str | None = None,
        priority: int = 40,
    ) -> IngestionJob:
        source = session.get(SourcePost, source_post_id)
        if source is None:
            raise ValueError(f"SourcePost {source_post_id} not found")
        job = IngestionJob(
            source_post_id=source.id,
            job_type="re_extract",
            status="queued",
            priority=priority,
            extractor_backend=extractor_backend,
            user_hint=user_hint,
            suggested_collection_id=suggested_collection_id,
            last_stage_completed="fetched",
            run_after=utcnow(),
        )
        session.add(job)
        session.flush()
        return job

    def recover_stale_leases(self, session: Session) -> int:
        cutoff = utcnow() - timedelta(minutes=STALE_LEASE_MINUTES)
        res = session.execute(
            update(IngestionJob)
            .where(
                IngestionJob.status.in_(("fetching", "transcribing", "extracting", "resolving")),
                IngestionJob.locked_at.is_not(None),
                IngestionJob.locked_at < cutoff,
            )
            .values(
                status="queued",
                locked_by=None,
                locked_at=None,
                updated_at=utcnow(),
            )
        )
        return res.rowcount or 0

    def claim_next(self, session: Session, *, worker_id: str) -> IngestionJob | None:
        now = utcnow()
        candidate_id = session.scalar(
            select(IngestionJob.id)
            .where(
                IngestionJob.status == "queued",
                IngestionJob.run_after <= now,
            )
            .order_by(IngestionJob.priority.asc(), IngestionJob.created_at.asc())
            .limit(1)
        )
        if candidate_id is None:
            return None

        claimed_id = session.scalar(
            update(IngestionJob)
            .where(IngestionJob.id == candidate_id, IngestionJob.status == "queued")
            .values(
                status="fetching",
                locked_by=worker_id,
                locked_at=now,
                attempts=IngestionJob.attempts + 1,
                started_at=now,
                error_code=None,
                error_message=None,
                updated_at=now,
            )
            .returning(IngestionJob.id)
        )
        if claimed_id is None:
            return None
        session.flush()
        return session.get(IngestionJob, claimed_id)

    def mark_failed(
        self,
        session: Session,
        job: IngestionJob,
        *,
        error_code: str,
        error_message: str,
        retryable: bool = True,
    ) -> None:
        now = utcnow()
        can_retry = (
            retryable
            and error_code not in NON_RETRYABLE_ERROR_CODES
            and job.attempts < job.max_attempts
        )
        job.error_code = error_code
        job.error_message = error_message[:2000]
        job.locked_by = None
        job.locked_at = None
        job.updated_at = now
        if can_retry:
            backoff_sec = min(300, 15 * (2 ** max(0, job.attempts - 1)))
            job.status = "queued"
            job.run_after = now + timedelta(seconds=backoff_sec)
        else:
            job.status = "failed"
            job.completed_at = now
        session.flush()

    def retry_job(
        self,
        session: Session,
        job_id: str,
        *,
        force_refetch: bool = False,
        manual_text: str | None = None,
        extractor_backend: str | None = None,
    ) -> IngestionJob:
        job = session.get(IngestionJob, job_id)
        if job is None:
            raise ValueError(f"IngestionJob {job_id} not found")
        if manual_text:
            session.add(
                SourceArtifact(
                    source_post_id=job.source_post_id,
                    artifact_type="user_pasted_text",
                    content_text=manual_text,
                    source_method="manual",
                )
            )
        if force_refetch:
            job.last_stage_completed = None
            job.job_type = "full_ingest"
        if extractor_backend:
            job.extractor_backend = extractor_backend
        job.status = "queued"
        job.attempts = 0
        job.error_code = None
        job.error_message = None
        job.locked_by = None
        job.locked_at = None
        job.run_after = datetime.now(UTC)
        job.completed_at = None
        job.updated_at = utcnow()
        session.flush()
        return job
