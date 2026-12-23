"""FastAPI application factory with embedded background worker and compiled React SPA serving."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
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
        title="LifeOrganizer Bookmark Knowledge Extractor API",
        version="1.0.0",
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
