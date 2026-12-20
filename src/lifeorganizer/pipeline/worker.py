"""Bounded async background worker loop + optional periodic feed polling."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from datetime import UTC, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from lifeorganizer.adapters.base import FetchError
from lifeorganizer.db.models import FeedSource, IngestionJob, utcnow
from lifeorganizer.extraction.base import AgentBudgetError, ExtractionSchemaError
from lifeorganizer.pipeline.orchestrator import PipelineOrchestrator
from lifeorganizer.pipeline.queue import JobQueue

logger = logging.getLogger(__name__)


class Worker:
    def __init__(
        self,
        *,
        session_factory: sessionmaker[Session],
        queue: JobQueue,
        orchestrator: PipelineOrchestrator,
        feed_poller: Any | None = None,
        concurrency: int = 2,
        poll_interval_sec: float = 1.5,
    ) -> None:
        self.session_factory = session_factory
        self.queue = queue
        self.orchestrator = orchestrator
        self.feed_poller = feed_poller
        self.concurrency = max(1, concurrency)
        self.poll_interval_sec = poll_interval_sec
        self.worker_id = f"worker-{uuid.uuid4().hex[:8]}"
        self._stop_event = asyncio.Event()
        self._tasks: list[asyncio.Task[None]] = []
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    async def start(self) -> None:
        if self._running:
            return
        self._stop_event.clear()
        self._running = True
        with self.session_factory() as session:
            recovered = self.queue.recover_stale_leases(session)
            session.commit()
            if recovered:
                logger.info("Recovered %d stale job leases", recovered)

        for idx in range(self.concurrency):
            self._tasks.append(
                asyncio.create_task(self._worker_loop(f"{self.worker_id}-{idx}"))
            )
        if self.feed_poller is not None:
            self._tasks.append(asyncio.create_task(self._feed_scheduler_loop()))

    async def stop(self) -> None:
        self._stop_event.set()
        self._running = False
        for task in self._tasks:
            task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()

    async def run_once(self) -> int:
        """Drain all currently ready queued jobs sequentially and return count processed."""
        processed = 0
        while True:
            did_work = await self._process_one(self.worker_id)
            if not did_work:
                break
            processed += 1
        return processed

    async def _worker_loop(self, slot_id: str) -> None:
        while not self._stop_event.is_set():
            try:
                did_work = await self._process_one(slot_id)
                if not did_work:
                    await asyncio.sleep(self.poll_interval_sec)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.exception("Unhandled worker loop error: %s", exc)
                await asyncio.sleep(self.poll_interval_sec)

    async def _process_one(self, slot_id: str) -> bool:
        with self.session_factory() as session:
            job = self.queue.claim_next(session, worker_id=slot_id)
            if job is None:
                return False
            job_id = job.id
            session.commit()

        with self.session_factory() as session:
            job = session.get(IngestionJob, job_id)
            if job is None:
                return False
            try:
                await self.orchestrator.process_job(session, job)
                session.commit()
            except FetchError as exc:
                session.rollback()
                job = session.get(IngestionJob, job_id)
                if job is not None:
                    self.queue.mark_failed(
                        session,
                        job,
                        error_code=exc.code,
                        error_message=exc.message,
                        retryable=exc.retryable,
                    )
                    session.commit()
            except AgentBudgetError as exc:
                session.rollback()
                job = session.get(IngestionJob, job_id)
                if job is not None:
                    trace = getattr(exc, "agent_trace", None)
                    if trace:
                        job.agent_trace_json = json.dumps([s.model_dump() for s in trace])
                    self.queue.mark_failed(
                        session,
                        job,
                        error_code="agent_budget_exceeded",
                        error_message=str(exc),
                        retryable=False,
                    )
                    session.commit()
            except ExtractionSchemaError as exc:
                session.rollback()
                job = session.get(IngestionJob, job_id)
                if job is not None:
                    self.queue.mark_failed(
                        session,
                        job,
                        error_code="extraction_schema_error",
                        error_message=str(exc),
                        retryable=True,
                    )
                    session.commit()
            except Exception as exc:
                logger.exception("Job %s failed unexpectedly", job_id)
                session.rollback()
                job = session.get(IngestionJob, job_id)
                if job is not None:
                    self.queue.mark_failed(
                        session,
                        job,
                        error_code="network_error",
                        error_message=f"{type(exc).__name__}: {exc}",
                        retryable=True,
                    )
                    session.commit()
        return True

    async def _feed_scheduler_loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                await asyncio.sleep(60.0)
                if self.feed_poller is None:
                    continue
                now = utcnow()
                with self.session_factory() as session:
                    feeds = list(
                        session.scalars(
                            select(FeedSource).where(FeedSource.enabled.is_(True))
                        ).all()
                    )
                    due_ids = []
                    for f in feeds:
                        if f.last_polled_at is None:
                            due_ids.append(f.id)
                            continue
                        last = (
                            f.last_polled_at.replace(tzinfo=UTC)
                            if f.last_polled_at.tzinfo is None
                            else f.last_polled_at
                        )
                        if (now - last) >= timedelta(minutes=f.poll_interval_minutes):
                            due_ids.append(f.id)
                for feed_id in due_ids:
                    with self.session_factory() as session:
                        feed = session.get(FeedSource, feed_id)
                        if feed is not None:
                            await self.feed_poller.poll_feed(session, feed)
                            session.commit()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.warning("Feed scheduler error: %s", exc)
