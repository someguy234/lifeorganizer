"""Tests for bulk re-extract of a collection (POST /api/v1/collections/{id}/re-extract)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from lifeorganizer.api.app import create_app
from lifeorganizer.config import Settings
from lifeorganizer.db.models import Collection, IngestionJob, KnowledgeItem, SourcePost


def _seed(session, *, n_sources: int, items_per_source: int) -> str:
    col = session.query(Collection).filter(Collection.slug == "coding").one()
    for i in range(n_sources):
        sp = SourcePost(
            canonical_url=f"https://www.instagram.com/reel/TEST{i}/",
            submitted_url=f"https://www.instagram.com/reel/TEST{i}/",
            platform="instagram",
            title=f"Post {i}",
        )
        session.add(sp)
        session.flush()
        session.add(
            IngestionJob(source_post_id=sp.id, status="completed", extractor_backend="default")
        )
        for j in range(items_per_source):
            session.add(
                KnowledgeItem(
                    collection_id=col.id,
                    source_post_id=sp.id,
                    title=f"Item {i}-{j}",
                    summary_what="s",
                    summary_good_for="g",
                    item_date=date.today(),
                    review_status="approved",
                )
            )
    session.flush()
    return col.id


def test_collection_re_extract_queues_one_job_per_source_and_skips_active(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, LIFEORG_DB_PATH=tmp_path / "reext.db")
    app = create_app(settings=settings, start_worker=False)
    with app.state.session_factory() as session:
        col_id = _seed(session, n_sources=3, items_per_source=2)
        session.commit()

    client = TestClient(app)

    res = client.post(f"/api/v1/collections/{col_id}/re-extract")
    assert res.status_code == 202, res.text
    body = res.json()
    assert body["source_posts"] == 3  # 6 items but only 3 unique source posts
    assert body["queued"] == 3
    assert body["skipped_already_active"] == 0

    with app.state.session_factory() as session:
        queued = session.query(IngestionJob).filter(IngestionJob.job_type == "re_extract").count()
        assert queued == 3

    # Second call: all three already have queued jobs, so nothing new is queued
    res2 = client.post(f"/api/v1/collections/{col_id}/re-extract")
    assert res2.status_code == 202
    body2 = res2.json()
    assert body2["queued"] == 0
    assert body2["skipped_already_active"] == 3


def test_collection_re_extract_by_slug_and_404(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, LIFEORG_DB_PATH=tmp_path / "reext2.db")
    app = create_app(settings=settings, start_worker=False)
    with app.state.session_factory() as session:
        _seed(session, n_sources=1, items_per_source=1)
        session.commit()

    client = TestClient(app)
    res = client.post("/api/v1/collections/coding/re-extract")
    assert res.status_code == 202
    assert res.json()["queued"] == 1

    missing = client.post("/api/v1/collections/does-not-exist/re-extract")
    assert missing.status_code == 404
