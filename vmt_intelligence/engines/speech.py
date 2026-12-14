"""Validated speech-to-text orchestration over an optional local backend."""
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class SpeechSegment:
    start: float
    end: float
    text: str
    speaker: str | None = None
    confidence: float | None = None


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str | None = None
    segments: tuple[dict, ...] = ()
    source: str | None = None


class SpeechBackend(Protocol):
    def transcribe(self, audio: Path, language: str | None = None) -> Transcript: ...


class SpeechEngine:
    def __init__(self, backend: SpeechBackend | None = None, max_audio_bytes: int = 500_000_000):
        if max_audio_bytes < 1:
            raise ValueError("max_audio_bytes must be positive.")
        self.backend, self.max_audio_bytes = backend, max_audio_bytes

    def transcribe(self, audio: str | Path, language: str | None = None) -> Transcript:
        path = Path(audio)
        if not path.is_file():
            raise FileNotFoundError(path)
        if path.stat().st_size > self.max_audio_bytes:
            raise ValueError("Audio exceeds the configured size limit.")
        if self.backend is None:
            raise RuntimeError("No speech-to-text backend configured.")
        raw = self.backend.transcribe(path, language)
        if not isinstance(raw, Transcript):
            raise TypeError("Speech backend must return Transcript.")
        clean = []
        for segment in raw.segments:
            start, end, text = float(segment["start"]), float(segment["end"]), str(segment["text"]).strip()
            confidence = segment.get("confidence")
            if start < 0 or end < start:
                raise ValueError("Speech backend returned invalid segment timing.")
            if confidence is not None and not 0 <= float(confidence) <= 1:
                raise ValueError("Segment confidence must be between 0 and 1.")
            clean.append({"start": start, "end": end, "text": text,
                          "speaker": segment.get("speaker"),
                          "confidence": None if confidence is None else float(confidence)})
        clean.sort(key=lambda item: (item["start"], item["end"]))
        return Transcript(raw.text.strip(), raw.language or language, tuple(clean), path.name)

    def transcribe_many(self, audio_files: list[str | Path], language: str | None = None) -> list[Transcript]:
        """Process a list in order; avoids concurrent loading of large local models."""
        return [self.transcribe(path, language) for path in audio_files]
