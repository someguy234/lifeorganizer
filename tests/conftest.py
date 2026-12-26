from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lifeorganizer.api.app import create_app
from lifeorganizer.config import Settings
from lifeorganizer.db.engine import create_db_engine, create_session_factory
from lifeorganizer.db.seed import init_database


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        LIFEORG_DB_PATH=tmp_path / "lifeorganizer.db",
        LIFEORG_CACHE_DIR=tmp_path / "cache",
        LIFEORG_VAULTS_DIR=tmp_path / "vaults",
        LIFEORG_API_TOKEN=None,
        LIFEORG_BACKUP_ENABLED=False,
        LIFEORG_AUTO_CREATE_CATEGORIES="enabled",
        NOTION_API_KEY="secret_test_token",
    )


@pytest.fixture()
def db_session_factory(settings: Settings):
    engine = create_db_engine(settings.db_path)
    init_database(engine)
    factory = create_session_factory(engine)
    yield factory
    engine.dispose()


@pytest.fixture()
def client(settings: Settings):
    app = create_app(settings=settings, start_worker=False)
    with TestClient(app) as tc:
        yield tc
