"""SourceAdapter Protocol, normalized payload schemas, and FetchError codes."""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Literal, Protocol

from pydantic import BaseModel, Field, field_validator


class Platform(StrEnum):
    X = "x"
    BLUESKY = "bluesky"
    INSTAGRAM = "instagram"
    YOUTUBE = "youtube"
    WEB = "web"
    EMAIL = "email"
    NEWSLETTER = "newsletter"
    NOTE = "note"
    TEXT = "text"


FetchErrorCode = Literal[
    "auth_required",
    "platform_blocked",
    "not_found",
    "rate_limited",
    "network_error",
]

NON_RETRYABLE_FETCH_ERRORS = frozenset({"auth_required", "platform_blocked", "not_found"})


class FetchError(RuntimeError):
    """Structured platform fetch failure."""

    def __init__(
        self,
        code: FetchErrorCode,
        message: str,
        *,
        retryable: bool | None = None,
    ) -> None:
        super().__init__(message)
        self.code: FetchErrorCode = code
        self.message = message
        self.retryable = (code not in NON_RETRYABLE_FETCH_ERRORS) if retryable is None else retryable


class FetchConfig(BaseModel):
    fetch_comments: bool = True
    max_comments: int = 40
    transcribe_audio: Literal["auto", "always", "never"] = "auto"
    cache_dir: Path = Path("data/cache")
    instagram_cookies_file: Path | None = None
    x_cookies_file: Path | None = None
    github_token: str | None = None
    enable_agent_reach: bool = False


class FetchedComment(BaseModel):
    author: str | None = None
    text: str
    likes: int | None = None
    is_pinned: bool = False
    is_author_reply: bool = False
    position: int | None = None


class TranscriptSegment(BaseModel):
    start_sec: float
    end_sec: float | None = None
    text: str


class FetchedSourcePayload(BaseModel):
    canonical_url: str
    platform: Platform
    external_id: str | None = None
    author_handle: str | None = None
    author_name: str | None = None
    title: str | None = None
    caption_text: str | None = None
    thumbnail_url: str | None = None
    duration_seconds: int | None = None

    @field_validator("duration_seconds", mode="before")
    @classmethod
    def _coerce_duration_seconds(cls, v: object) -> int | None:
        if v is None or v == "":
            return None
        if isinstance(v, (int, float)):
            return int(round(v))
        return int(round(float(str(v))))
    published_at: datetime | None = None
    transcript_text: str | None = None
    transcript_segments: list[TranscriptSegment] = Field(default_factory=list)
    comments: list[FetchedComment] = Field(default_factory=list)
    thread_replies: list[str] = Field(default_factory=list)
    explicit_urls: list[str] = Field(default_factory=list)
    needs_audio_transcription: bool = False
    audio_temp_path: str | None = None
    warnings: list[str] = Field(default_factory=list)
    source_method: str


class SourceAdapter(Protocol):
    platform: Platform

    def can_handle(self, url: str) -> bool: ...

    def canonicalize_url(self, url: str) -> str: ...

    async def fetch(self, canonical_url: str, *, config: FetchConfig) -> FetchedSourcePayload: ...
