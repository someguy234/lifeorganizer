"""OpenAI / Groq Whisper API transcription backend."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

import httpx

from lifeorganizer.adapters.base import TranscriptSegment
from lifeorganizer.transcription.base import TranscriptionError, TranscriptionResult


class ApiWhisperBackend:
    name = "whisper_api"

    def __init__(
        self,
        *,
        api_key: str,
        provider: Literal["openai", "groq"] = "openai",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.api_key = api_key
        self.provider = provider
        self._transport = transport

    async def transcribe(self, audio_path: Path) -> TranscriptionResult:
        if not audio_path.is_file():
            raise TranscriptionError(f"Audio file not found: {audio_path}")

        if self.provider == "groq":
            endpoint = "https://api.groq.com/openai/v1/audio/transcriptions"
            model = "whisper-large-v3-turbo"
        else:
            endpoint = "https://api.openai.com/v1/audio/transcriptions"
            model = "whisper-1"

        audio_bytes = audio_path.read_bytes()
        async with httpx.AsyncClient(timeout=180.0, transport=self._transport) as client:
            resp = await client.post(
                endpoint,
                headers={"Authorization": f"Bearer {self.api_key}"},
                files={"file": (audio_path.name, audio_bytes, "application/octet-stream")},
                data={"model": model, "response_format": "verbose_json"},
            )
        if resp.status_code >= 400:
            raise TranscriptionError(f"Whisper API error {resp.status_code}: {resp.text[:300]}")

        data = resp.json()
        segments = [
            TranscriptSegment(
                start_sec=float(seg.get("start", 0.0)),
                end_sec=float(seg.get("end", 0.0)) if seg.get("end") is not None else None,
                text=(seg.get("text") or "").strip(),
            )
            for seg in (data.get("segments") or [])
            if (seg.get("text") or "").strip()
        ]
        text = (data.get("text") or "").strip()
        return TranscriptionResult(
            text=text,
            segments=segments,
            source_method=f"{self.provider}_whisper_api",
        )
