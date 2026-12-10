"""Page-aware OCR with native-text preference and an optional image renderer."""
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol


@dataclass(frozen=True)
class OCRPage:
    page: int
    text: str
    source: str


@dataclass(frozen=True)
class OCRResult:
    text: str
    pages: int | None = None
    backend: str = "custom"
    page_results: tuple[OCRPage, ...] = ()


class OCRBackend(Protocol):
    def recognize(self, path: Path) -> OCRResult: ...


class VisionOCRBackend:
    """Use a configured local vision model as an OCR backend for image files."""
    name = "ollama_vision"

    def __init__(self, vision_engine, prompt: str = "Transcribe all visible text exactly. Preserve line breaks and do not summarize."):
        self.vision_engine, self.prompt = vision_engine, prompt

    def recognize(self, path: Path) -> OCRResult:
        result = self.vision_engine.describe(path, self.prompt)
        return OCRResult(result.text, 1, self.name)


class OCREngine:
    """Extract image text or fill blank PDF pages using injected OCR/raster adapters.

    `render_pdf_page` receives a pypdf page and one-based page number and must
    return a temporary image path. The engine never installs or launches an
    OCR binary by itself.
    """
    def __init__(self, backend: OCRBackend | None = None,
                 render_pdf_page: Callable[[object, int], str | Path] | None = None,
                 min_native_chars: int = 3):
        if min_native_chars < 1:
            raise ValueError("min_native_chars must be positive.")
        self.backend, self.render_pdf_page = backend, render_pdf_page
        self.min_native_chars = min_native_chars

    def extract(self, path: str | Path) -> OCRResult:
        source = Path(path)
        if not source.is_file():
            raise FileNotFoundError(source)
        if source.suffix.lower() != ".pdf":
            if self.backend is None:
                raise RuntimeError("No OCR backend configured. Inject an OCRBackend.")
            result = self.backend.recognize(source)
            page = OCRPage(1, result.text.strip(), "ocr")
            return OCRResult(page.text, 1, result.backend, (page,))

        from pypdf import PdfReader
        results: list[OCRPage] = []
        reader = PdfReader(source)
        for number, pdf_page in enumerate(reader.pages, 1):
            native = (pdf_page.extract_text() or "").strip()
            if len(native) >= self.min_native_chars:
                results.append(OCRPage(number, native, "pdf_text"))
                continue
            if self.render_pdf_page is None:
                results.append(OCRPage(number, "", "unavailable"))
                continue
            if self.backend is None:
                raise RuntimeError("A blank PDF page needs both an OCR backend and page renderer.")
            image_path = Path(self.render_pdf_page(pdf_page, number))
            if not image_path.is_file():
                raise FileNotFoundError(f"PDF renderer did not produce page {number}: {image_path}")
            try:
                recognized = self.backend.recognize(image_path)
            finally:
                image_path.unlink(missing_ok=True)
            results.append(OCRPage(number, recognized.text.strip(), "ocr"))
        text = "\n\n".join(f"[Page {r.page}]\n{r.text}" for r in results if r.text)
        backend_name = getattr(self.backend, "name", type(self.backend).__name__)
        return OCRResult(text, len(reader.pages), backend_name, tuple(results))
