"""Background loop that runs automatic backups on an interval."""

from __future__ import annotations

import asyncio
import logging

from lifeorganizer.backup.service import run_backup
from lifeorganizer.config import Settings

logger = logging.getLogger(__name__)


class BackupScheduler:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self.last_archive: str | None = None
        self.last_error: str | None = None
        self.last_drive_file_id: str | None = None

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    async def start(self) -> None:
        if self.is_running:
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    async def run_once(self) -> None:
        try:
            result = await asyncio.to_thread(run_backup, self.settings)
            self.last_archive = str(result.archive_path)
            self.last_drive_file_id = result.drive_file_id
            self.last_error = "; ".join(result.warnings) if result.warnings else None
        except Exception as exc:
            self.last_error = str(exc)
            logger.exception("Automatic backup failed")

    async def _loop(self) -> None:
        interval = max(60.0, self.settings.backup_interval_hours * 3600.0)
        if self.settings.backup_on_start:
            await self.run_once()
        while not self._stop_event.is_set():
            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=interval)
                break
            except TimeoutError:
                await self.run_once()
