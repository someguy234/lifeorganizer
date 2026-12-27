"""Service health endpoint."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from lifeorganizer.adapters.agent_reach import is_agent_reach_available
from lifeorganizer.api.deps import get_app_settings, get_db
from lifeorganizer.api.schemas import HealthResponse
from lifeorganizer.config import Settings
from lifeorganizer.db.models import IngestionJob

HEALTH_ENDPOINT_PATH = "/api/v1/health"

router = APIRouter(prefix="/api/v1", tags=["health"])


class HealthAccessLogFilter(logging.Filter):
    """Suppress routine 200 GET/HEAD /api/v1/health entries from uvicorn.access."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 5:
            method, path, status_code = args[1], args[2], args[4]
            if (
                method in ("GET", "HEAD")
                and isinstance(path, str)
                and path.split("?", 1)[0] == HEALTH_ENDPOINT_PATH
                and status_code == 200
            ):
                return False
            return True

        msg = record.getMessage()
        is_health_request = any(
            marker in msg
            for marker in (
                f'"GET {HEALTH_ENDPOINT_PATH} ',
                f'"GET {HEALTH_ENDPOINT_PATH}?',
                f'"HEAD {HEALTH_ENDPOINT_PATH} ',
                f'"HEAD {HEALTH_ENDPOINT_PATH}?',
            )
        )
        if is_health_request and msg.rstrip().endswith(" 200"):
            return False
        return True


def install_health_access_log_filter(
    logger: logging.Logger | None = None,
) -> HealthAccessLogFilter:
    """Attach HealthAccessLogFilter once to uvicorn.access (or a custom logger)."""
    target = logger or logging.getLogger("uvicorn.access")
    for existing in target.filters:
        if isinstance(existing, HealthAccessLogFilter):
            return existing
    log_filter = HealthAccessLogFilter()
    target.addFilter(log_filter)
    return log_filter


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check service health",
)
def get_health(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_app_settings),
) -> dict:
    """Return database connectivity, background worker status, queue depth, and backup state."""
    db_ok = True
    queued_jobs = 0
    try:
        db.execute(text("SELECT 1"))
        queued_jobs = (
            db.scalar(
                select(func.count())
                .select_from(IngestionJob)
                .where(IngestionJob.status == "queued")
            )
            or 0
        )
    except Exception:
        db_ok = False

    worker = getattr(request.app.state, "worker", None)
    worker_running = bool(worker and worker.is_running)
    backup = getattr(request.app.state, "backup_scheduler", None)
    return {
        "status": "ok" if db_ok else "degraded",
        "db_ok": db_ok,
        "worker_running": worker_running,
        "queued_jobs": queued_jobs,
        "active_extractor": settings.extractor_backend,
        "ask_model": settings.effective_ask_model,
        "agent_reach_available": is_agent_reach_available(),
        "auth_required": settings.auth_required,
        "backup_enabled": settings.backup_enabled,
        "backup_running": bool(backup and backup.is_running),
        "last_backup_archive": getattr(backup, "last_archive", None) if backup else None,
        "last_backup_error": getattr(backup, "last_error", None) if backup else None,
    }
