"""Service health endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from lifeorganizer.adapters.agent_reach import is_agent_reach_available
from lifeorganizer.api.deps import get_app_settings, get_db
from lifeorganizer.api.schemas import HealthResponse
from lifeorganizer.config import Settings
from lifeorganizer.db.models import IngestionJob

router = APIRouter(prefix="/api/v1", tags=["health"])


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
        "agent_reach_available": is_agent_reach_available(),
        "auth_required": settings.auth_required,
        "backup_enabled": settings.backup_enabled,
        "backup_running": bool(backup and backup.is_running),
        "last_backup_archive": getattr(backup, "last_archive", None) if backup else None,
        "last_backup_error": getattr(backup, "last_error", None) if backup else None,
    }
