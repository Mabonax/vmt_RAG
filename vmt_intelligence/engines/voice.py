"""Text-to-speech interface; audio generation is provided by an injected backend."""
from pathlib import Path
from typing import Protocol


class VoiceBackend(Protocol):
    def synthesize(self, text: str, output: Path, voice: str | None = None) -> Path: ...


class VoiceEngine:
    def __init__(self, backend: VoiceBackend | None = None):
        self.backend = backend

    def synthesize(self, text: str, output: str | Path, voice: str | None = None) -> Path:
        if not text.strip():
            raise ValueError("Text must not be empty.")
        if self.backend is None:
            raise RuntimeError("No text-to-speech backend configured.")
        target = Path(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        return self.backend.synthesize(text, target, voice)
