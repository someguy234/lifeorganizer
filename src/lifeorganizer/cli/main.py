"""Typer CLI (`lifeorg`) matching specs/001-bookmark-knowledge-extractor/contracts/cli-and-adapters.md."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import typer
import uvicorn
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from lifeorganizer.backup.service import run_backup
from lifeorganizer.config import Settings, get_settings
from lifeorganizer.db.dedupe import dedupe_knowledge_items_by_source_url
from lifeorganizer.db.engine import create_db_engine, create_session_factory
from lifeorganizer.db.fts import search_fts_ids
from lifeorganizer.db.models import (
    Collection,
    FeedSource,
    IngestionJob,
    KnowledgeItem,
    NotionSyncBinding,
    NotionSyncState,
    ObsidianVault,
    Tag,
    knowledge_item_tags,
)
from lifeorganizer.db.seed import init_database
from lifeorganizer.export.markdown import export_knowledge_markdown, write_knowledge_markdown
from lifeorganizer.pipeline.orchestrator import PipelineOrchestrator
from lifeorganizer.pipeline.queue import JobQueue
from lifeorganizer.pipeline.worker import Worker
from lifeorganizer.search.ask import ask_knowledge
from lifeorganizer.sync.feeds import FeedPoller, parse_bookmark_export
from lifeorganizer.sync.notion_client import NotionClient
from lifeorganizer.sync.notion_publisher import NotionPublisher
from lifeorganizer.vaults.service import (
    rebuild_vault,
    serialize_vault,
    unique_vault_slug,
    zip_vault_bytes,
)
from lifeorganizer.workflows.service import WorkflowService, slugify, workflow_model_to_config

app = typer.Typer(help="LifeOrganizer — Local-first bookmark & video knowledge extractor.")
sync_app = typer.Typer(help="Sync local knowledge to external targets.")
feeds_app = typer.Typer(help="Manage automated bookmark/playlist feeds.")
workflows_app = typer.Typer(help="Manage declarative parsing workflows.")
collections_app = typer.Typer(help="Manage top-level collections & extraction instructions.")

vaults_app = typer.Typer(help="Configure, rebuild, and download Obsidian vaults.")

app.add_typer(sync_app, name="sync")
app.add_typer(feeds_app, name="feeds")
app.add_typer(workflows_app, name="workflows")
app.add_typer(collections_app, name="collections")
app.add_typer(vaults_app, name="vaults")


def _emit(payload: object, *, as_json: bool) -> None:
    if as_json:
        typer.echo(json.dumps(payload, indent=2, default=str))
    else:
        if isinstance(payload, str):
            typer.echo(payload)
        else:
            typer.echo(json.dumps(payload, indent=2, default=str))


def _open_db(db_path: Path | None = None) -> tuple[Settings, object, object]:
    settings = get_settings()
    if db_path is not None:
        settings = settings.model_copy(update={"db_path": db_path})
    engine = create_db_engine(settings.db_path)
    init_database(engine)
    return settings, engine, create_session_factory(engine)


@app.command()
def backup(
    json_out: bool = typer.Option(False, "--json", help="Emit JSON output"),
) -> None:
    """Create a consistent SQLite backup archive and upload it when Drive is configured."""
    settings = get_settings()
    result = run_backup(settings)
    payload = {
        "archive_path": str(result.archive_path),
        "mirrored_path": str(result.mirrored_path) if result.mirrored_path else None,
        "drive_file_id": result.drive_file_id,
        "pruned_local": result.pruned_local,
        "pruned_drive": result.pruned_drive,
        "warnings": result.warnings,
    }
    _emit(payload, as_json=json_out)


@app.command("gdrive-auth")
def gdrive_auth(
    client_id: str | None = typer.Option(None, help="OAuth client ID (defaults to LIFEORG_GDRIVE_CLIENT_ID)"),
    client_secret: str | None = typer.Option(
        None, help="OAuth client secret (defaults to LIFEORG_GDRIVE_CLIENT_SECRET)"
    ),
    port: int = typer.Option(8766, help="Local redirect port for the OAuth browser flow"),
) -> None:
    """Open a browser once to authorize Google Drive and print a refresh token."""
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        typer.echo("Install the gdrive extra first: uv sync --extra gdrive", err=True)
        raise typer.Exit(1) from exc

    settings = get_settings()
    cid = client_id or settings.gdrive_client_id
    secret = client_secret or settings.gdrive_client_secret
    if not cid or not secret:
        typer.echo(
            "Set LIFEORG_GDRIVE_CLIENT_ID and LIFEORG_GDRIVE_CLIENT_SECRET, "
            "or pass --client-id and --client-secret.",
            err=True,
        )
        raise typer.Exit(1)

    flow = InstalledAppFlow.from_client_config(
        {
            "installed": {
                "client_id": cid,
                "client_secret": secret,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
                "redirect_uris": [f"http://127.0.0.1:{port}/"],
            }
        },
        scopes=["https://www.googleapis.com/auth/drive.file"],
    )
    creds = flow.run_local_server(port=port, prompt="consent", access_type="offline")
    if not creds.refresh_token:
        typer.echo("Google did not return a refresh token. Re-run and grant consent.", err=True)
        raise typer.Exit(1)
    typer.echo("Add this to .env, then restart the container:")
    typer.echo(f"LIFEORG_GDRIVE_REFRESH_TOKEN={creds.refresh_token}")


@app.command()
def init(
    db_path: Path | None = typer.Option(default=None, help="Path to SQLite database"),
    json_out: bool = typer.Option(False, "--json", help="Emit JSON output"),
) -> None:
    """Initialize SQLite DB, create FTS5 index, and seed default workflows & collections."""
    settings, engine, _ = _open_db(db_path)
    engine.dispose()
    _emit({"status": "initialized", "db_path": str(settings.db_path)}, as_json=json_out)


@app.command()
def serve(
    host: str | None = typer.Option(None, help="Bind host (defaults to LIFEORG_HOST or 127.0.0.1)"),
    port: int | None = typer.Option(None, help="Bind port (defaults to LIFEORG_PORT or 8765)"),
    no_worker: bool = typer.Option(False, "--no-worker", help="Disable embedded background worker"),
) -> None:
    """Start FastAPI server, React web UI, and embedded background queue worker."""
    from lifeorganizer.api.app import create_app

    base = get_settings()
    bind_host = host or base.host
    bind_port = port or base.port
    settings = base.model_copy(update={"host": bind_host, "port": bind_port})
    fastapi_app = create_app(settings=settings, start_worker=not no_worker)
    uvicorn.run(fastapi_app, host=bind_host, port=bind_port)


@app.command()
def worker(
    concurrency: int = typer.Option(2, help="Number of concurrent worker loops"),
    once: bool = typer.Option(False, "--once", help="Drain queued jobs and exit"),
    json_out: bool = typer.Option(False, "--json", help="Emit JSON output"),
) -> None:
    """Run standalone background queue worker."""
    settings, engine, sf = _open_db()
    queue = JobQueue()
    orch = PipelineOrchestrator(settings=settings)
    w = Worker(
        session_factory=sf,
        queue=queue,
        orchestrator=orch,
        feed_poller=FeedPoller(settings=settings, queue=queue),
        concurrency=concurrency,
    )
    if once:
        count = asyncio.run(w.run_once())
        engine.dispose()
        _emit({"processed_jobs": count}, as_json=json_out)
        return

    async def _run_forever() -> None:
        await w.start()
        try:
            while True:
                await asyncio.sleep(1.0)
        except KeyboardInterrupt:
            await w.stop()

    try:
        asyncio.run(_run_forever())
    finally:
        engine.dispose()


@app.command()
def add(
    url: str = typer.Argument(..., help="Post or video URL to capture"),
    collection: str | None = typer.Option(None, "--collection", help="Suggested collection slug"),
    hint: str | None = typer.Option(None, "--hint", help="Optional extraction hint"),
    backend: str = typer.Option("default", "--backend", help="default | pydantic_ai | cli_agent"),
    wait: bool = typer.Option(False, "--wait", help="Process job immediately and print results"),
    json_out: bool = typer.Option(False, "--json", help="Emit JSON output"),
) -> None:
    """Enqueue a URL for ingestion and optional immediate extraction."""
    settings, engine, sf = _open_db()
    queue = JobQueue()
    with sf() as session:
        col_id = None
        if collection:
            col = session.scalar(select(Collection).where(Collection.slug == collection))
            if col is None:
                typer.echo(f"Collection not found: {collection}", err=True)
                raise typer.Exit(1)
            col_id = col.id
        source, job, is_dup = queue.enqueue_url(
            session,
            url=url,
            user_hint=hint,
            suggested_collection_id=col_id,
            extractor_backend=backend,
        )
        session.commit()
        result = {
            "job_id": job.id if job else None,
            "source_post_id": source.id,
            "canonical_url": source.canonical_url,
            "platform": source.platform,
            "status": job.status if job else "completed",
            "duplicate": is_dup,
        }

    if wait and not is_dup:
        orch = PipelineOrchestrator(settings=settings)
        w = Worker(session_factory=sf, queue=queue, orchestrator=orch, concurrency=1)
        asyncio.run(w.run_once())
        with sf() as session:
            refreshed = session.get(IngestionJob, result["job_id"])
            items = list(
                session.scalars(
                    select(KnowledgeItem).where(
                        KnowledgeItem.source_post_id == result["source_post_id"]
                    )
                ).all()
            )
            result["status"] = refreshed.status if refreshed else "unknown"
            result["error_message"] = refreshed.error_message if refreshed else None
            result["items"] = [
                {
                    "id": i.id,
                    "title": i.title,
                    "topic": i.topic,
                    "source_url": i.source_url,
                    "confidence": i.source_url_confidence,
                }
                for i in items
            ]

    engine.dispose()
    _emit(result, as_json=json_out)


@app.command("add-content")
def add_content(
    content: str | None = typer.Argument(
        None, help="Content text (omit to read from --file or stdin)"
    ),
    file: Path | None = typer.Option(
        None, "--file", "-f", exists=True, help="Read content body from a file"
    ),
    title: str | None = typer.Option(None, "--title", "-t", help="Optional title or email subject"),
    author: str | None = typer.Option(None, "--author", help="Optional author or email sender"),
    source_type: str = typer.Option(
        "text", "--source-type", help="email | newsletter | note | text"
    ),
    content_type: str = typer.Option(
        "auto", "--content-type", help="auto | plain | markdown | html"
    ),
    source_url: str | None = typer.Option(None, "--source-url", help="Optional reference URL"),
    external_id: str | None = typer.Option(
        None, "--external-id", help="Optional stable external ID (e.g. email Message-ID)"
    ),
    collection: str | None = typer.Option(None, "--collection", help="Suggested collection slug"),
    hint: str | None = typer.Option(None, "--hint", help="Optional extraction hint"),
    backend: str = typer.Option("default", "--backend", help="default | pydantic_ai | cli_agent"),
    force: bool = typer.Option(False, "--force", help="Force re-extraction if duplicate"),
    wait: bool = typer.Option(False, "--wait", help="Process job immediately and print results"),
    json_out: bool = typer.Option(False, "--json", help="Emit JSON output"),
) -> None:
    """Enqueue raw content (such as an email body, newsletter, or note) for extraction."""
    import sys

    if file is not None:
        raw_content = file.read_text(encoding="utf-8", errors="replace")
    elif content is not None:
        raw_content = content
    elif not sys.stdin.isatty():
        raw_content = sys.stdin.read()
    else:
        typer.echo("Provide CONTENT, --file, or pipe content via stdin.", err=True)
        raise typer.Exit(1)

    if not raw_content.strip():
        typer.echo("Content must not be empty.", err=True)
        raise typer.Exit(1)

    if source_type not in ("email", "newsletter", "note", "text"):
        typer.echo(f"Invalid --source-type: {source_type}", err=True)
        raise typer.Exit(1)
    if content_type not in ("auto", "plain", "markdown", "html"):
        typer.echo(f"Invalid --content-type: {content_type}", err=True)
        raise typer.Exit(1)

    settings, engine, sf = _open_db()
    queue = JobQueue()
    with sf() as session:
        col_id = None
        if collection:
            col = session.scalar(select(Collection).where(Collection.slug == collection))
            if col is None:
                typer.echo(f"Collection not found: {collection}", err=True)
                raise typer.Exit(1)
            col_id = col.id
        source, job, is_dup = queue.enqueue_content(
            session,
            content=raw_content,
            title=title,
            author=author,
            source_type=source_type,  # type: ignore[arg-type]
            content_type=content_type,  # type: ignore[arg-type]
            source_url=source_url,
            external_id=external_id,
            user_hint=hint,
            suggested_collection_id=col_id,
            extractor_backend=backend,
            force_reprocess=force,
        )
        session.commit()
        result = {
            "job_id": job.id if job else None,
            "source_post_id": source.id,
            "canonical_url": source.canonical_url,
            "platform": source.platform,
            "title": source.title,
            "status": job.status if job else "completed",
            "duplicate": is_dup,
        }

    if wait and not is_dup:
        orch = PipelineOrchestrator(settings=settings)
        w = Worker(session_factory=sf, queue=queue, orchestrator=orch, concurrency=1)
        asyncio.run(w.run_once())
        with sf() as session:
            refreshed = session.get(IngestionJob, result["job_id"])
            items = list(
                session.scalars(
                    select(KnowledgeItem).where(
                        KnowledgeItem.source_post_id == result["source_post_id"]
                    )
                ).all()
            )
            result["status"] = refreshed.status if refreshed else "unknown"
            result["error_message"] = refreshed.error_message if refreshed else None
            result["items"] = [
                {
                    "id": i.id,
                    "title": i.title,
                    "topic": i.topic,
                    "source_url": i.source_url,
                    "confidence": i.source_url_confidence,
                }
                for i in items
            ]

    engine.dispose()
    _emit(result, as_json=json_out)


@app.command("import")
def import_file(
    file: Path = typer.Argument(..., exists=True, help="TXT, CSV, or JSON bookmark export"),
    collection: str | None = typer.Option(None, "--collection", help="Suggested collection slug"),
    json_out: bool = typer.Option(False, "--json", help="Emit JSON output"),
) -> None:
    """Bulk-enqueue URLs from a bookmark export file with deduplication."""
    _, engine, sf = _open_db()
    urls = parse_bookmark_export(file.read_text(encoding="utf-8", errors="replace"), filename=file.name)
    queue = JobQueue()
    enqueued = duplicates = 0
    with sf() as session:
        col_id = None
        if collection:
            col = session.scalar(select(Collection).where(Collection.slug == collection))
            col_id = col.id if col else None
        for u in urls:
            try:
                _, _, is_dup = queue.enqueue_url(
                    session, url=u, suggested_collection_id=col_id, priority=100
                )
                if is_dup:
                    duplicates += 1
                else:
                    enqueued += 1
            except Exception:
                continue
        session.commit()
    engine.dispose()
    _emit(
        {"discovered": len(urls), "enqueued": enqueued, "duplicates": duplicates},
        as_json=json_out,
    )


@app.command()
def jobs(
    status_filter: str | None = typer.Option(None, "--status", help="Filter by status"),
    limit: int = typer.Option(20, "--limit"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Inspect ingestion queue state, stages, and errors."""
    _, engine, sf = _open_db()
    with sf() as session:
        stmt = select(IngestionJob).order_by(IngestionJob.created_at.desc()).limit(limit)
        if status_filter:
            stmt = stmt.where(IngestionJob.status == status_filter)
        rows = list(session.scalars(stmt).all())
        out = [
            {
                "id": j.id,
                "status": j.status,
                "model": j.extractor_model,
                "url": j.source_post.canonical_url if j.source_post else "",
                "items": j.items_extracted_count,
                "error_code": j.error_code,
                "error_message": j.error_message,
            }
            for j in rows
        ]
    engine.dispose()
    _emit(out, as_json=json_out)


