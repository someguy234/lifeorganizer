"""FastAPI application factory with embedded background worker and compiled React SPA serving."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import yaml
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.openapi.docs import get_swagger_ui_html
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from lifeorganizer.api.routes import (
    auth,
    feeds,
    health,
    ingest,
    items,
    notion,
    search,
    taxonomy,
    vaults,
    workflows,
)
from lifeorganizer.backup.scheduler import BackupScheduler
from lifeorganizer.config import Settings, get_settings
from lifeorganizer.db.engine import create_db_engine, create_session_factory
from lifeorganizer.db.seed import init_database
from lifeorganizer.pipeline.orchestrator import PipelineOrchestrator
from lifeorganizer.pipeline.queue import JobQueue
from lifeorganizer.pipeline.worker import Worker
from lifeorganizer.sync.feeds import FeedPoller
from lifeorganizer.sync.notion_client import NotionClient
from lifeorganizer.sync.notion_publisher import NotionPublisher

OPENAPI_DESCRIPTION = """
Local-first bookmark & video knowledge extractor API.

### Authentication
- When `LIFEORG_API_TOKEN` is **unset**, all endpoints are open for local use.
- When `LIFEORG_API_TOKEN` is **set**, include `Authorization: Bearer <LIFEORG_API_TOKEN>` on API requests (or log in via `POST /api/v1/auth/login` for browser session cookies). Use the **Authorize** button in Swagger UI to attach your Bearer token for interactive testing.

