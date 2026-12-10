"""Text-to-speech interface; audio generation is provided by an injected backend."""
from pathlib import Path
from typing import Protocol
from uuid import uuid4


class VoiceBackend(Protocol):
    def synthesize(self, text: str, output: Path, voice: str | None = None) -> Path: ...


class VoiceEngine:
    def __init__(self, backend: VoiceBackend | None = None, max_chars: int = 20_000):
        if max_chars < 1:
            raise ValueError("max_chars must be positive.")
        self.backend, self.max_chars = backend, max_chars

    def synthesize(self, text: str, output: str | Path, voice: str | None = None,
                   *, overwrite: bool = False) -> Path:
        if not text.strip():
            raise ValueError("Text must not be empty.")
        if len(text) > self.max_chars:
            raise ValueError("Text exceeds the configured synthesis limit.")
        if self.backend is None:
            raise RuntimeError("No text-to-speech backend configured.")
        target = Path(output)
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and not overwrite:
            raise FileExistsError(target)
        temporary = target.with_name(f".{target.stem}.{uuid4().hex}.partial{target.suffix}")
        try:
            produced = Path(self.backend.synthesize(text, temporary, voice))
            if not produced.is_file() or produced.stat().st_size == 0:
                raise RuntimeError("Voice backend did not produce a non-empty audio file.")
            if produced.resolve() != temporary.resolve():
                raise RuntimeError("Voice backend must write to the requested output path.")
            produced.replace(target)
            return target
        finally:
            temporary.unlink(missing_ok=True)
