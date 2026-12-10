"""OCR interface. A backend is injected so installations choose their OCR engine."""
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class OCRResult:
    text: str
    pages: int | None = None
    backend: str = "custom"


class OCRBackend(Protocol):
    def recognize(self, path: Path) -> OCRResult: ...


class OCREngine:
    def __init__(self, backend: OCRBackend | None = None):
        self.backend = backend

    def extract(self, path: str | Path) -> OCRResult:
        source = Path(path)
        if not source.is_file():
            raise FileNotFoundError(source)
        if self.backend is None:
            raise RuntimeError("No OCR backend configured. Inject an OCRBackend for this deployment.")
        return self.backend.recognize(source)
