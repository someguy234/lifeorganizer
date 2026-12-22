"""Create consistent SQLite backup archives and prune old copies."""

from __future__ import annotations

import logging
import shutil
import sqlite3
import tarfile
import tempfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from lifeorganizer.backup.gdrive import GoogleDriveError, prune_drive_backups, upload_backup
from lifeorganizer.config import Settings

logger = logging.getLogger(__name__)

_ARCHIVE_PREFIX = "lifeorganizer-backup-"
_ARCHIVE_SUFFIX = ".tar.gz"


@dataclass
class BackupResult:
    archive_path: Path
    mirrored_path: Path | None = None
    drive_file_id: str | None = None
    pruned_local: int = 0
    pruned_drive: int = 0
    warnings: list[str] = field(default_factory=list)


def snapshot_sqlite(db_path: Path, dest_path: Path) -> None:
    """Copy a live SQLite database using the online backup API."""
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    source = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    dest = sqlite3.connect(dest_path)
    try:
        source.backup(dest)
        dest.commit()
    finally:
        dest.close()
        source.close()


def _cookie_files(settings: Settings) -> list[Path]:
    files: list[Path] = []
    for candidate in (settings.instagram_cookies_file, settings.x_cookies_file):
        if candidate and Path(candidate).is_file():
            files.append(Path(candidate))
    return files


def create_backup_archive(settings: Settings, backup_dir: Path) -> Path:
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    archive_path = backup_dir / f"{_ARCHIVE_PREFIX}{stamp}{_ARCHIVE_SUFFIX}"

    with tempfile.TemporaryDirectory(prefix="lifeorg-backup-") as tmp:
        tmp_dir = Path(tmp)
        snapshot = tmp_dir / "lifeorganizer.db"
        if not settings.db_path.is_file():
            raise FileNotFoundError(f"Database not found: {settings.db_path}")
        snapshot_sqlite(settings.db_path, snapshot)

        with tarfile.open(archive_path, "w:gz") as tar:
            tar.add(snapshot, arcname="lifeorganizer.db")
            for cookie_file in _cookie_files(settings):
                tar.add(cookie_file, arcname=f"cookies/{cookie_file.name}")
    return archive_path


def prune_local_backups(backup_dir: Path, *, keep: int) -> int:
    archives = sorted(
        backup_dir.glob(f"{_ARCHIVE_PREFIX}*{_ARCHIVE_SUFFIX}"),
        key=lambda p: p.name,
        reverse=True,
    )
    pruned = 0
    for stale in archives[keep:]:
        stale.unlink(missing_ok=True)
        pruned += 1
    return pruned


def run_backup(settings: Settings) -> BackupResult:
    """Create a local snapshot, optionally mirror it, and upload to Google Drive."""
    archive = create_backup_archive(settings, settings.backup_dir)
    result = BackupResult(archive_path=archive)

    if settings.backup_mirror_dir:
        settings.backup_mirror_dir.mkdir(parents=True, exist_ok=True)
        mirrored = settings.backup_mirror_dir / archive.name
        shutil.copy2(archive, mirrored)
        result.mirrored_path = mirrored
        prune_local_backups(settings.backup_mirror_dir, keep=settings.backup_keep)

    result.pruned_local = prune_local_backups(settings.backup_dir, keep=settings.backup_keep)

    if settings.gdrive_configured:
        try:
            result.drive_file_id = upload_backup(settings, archive)
            result.pruned_drive = prune_drive_backups(settings, keep=settings.backup_keep)
        except GoogleDriveError as exc:
            warning = f"Google Drive upload failed: {exc}"
            logger.warning(warning)
            result.warnings.append(warning)
    elif settings.gdrive_folder_id:
        result.warnings.append(
            "LIFEORG_GDRIVE_FOLDER_ID is set but Drive credentials are incomplete"
        )

    logger.info("Backup written to %s", archive)
    return result
