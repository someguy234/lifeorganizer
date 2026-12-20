"""TranscriptionBackend protocol and factory."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from pydantic import BaseModel, Field

from lifeorganizer.adapters.base import TranscriptSegment
from lifeorganizer.config import Settings


class TranscriptionError(RuntimeError):
    """Raised when audio transcription fails."""


class TranscriptionResult(BaseModel):
    text: str
    segments: list[TranscriptSegment] = Field(default_factory=list)
    source_method: str


class TranscriptionBackend(Protocol):
    name: str

    async def transcribe(self, audio_path: Path) -> TranscriptionResult: ...


def build_transcription_backend(settings: Settings) -> TranscriptionBackend | None:
    from lifeorganizer.transcription.api_whisper import ApiWhisperBackend
    from lifeorganizer.transcription.local_whisper import (
        LocalWhisperBackend,
        is_faster_whisper_installed,
    )

    mode = settings.transcription_backend
    if mode == "disabled":
        return None
    if mode == "api":
        if settings.groq_api_key:
            return ApiWhisperBackend(api_key=settings.groq_api_key, provider="groq")
        if settings.openai_api_key:
            return ApiWhisperBackend(api_key=settings.openai_api_key, provider="openai")
        return None
    if mode == "local":
        return LocalWhisperBackend() if is_faster_whisper_installed() else None

    # auto: prefer Groq/OpenAI Whisper API if key configured, else local faster-whisper
    if settings.groq_api_key:
        return ApiWhisperBackend(api_key=settings.groq_api_key, provider="groq")
    if settings.openai_api_key:
        return ApiWhisperBackend(api_key=settings.openai_api_key, provider="openai")
    if is_faster_whisper_installed():
        return LocalWhisperBackend()
    return None
