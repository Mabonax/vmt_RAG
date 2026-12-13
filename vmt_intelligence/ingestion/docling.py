"""Optional Docling adapter for richer PDF and Office document extraction."""
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ParsedDocument:
    source: str
    markdown: str
    parser: str = "docling"


class DoclingParser:
    def parse(self, path: str | Path) -> ParsedDocument:
        source = Path(path)
        if not source.is_file():
            raise FileNotFoundError(source)
        try:
            from docling.document_converter import DocumentConverter
        except ImportError as exc:
            raise RuntimeError("Install requirements-docling.txt to enable Docling.") from exc
        converted = DocumentConverter().convert(str(source))
        markdown = converted.document.export_to_markdown()
        if not markdown.strip():
            raise ValueError(f"Docling extracted no content from {source.name}.")
        return ParsedDocument(source.name, markdown)