### Machine-Readable Specifications
Import any of these URLs into Postman, Insomnia, Bruno, OpenAPI Generator, n8n, or other utilities:
- OpenAPI JSON: `/openapi.json` (alias: `/api/v1/openapi.json`)
- OpenAPI YAML: `/openapi.yaml` (alias: `/api/v1/openapi.yaml`)
- Swagger UI: `/swagger` or `/docs` (aliases: `/api/v1/swagger`, `/api/v1/docs`)
- ReDoc: `/redoc`
""".strip()

OPENAPI_TAGS = [
    {
        "name": "health",
        "description": "Service, database, worker, and backup health checks.",
    },
    {
        "name": "auth",
        "description": "Session status, login, and logout for optional single-user authentication.",
    },
    {
        "name": "ingest",
        "description": "Enqueue single or batch URLs, import bookmark files, inspect ingestion jobs, and re-extract sources.",
    },
    {
        "name": "items",
        "description": "Search, filter, inspect, update, delete, and evaluate extracted knowledge items.",
    },
    {
        "name": "taxonomy",
        "description": "Manage top-level collections (categories), merge collections, re-extract collections, and list tags.",
    },
    {
        "name": "workflows",
        "description": "Create, update, delete, export, and import declarative parsing workflows.",
    },
    {
        "name": "search",
        "description": "LLM-assisted natural-language Q&A and retrieval search over knowledge items and vaults.",
    },
    {
        "name": "vaults",
        "description": "Create, configure, rebuild, browse, and download generated Obsidian markdown vaults.",
    },
    {
        "name": "feeds",
        "description": "Manage and manually poll automated feed sources (YouTube playlists, Bluesky, Instagram saved).",
    },
    {
        "name": "notion",
        "description": "Configure optional Local-to-Notion database bindings and trigger idempotent syncs.",
    },
]

SWAGGER_UI_PARAMETERS = {
    "persistAuthorization": True,
    "displayRequestDuration": True,
    "docExpansion": "list",
    "filter": True,
    "defaultModelsExpandDepth": 1,
}


def create_app(
    *,
    settings: Settings | None = None,
    start_worker: bool = True,
    orchestrator: PipelineOrchestrator | None = None,
    notion_publisher: NotionPublisher | None = None,
    frontend_dist_dir: Path | None = None,
) -> FastAPI:
    cfg = settings or get_settings()
    cfg.export_provider_env()
    engine = create_db_engine(cfg.db_path)
    init_database(engine)
    session_factory = create_session_factory(engine)

    queue = JobQueue()
    pub = notion_publisher
    if pub is None and cfg.notion_api_key:
        pub = NotionPublisher(NotionClient(api_key=cfg.notion_api_key))

    orch = orchestrator or PipelineOrchestrator(settings=cfg, notion_publisher=pub)
    feed_poller = FeedPoller(settings=cfg, queue=queue)
    worker = Worker(
        session_factory=session_factory,
        queue=queue,
        orchestrator=orch,
        feed_poller=feed_poller,
        concurrency=cfg.worker_concurrency,
        poll_interval_sec=cfg.worker_poll_interval_sec,
    )
    backup_scheduler = BackupScheduler(cfg) if cfg.backup_enabled else None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        health.install_health_access_log_filter()
        if start_worker:
            await worker.start()
        if start_worker and backup_scheduler is not None:
            await backup_scheduler.start()
        try:
            yield
        finally:
            if backup_scheduler is not None:
                await backup_scheduler.stop()
            if start_worker:
                await worker.stop()
            engine.dispose()

    app = FastAPI(
        title="LifeOrganizer API",
        description=OPENAPI_DESCRIPTION,
        version="1.0.0",
        openapi_tags=OPENAPI_TAGS,
        swagger_ui_parameters=SWAGGER_UI_PARAMETERS,
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.engine = engine
    app.state.session_factory = session_factory
    app.state.queue = queue
    app.state.orchestrator = orch
    app.state.worker = worker
    app.state.feed_poller = feed_poller
    app.state.notion_publisher = pub
    app.state.backup_scheduler = backup_scheduler

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    for router in (
        health.router,
        auth.router,
        ingest.router,
        items.router,
        taxonomy.router,
        workflows.router,
        notion.router,
        feeds.router,
        vaults.router,
        search.router,
    ):
        app.include_router(router)

    # Swagger UI & OpenAPI JSON/YAML endpoints (registered before the SPA catch-all)
    @app.get("/swagger", include_in_schema=False)
    def swagger_ui() -> HTMLResponse:
        return get_swagger_ui_html(
            openapi_url="/openapi.json",
            title=f"{app.title} - Swagger UI",
            swagger_ui_parameters=SWAGGER_UI_PARAMETERS,
        )

    @app.get("/api/v1/swagger", include_in_schema=False)
    @app.get("/api/v1/docs", include_in_schema=False)
    def api_v1_swagger_ui() -> HTMLResponse:
        return get_swagger_ui_html(
            openapi_url="/api/v1/openapi.json",
            title=f"{app.title} - Swagger UI",
            swagger_ui_parameters=SWAGGER_UI_PARAMETERS,
        )

    @app.get("/api/v1/openapi.json", include_in_schema=False)
    def api_v1_openapi_json() -> JSONResponse:
        return JSONResponse(app.openapi())

    @app.get("/openapi.yaml", include_in_schema=False)
    @app.get("/api/v1/openapi.yaml", include_in_schema=False)
    def openapi_yaml() -> Response:
        yaml_text = yaml.safe_dump(app.openapi(), sort_keys=False, allow_unicode=True)
        return Response(content=yaml_text, media_type="application/yaml")

    # Mount compiled Vite SPA bundle when available (T061)
    dist_path = (
        frontend_dist_dir
        or cfg.frontend_dist
        or (Path(__file__).resolve().parents[3] / "frontend" / "dist")
    )
    index_html = dist_path / "index.html"
    if index_html.is_file():
        assets_dir = dist_path / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        spa_media_types = {
            ".webmanifest": "application/manifest+json",
            ".js": "text/javascript",
            ".json": "application/json",
            ".png": "image/png",
            ".svg": "image/svg+xml",
            ".ico": "image/x-icon",
        }

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            candidate = dist_path / full_path
            if full_path and candidate.is_file() and dist_path in candidate.resolve().parents:
                media_type = spa_media_types.get(candidate.suffix.lower())
                if media_type:
                    return FileResponse(candidate, media_type=media_type)
                return FileResponse(candidate)
            return FileResponse(index_html)

    return app
