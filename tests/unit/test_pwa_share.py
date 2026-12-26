from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from lifeorganizer.api.app import create_app
from lifeorganizer.config import Settings


def test_spa_serves_webmanifest_with_manifest_mime(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    icons = dist / "icons"
    icons.mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>app</body></html>", encoding="utf-8")
    (dist / "manifest.webmanifest").write_text(
        '{"name":"LifeOrganizer","share_target":{"action":"/share","method":"GET"}}',
        encoding="utf-8",
    )
    (dist / "sw.js").write_text("self.addEventListener('fetch', () => {});", encoding="utf-8")
    (icons / "icon-192.png").write_bytes(b"\x89PNG\r\n\x1a\n")

    settings = Settings(
        _env_file=None,
        LIFEORG_DB_PATH=tmp_path / "lifeorganizer.db",
        LIFEORG_CACHE_DIR=tmp_path / "cache",
        LIFEORG_VAULTS_DIR=tmp_path / "vaults",
        LIFEORG_API_TOKEN=None,
        LIFEORG_BACKUP_ENABLED=False,
    )
    app = create_app(settings=settings, start_worker=False, frontend_dist_dir=dist)
    with TestClient(app) as client:
        manifest = client.get("/manifest.webmanifest")
        assert manifest.status_code == 200
        assert manifest.headers["content-type"].startswith("application/manifest+json")
        assert "share_target" in manifest.text

        worker = client.get("/sw.js")
        assert worker.status_code == 200
        assert "javascript" in worker.headers["content-type"]

        icon = client.get("/icons/icon-192.png")
        assert icon.status_code == 200
        assert icon.headers["content-type"].startswith("image/png")

        share = client.get("/share?url=https://example.com/shared")
        assert share.status_code == 200
        assert "app" in share.text
