"""Automatic SQLite snapshots and optional offsite upload."""

from lifeorganizer.backup.service import BackupResult, run_backup

__all__ = ["BackupResult", "run_backup"]
