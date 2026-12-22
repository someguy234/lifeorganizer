from __future__ import annotations

import tarfile
from pathlib import Path

from fastapi.testclient import TestClient

from lifeorganizer.api.app import create_app
from lifeorganizer.api.auth import issue_session_token, session_token_valid, tokens_match
from lifeorganizer.backup.service import prune_local_backups, run_backup, snapshot_sqlite
from lifeorganizer.config import Settings
from lifeorganizer.db.engine import create_db_engine
from lifeorganizer.db.seed import init_database


def test_tokens_match_and_session_roundtrip():
    assert tokens_match("secret", "secret")
    assert not tokens_match("secret", "other")
    token = issue_session_token("secret", ttl_seconds=60, now=1_000)
    assert session_token_valid(token, "secret", now=1_010)
    assert not session_token_valid(token, "secret", now=1_061)
    assert not session_token_valid(token, "other", now=1_010)


def test_login_required_when_token_set(tmp_path: Path):
    settings = Settings(
        _env_file=None,
        LIFEORG_DB_PATH=tmp_path / "lifeorganizer.db",
        LIFEORG_CACHE_DIR=tmp_path / "cache",
        LIFEORG_API_TOKEN="correct-horse",
        LIFEORG_BACKUP_ENABLED=False,
    )
    app = create_app(settings=settings, start_worker=False)
    with TestClient(app) as client:
        denied = client.get("/api/v1/collections")
        assert denied.status_code == 401

        session = client.get("/api/v1/auth/session")
        assert session.status_code == 200
        assert session.json() == {"auth_required": True, "authenticated": False}

        bad = client.post("/api/v1/auth/login", json={"password": "wrong"})
        assert bad.status_code == 401

        ok = client.post("/api/v1/auth/login", json={"password": "correct-horse"})
        assert ok.status_code == 200
        assert ok.json()["authenticated"] is True

        allowed = client.get("/api/v1/collections")
        assert allowed.status_code == 200

        bearer = client.get(
            "/api/v1/collections",
            headers={"Authorization": "Bearer correct-horse"},
        )
        assert bearer.status_code == 200

        client.post("/api/v1/auth/logout")
        after = client.get("/api/v1/collections")
        assert after.status_code == 401


def test_sqlite_backup_archive_and_retention(tmp_path: Path):
    db_path = tmp_path / "lifeorganizer.db"
    engine = create_db_engine(db_path)
    init_database(engine)
    engine.dispose()

    snapshot = tmp_path / "snap.db"
    snapshot_sqlite(db_path, snapshot)
    assert snapshot.is_file()
    assert snapshot.stat().st_size > 0

    settings = Settings(
        _env_file=None,
        LIFEORG_DB_PATH=db_path,
        LIFEORG_CACHE_DIR=tmp_path / "cache",
        LIFEORG_BACKUP_DIR=tmp_path / "backups",
        LIFEORG_BACKUP_KEEP=2,
        LIFEORG_BACKUP_ENABLED=True,
    )
    first = run_backup(settings)
    second = run_backup(settings)
    third = run_backup(settings)
    remaining = sorted((tmp_path / "backups").glob("lifeorganizer-backup-*.tar.gz"))
    assert len(remaining) == 2
    assert third.archive_path in remaining
    assert second.archive_path in remaining
    assert first.archive_path not in remaining

    with tarfile.open(third.archive_path, "r:gz") as tar:
        names = tar.getnames()
    assert "lifeorganizer.db" in names

    extra = tmp_path / "backups" / "lifeorganizer-backup-19990101T000000Z.tar.gz"
    extra.write_bytes(b"old")
    pruned = prune_local_backups(tmp_path / "backups", keep=2)
    assert pruned >= 1
