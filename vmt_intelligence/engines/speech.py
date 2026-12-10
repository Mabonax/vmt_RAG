"""Speech-to-text interface with an injected backend and typed result."""
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class Transcript:
    text: str
    language: str | None = None
    segments: tuple[dict, ...] = ()


class SpeechBackend(Protocol):
    def transcribe(self, audio: Path, language: str | None = None) -> Transcript: ...


class SpeechEngine:
    def __init__(self, backend: SpeechBackend | None = None):
        self.backend = backend

    def transcribe(self, audio: str | Path, language: str | None = None) -> Transcript:
        path = Path(audio)
        if not path.is_file():
            raise FileNotFoundError(path)
        if self.backend is None:
            raise RuntimeError("No speech-to-text backend configured.")
        return self.backend.transcribe(path, language)
