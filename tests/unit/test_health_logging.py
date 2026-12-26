from __future__ import annotations

import logging

from fastapi.testclient import TestClient

from lifeorganizer.api.app import create_app
from lifeorganizer.api.routes.health import (
    HealthAccessLogFilter,
    install_health_access_log_filter,
)


def _uvicorn_access_record(
    method: str,
    path: str,
    status_code: int,
    *,
    client_addr: str = "127.0.0.1:54321",
    http_version: str = "1.1",
) -> logging.LogRecord:
    return logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='%s - "%s %s HTTP/%s" %d',
        args=(client_addr, method, path, http_version, status_code),
        exc_info=None,
    )


def test_health_access_log_filter_suppresses_routine_health_200():
    log_filter = HealthAccessLogFilter()

    assert log_filter.filter(_uvicorn_access_record("GET", "/api/v1/health", 200)) is False
    assert log_filter.filter(_uvicorn_access_record("GET", "/api/v1/health?check=1", 200)) is False
    assert log_filter.filter(_uvicorn_access_record("HEAD", "/api/v1/health", 200)) is False

    # Pre-formatted message fallback
    formatted = logging.LogRecord(
        name="uvicorn.access",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg='127.0.0.1:54321 - "GET /api/v1/health HTTP/1.1" 200',
        args=(),
        exc_info=None,
    )
    assert log_filter.filter(formatted) is False


def test_health_access_log_filter_keeps_errors_and_other_routes():
    log_filter = HealthAccessLogFilter()

    assert log_filter.filter(_uvicorn_access_record("GET", "/api/v1/health", 500)) is True
    assert log_filter.filter(_uvicorn_access_record("GET", "/api/v1/health", 503)) is True
    assert log_filter.filter(_uvicorn_access_record("POST", "/api/v1/health", 200)) is True
    assert log_filter.filter(_uvicorn_access_record("GET", "/api/v1/health/extra", 200)) is True
    assert log_filter.filter(_uvicorn_access_record("GET", "/api/v1/items", 200)) is True


def test_install_health_access_log_filter_is_idempotent():
    logger = logging.getLogger("test.uvicorn.access.idempotent")
    logger.filters.clear()

    first = install_health_access_log_filter(logger)
    second = install_health_access_log_filter(logger)

    assert first is second
    assert len([f for f in logger.filters if isinstance(f, HealthAccessLogFilter)]) == 1


def test_app_lifespan_installs_health_access_log_filter(settings):
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.filters = [
        f for f in access_logger.filters if not isinstance(f, HealthAccessLogFilter)
    ]

    app = create_app(settings=settings, start_worker=False)
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200
        assert any(isinstance(f, HealthAccessLogFilter) for f in access_logger.filters)