@app.command()
def retry(
    job_id: str = typer.Argument(..., help="Failed job ID"),
    refetch: bool = typer.Option(False, "--refetch", help="Force re-scraping from platform"),
    backend: str | None = typer.Option(None, "--backend", help="pydantic_ai | cli_agent"),
    model: str | None = typer.Option(
        None, "--model", help="Optional model override (e.g. google:gemini-4-neon)"
    ),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Retry a failed ingestion job."""
    _, engine, sf = _open_db()
    queue = JobQueue()
    with sf() as session:
        job = queue.retry_job(
            session,
            job_id,
            force_refetch=refetch,
            extractor_backend=backend,
            model_override=model,
        )
        session.commit()
        res = {"id": job.id, "status": job.status, "model_override": job.model_override}
    engine.dispose()
    _emit(res, as_json=json_out)


@app.command()
def search(
    query: str = typer.Argument("", help="Full-text search query"),
    collection: str | None = typer.Option(None, "--collection"),
    tag: list[str] = typer.Option([], "--tag"),
    limit: int = typer.Option(25, "--limit"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Search local FTS5 + tag-filtered knowledge database."""
    _, engine, sf = _open_db()
    with sf() as session:
        stmt = select(KnowledgeItem).options(
            selectinload(KnowledgeItem.tags),
            selectinload(KnowledgeItem.source_post),
            selectinload(KnowledgeItem.collection),
        )
        if collection:
            col = session.scalar(select(Collection).where(Collection.slug == collection))
            if col:
                stmt = stmt.where(KnowledgeItem.collection_id == col.id)
        for t in tag:
            subq = (
                select(knowledge_item_tags.c.knowledge_item_id)
                .join(Tag, Tag.id == knowledge_item_tags.c.tag_id)
                .where(Tag.slug == slugify(t))
            )
            stmt = stmt.where(KnowledgeItem.id.in_(subq))
        if query.strip():
            ids = search_fts_ids(session, query)
            stmt = stmt.where(KnowledgeItem.id.in_(ids or ["__none__"]))
        rows = list(session.scalars(stmt.order_by(KnowledgeItem.item_date.desc()).limit(limit)).all())
        out = [
            {
                "id": it.id,
                "collection": it.collection.slug if it.collection else "",
                "title": it.title,
                "topic": it.topic,
                "summary_what": it.summary_what,
                "source_url": it.source_url,
                "original_post_url": it.source_post.canonical_url if it.source_post else "",
                "tags": [tg.name for tg in it.tags],
            }
            for it in rows
        ]
    engine.dispose()
    _emit(out, as_json=json_out)


@app.command("export-markdown")
def export_markdown(
    output: Path = typer.Option(
        Path("data/exports/coding-stack.md"),
        "--output",
        "-o",
        help="Destination Markdown file path",
    ),
    collection: list[str] = typer.Option(
        ["coding", "tech-utilities"],
        "--collection",
        "-c",
        help="Collection slug(s) to include (repeatable). Defaults to coding + tech-utilities.",
    ),
    all_collections: bool = typer.Option(
        False,
        "--all",
        help="Export every collection (ignores --collection)",
    ),
    include_without_source: bool = typer.Option(
        False,
        "--include-without-source",
        help="Include items that have no resolved source_url",
    ),
    include_archived: bool = typer.Option(
        False,
        "--include-archived",
        help="Include archived items",
    ),
    stdout: bool = typer.Option(False, "--stdout", help="Print Markdown to stdout instead of writing a file"),
    json_out: bool = typer.Option(False, "--json", help="Emit {path, item_count} JSON summary"),
) -> None:
    """Export curated knowledge items to a Markdown catalog for offline / skill reference use."""
    _, engine, sf = _open_db()
    with sf() as session:
        try:
            md, item_count = export_knowledge_markdown(
                session,
                collection_slugs=None if all_collections else list(collection),
                require_source_url=not include_without_source,
                include_archived=include_archived,
            )
        except ValueError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(1) from exc

    engine.dispose()

    if stdout:
        typer.echo(md, nl=False)
        return

    written = write_knowledge_markdown(output, md)
    if json_out:
        _emit({"path": str(written), "item_count": item_count}, as_json=True)
    else:
        typer.echo(f"Wrote {item_count} items → {written}")


@app.command("dedupe-items")
def dedupe_items(
    dry_run: bool = typer.Option(False, "--dry-run", help="Report duplicates without deleting"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Merge KnowledgeItems that share the same library/source URL (e.g. the same GitHub repo)."""
    _, engine, sf = _open_db()
    with sf() as session:
        if dry_run:
            from collections import defaultdict

            from lifeorganizer.db.dedupe import library_url_key

            groups: dict[str, list[dict]] = defaultdict(list)
            for it in session.scalars(select(KnowledgeItem)).all():
                key = library_url_key(it.source_url)
                if key:
                    groups[key].append(
                        {
                            "id": it.id,
                            "title": it.title,
                            "source_url": it.source_url,
                            "review_status": it.review_status,
                        }
                    )
            dups = {k: v for k, v in groups.items() if len(v) > 1}
            payload = {
                "dry_run": True,
                "duplicate_groups": len(dups),
                "items_that_would_be_deleted": sum(len(v) - 1 for v in dups.values()),
                "groups": dups,
            }
            _emit(payload, as_json=True)
        else:
            result = dedupe_knowledge_items_by_source_url(session)
            session.commit()
            from lifeorganizer.vaults.service import maybe_sync_auto_vaults

            settings = get_settings()
            maybe_sync_auto_vaults(session, settings)
            session.commit()
            _emit(result, as_json=True)
    engine.dispose()


@sync_app.command("notion")
def sync_notion(
    collection: str | None = typer.Option(None, "--collection"),
    dry_run: bool = typer.Option(False, "--dry-run"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Execute idempotent Local -> Notion sync for configured collection bindings."""
    settings, engine, sf = _open_db()
    if not settings.notion_api_key:
        typer.echo("NOTION_API_KEY is not set.", err=True)
        raise typer.Exit(1)

    publisher = NotionPublisher(NotionClient(api_key=settings.notion_api_key))

    async def _run() -> dict:
        created = updated = skipped = failed = 0
        with sf() as session:
            stmt = select(NotionSyncBinding).where(NotionSyncBinding.enabled.is_(True))
            if collection:
                col = session.scalar(select(Collection).where(Collection.slug == collection))
                if col is None:
                    raise ValueError(f"Collection not found: {collection}")
                stmt = stmt.where(NotionSyncBinding.collection_id == col.id)
            for binding in session.scalars(stmt).all():
                present_props = None
                if not dry_run:
                    _, _, present_props = await publisher.validate_database(
                        binding.notion_database_id, json.loads(binding.property_map_json or "{}")
                    )
                items = list(
                    session.scalars(
                        select(KnowledgeItem)
                        .options(
                            selectinload(KnowledgeItem.tags),
                            selectinload(KnowledgeItem.source_post),
                        )
                        .where(KnowledgeItem.collection_id == binding.collection_id)
                    ).all()
                )
                for item in items:
                    state = session.scalar(
                        select(NotionSyncState).where(
                            NotionSyncState.knowledge_item_id == item.id,
                            NotionSyncState.binding_id == binding.id,
                        )
                    )
                    outcome = await publisher.sync_item(
                        session,
                        item,
                        binding,
                        state,
                        present_props=present_props,
                        dry_run=dry_run,
                    )
                    if outcome.action == "created":
                        created += 1
                    elif outcome.action == "updated":
                        updated += 1
                    elif outcome.action == "skipped":
                        skipped += 1
                    else:
                        failed += 1
            session.commit()
        return {"created": created, "updated": updated, "skipped": skipped, "failed": failed}

    res = asyncio.run(_run())
    engine.dispose()
    _emit(res, as_json=json_out)


@feeds_app.command("poll")
def feeds_poll(
    feed_id: str | None = typer.Option(None, "--feed-id"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Poll enabled automated feed sources and enqueue newly discovered URLs."""
    settings, engine, sf = _open_db()
    poller = FeedPoller(settings=settings, queue=JobQueue())

    async def _run() -> list[dict]:
        results: list[dict] = []
        with sf() as session:
            stmt = select(FeedSource).where(FeedSource.enabled.is_(True))
            if feed_id:
                stmt = select(FeedSource).where(FeedSource.id == feed_id)
            for feed in session.scalars(stmt).all():
                summary = await poller.poll_feed(session, feed)
                results.append({"feed_id": feed.id, "name": feed.name, **summary})
            session.commit()
        return results

    res = asyncio.run(_run())
    engine.dispose()
    _emit(res, as_json=json_out)


@workflows_app.command("list")
def workflows_list(json_out: bool = typer.Option(False, "--json")) -> None:
    """List configured parsing workflows."""
    from lifeorganizer.db.models import ParsingWorkflow

    _, engine, sf = _open_db()
    with sf() as session:
        wfs = list(session.scalars(select(ParsingWorkflow).order_by(ParsingWorkflow.slug)).all())
        out = [workflow_model_to_config(w).model_dump(mode="json") for w in wfs]
    engine.dispose()
    _emit(out, as_json=json_out)


@workflows_app.command("export")
def workflows_export(
    output: Path = typer.Option(Path("config/workflows.yaml"), "--output", "-o"),
) -> None:
    """Export workflows and per-category instructions to declarative YAML."""
    _, engine, sf = _open_db()
    svc = WorkflowService()
    with sf() as session:
        yaml_text = svc.export_yaml(session)
    engine.dispose()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(yaml_text, encoding="utf-8")
    typer.echo(f"Exported workflows to {output}")


@workflows_app.command("import")
def workflows_import(
    file: Path = typer.Argument(..., exists=True),
    validate_only: bool = typer.Option(False, "--validate-only"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Validate and apply workflows & per-category instructions from YAML."""
    _, engine, sf = _open_db()
    svc = WorkflowService()
    raw = file.read_text(encoding="utf-8")
    with sf() as session:
        wf_count, col_count = svc.import_yaml(session, raw)
        if validate_only:
            session.rollback()
        else:
            session.commit()
    engine.dispose()
    _emit(
        {
            "validated": True,
            "applied": not validate_only,
            "workflows_upserted": wf_count,
            "collections_updated": col_count,
        },
        as_json=json_out,
    )


@collections_app.command("instruct")
def collections_instruct(
    slug: str = typer.Argument(..., help="Collection slug"),
    text_value: str | None = typer.Option(None, "--text", help="Custom extraction instructions"),
    file: Path | None = typer.Option(None, "--file", exists=True),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Set or view per-category extraction instructions."""
    _, engine, sf = _open_db()
    with sf() as session:
        col = session.scalar(select(Collection).where(Collection.slug == slug))
        if col is None:
            typer.echo(f"Collection not found: {slug}", err=True)
            raise typer.Exit(1)
        new_text = file.read_text(encoding="utf-8").strip() if file else text_value
        if new_text is not None:
            col.extraction_instructions = new_text
            session.commit()
        res = {"slug": col.slug, "extraction_instructions": col.extraction_instructions}
    engine.dispose()
    _emit(res, as_json=json_out)


@collections_app.command("merge")
def collections_merge(
    source_slug: str = typer.Argument(..., help="Source collection slug to fold and delete"),
    target_slug: str = typer.Argument(..., help="Destination collection slug"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Merge an auto-created or duplicate collection into a target collection."""
    _, engine, sf = _open_db()
    svc = WorkflowService()
    with sf() as session:
        src = session.scalar(select(Collection).where(Collection.slug == source_slug))
        dst = session.scalar(select(Collection).where(Collection.slug == target_slug))
        if src is None or dst is None:
            typer.echo("Source or target collection not found", err=True)
            raise typer.Exit(1)
        moved, target = svc.merge_collections(session, source_id=src.id, target_id=dst.id)
        session.commit()
        from lifeorganizer.vaults.service import maybe_sync_auto_vaults

        maybe_sync_auto_vaults(session, get_settings())
        session.commit()
        res = {"moved_items": moved, "merged_into": target.slug}
    engine.dispose()
    _emit(res, as_json=json_out)


def _resolve_collection_ids(session, tokens: list[str]) -> list[str]:
    ids: list[str] = []
    for token in tokens:
        col = session.scalar(
            select(Collection).where((Collection.slug == token) | (Collection.id == token))
        )
        if col is None:
            typer.echo(f"Unknown collection: {token}", err=True)
            raise typer.Exit(1)
        ids.append(col.id)
    return ids


@vaults_app.command("list")
def vaults_list(json_out: bool = typer.Option(False, "--json")) -> None:
    """List configured Obsidian vaults."""
    settings, engine, sf = _open_db()
    with sf() as session:
        rows = list(session.scalars(select(ObsidianVault).order_by(ObsidianVault.name)).all())
        payload = [serialize_vault(v, settings) for v in rows]
    engine.dispose()
    _emit(payload, as_json=json_out or True)


@vaults_app.command("create")
def vaults_create(
    name: str = typer.Argument(..., help="Vault display name"),
    collection: list[str] = typer.Option([], "--collection", "-c", help="Collection slug or id (repeatable)"),
    tag: list[str] = typer.Option([], "--tag", help="Optional tag slug filter (repeatable)"),
    include_archived: bool = typer.Option(False, "--include-archived"),
    no_auto_sync: bool = typer.Option(False, "--no-auto-sync"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Create a vault from selected collections/tags and generate its notes."""
    settings, engine, sf = _open_db()
    with sf() as session:
        vault = ObsidianVault(
            slug=unique_vault_slug(session, name),
            name=name.strip(),
            collection_ids_json=json.dumps(_resolve_collection_ids(session, collection)),
            tag_slugs_json=json.dumps([slugify(t) for t in tag if slugify(t)]),
            include_archived=include_archived,
            auto_sync=not no_auto_sync,
        )
        session.add(vault)
        session.flush()
        rebuild_vault(session, vault, settings)
        session.commit()
        payload = serialize_vault(vault, settings)
    engine.dispose()
    _emit(payload, as_json=json_out or True)


@vaults_app.command("rebuild")
def vaults_rebuild(
    vault_id: str = typer.Argument(..., help="Vault id or slug"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Regenerate vault notes from the current knowledge library."""
    settings, engine, sf = _open_db()
    with sf() as session:
        vault = session.scalar(
            select(ObsidianVault).where(
                (ObsidianVault.id == vault_id) | (ObsidianVault.slug == vault_id)
            )
        )
        if vault is None:
            typer.echo("Vault not found", err=True)
            raise typer.Exit(1)
        result = rebuild_vault(session, vault, settings)
        session.commit()
        payload = serialize_vault(vault, settings)
        payload.update(result)
    engine.dispose()
    _emit(payload, as_json=json_out or True)


@vaults_app.command("download")
def vaults_download(
    vault_id: str = typer.Argument(..., help="Vault id or slug"),
    output: Path = typer.Option(Path("."), "--output", "-o", help="Directory or .zip path"),
) -> None:
    """Write a zip archive of the vault that can be opened in Obsidian."""
    settings, engine, sf = _open_db()
    with sf() as session:
        vault = session.scalar(
            select(ObsidianVault).where(
                (ObsidianVault.id == vault_id) | (ObsidianVault.slug == vault_id)
            )
        )
        if vault is None:
            typer.echo("Vault not found", err=True)
            raise typer.Exit(1)
        if vault.last_synced_at is None:
            rebuild_vault(session, vault, settings)
            session.commit()
        payload = zip_vault_bytes(vault, settings)
        slug = vault.slug
    engine.dispose()
    dest = output.expanduser()
    if dest.suffix.lower() != ".zip":
        dest.mkdir(parents=True, exist_ok=True)
        dest = dest / f"{slug}.zip"
    dest.write_bytes(payload)
    typer.echo(f"Wrote {dest}")


@app.command()
def ask(
    query: str = typer.Argument(..., help="Natural-language question"),
    vault: str | None = typer.Option(None, "--vault", help="Vault id or slug to search"),
    collection: str | None = typer.Option(None, "--collection"),
    limit: int = typer.Option(10, "--limit"),
    json_out: bool = typer.Option(False, "--json"),
) -> None:
    """Ask a comprehensive question over the knowledge library or a vault."""
    settings, engine, sf = _open_db()
    with sf() as session:
        vault_obj = None
        if vault:
            vault_obj = session.scalar(
                select(ObsidianVault).where((ObsidianVault.id == vault) | (ObsidianVault.slug == vault))
            )
            if vault_obj is None:
                typer.echo("Vault not found", err=True)
                raise typer.Exit(1)
        payload = ask_knowledge(
            session,
            settings,
            query,
            vault=vault_obj,
            collection=collection,
            limit=limit,
        )
    engine.dispose()
    if json_out:
        _emit(payload, as_json=True)
    else:
        typer.echo(payload["answer"])
        if payload["hits"]:
            typer.echo("")
            typer.echo("Sources:")
            for hit in payload["hits"]:
                typer.echo(f"- {hit['title']}")
