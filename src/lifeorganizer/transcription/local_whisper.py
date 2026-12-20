"""Optional local faster-whisper transcription backend."""

from __future__ import annotations

import asyncio
import importlib.util
from pathlib import Path

from lifeorganizer.adapters.base import TranscriptSegment
from lifeorganizer.transcription.base import TranscriptionError, TranscriptionResult


def is_faster_whisper_installed() -> bool:
    return importlib.util.find_spec("faster_whisper") is not None


class LocalWhisperBackend:
    name = "faster_whisper"

    def __init__(self, model_size: str = "base") -> None:
        self.model_size = model_size
        self._model = None

    def _transcribe_sync(self, audio_path: Path) -> TranscriptionResult:
        try:
            from faster_whisper import WhisperModel
        except ImportError as exc:
            raise TranscriptionError(
                "faster-whisper is not installed; run `uv sync --extra local-whisper`"
            ) from exc

        if self._model is None:
            self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")

        segs_iter, _info = self._model.transcribe(str(audio_path))
        segments: list[TranscriptSegment] = []
        lines: list[str] = []
        for s in segs_iter:
            txt = s.text.strip()
            if txt:
                segments.append(TranscriptSegment(start_sec=s.start, end_sec=s.end, text=txt))
                lines.append(txt)
        return TranscriptionResult(
            text="\n".join(lines),
            segments=segments,
            source_method="faster_whisper",
        )

    async def transcribe(self, audio_path: Path) -> TranscriptionResult:
        if not audio_path.is_file():
            raise TranscriptionError(f"Audio file not found: {audio_path}")
        return await asyncio.to_thread(self._transcribe_sync, audio_path)
