"""Google Drive upload helpers for automatic backups.

A browser Google API key cannot write to Drive. Use either:
- an OAuth refresh token for a personal Google account, or
- a service account that can write to a Shared Drive folder.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import httpx

from lifeorganizer.config import Settings

logger = logging.getLogger(__name__)

_DRIVE_SCOPE = "https://www.googleapis.com/auth/drive.file"
_UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
_FILES_URL = "https://www.googleapis.com/drive/v3/files"


class GoogleDriveError(RuntimeError):
    """Raised when Drive credentials or API calls fail."""


def _credentials_from_settings(settings: Settings) -> Any:
    try:
        from google.auth.transport.requests import Request
        from google.oauth2 import service_account
        from google.oauth2.credentials import Credentials
    except ImportError as exc:
        raise GoogleDriveError(
            "Google Drive backup requires the gdrive extra: uv sync --extra gdrive"
        ) from exc

    if settings.gdrive_service_account_file:
        path = Path(settings.gdrive_service_account_file)
        if not path.is_file():
            raise GoogleDriveError(f"Service account file not found: {path}")
        creds = service_account.Credentials.from_service_account_file(
            str(path), scopes=[_DRIVE_SCOPE]
        )
        creds.refresh(Request())
        return creds

    if settings.gdrive_client_id and settings.gdrive_client_secret and settings.gdrive_refresh_token:
        creds = Credentials(
            token=None,
            refresh_token=settings.gdrive_refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=settings.gdrive_client_id,
            client_secret=settings.gdrive_client_secret,
            scopes=[_DRIVE_SCOPE],
        )
        creds.refresh(Request())
        return creds

    raise GoogleDriveError("Google Drive credentials are not configured")


def _auth_headers(settings: Settings) -> dict[str, str]:
    creds = _credentials_from_settings(settings)
    if not creds.token:
        raise GoogleDriveError("Failed to obtain a Google Drive access token")
    return {"Authorization": f"Bearer {creds.token}"}


def upload_backup(settings: Settings, archive_path: Path) -> str:
    """Upload a backup archive into the configured Drive folder. Returns the file id."""
    folder_id = settings.gdrive_folder_id
    if not folder_id:
        raise GoogleDriveError("LIFEORG_GDRIVE_FOLDER_ID is required for Drive upload")

    metadata = {"name": archive_path.name, "parents": [folder_id]}
    headers = _auth_headers(settings)
    files = {
        "metadata": ("metadata", json.dumps(metadata), "application/json; charset=UTF-8"),
        "file": (archive_path.name, archive_path.read_bytes(), "application/gzip"),
    }
    with httpx.Client(timeout=120.0) as client:
        response = client.post(
            _UPLOAD_URL,
            params={"uploadType": "multipart", "supportsAllDrives": "true"},
            headers=headers,
            files=files,
        )
    if response.status_code >= 400:
        raise GoogleDriveError(
            f"Drive upload failed ({response.status_code}): {response.text[:400]}"
        )
    file_id = response.json().get("id")
    if not file_id:
        raise GoogleDriveError("Drive upload succeeded but returned no file id")
    logger.info("Uploaded backup %s to Google Drive as %s", archive_path.name, file_id)
    return str(file_id)


def prune_drive_backups(settings: Settings, *, keep: int) -> int:
    """Delete older LifeOrganizer backup archives in the Drive folder, keeping `keep`."""
    folder_id = settings.gdrive_folder_id
    if not folder_id:
        return 0
    headers = _auth_headers(settings)
    query = (
        f"'{folder_id}' in parents and trashed = false "
        "and name contains 'lifeorganizer-backup-'"
    )
    deleted = 0
    with httpx.Client(timeout=60.0) as client:
        response = client.get(
            _FILES_URL,
            params={
                "q": query,
                "spaces": "drive",
                "fields": "files(id,name,createdTime)",
                "orderBy": "createdTime desc",
                "pageSize": 100,
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            },
            headers=headers,
        )
        if response.status_code >= 400:
            raise GoogleDriveError(
                f"Drive list failed ({response.status_code}): {response.text[:400]}"
            )
        files = response.json().get("files") or []
        for stale in files[keep:]:
            file_id = stale.get("id")
            if not file_id:
                continue
            delete_resp = client.delete(
                f"{_FILES_URL}/{file_id}",
                params={"supportsAllDrives": "true"},
                headers=headers,
            )
            if delete_resp.status_code >= 400:
                raise GoogleDriveError(
                    f"Drive delete failed ({delete_resp.status_code}): {delete_resp.text[:400]}"
                )
            deleted += 1
    return deleted
