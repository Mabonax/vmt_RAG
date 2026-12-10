"""Vision capability contract and conservative Ollama image adapter."""
from dataclasses import dataclass
from pathlib import Path
from mimetypes import guess_type
from vmt_intelligence.models.ollama_client import OllamaClient


@dataclass(frozen=True)
class VisionResult:
    text: str
    model: str


class VisionEngine:
    SUPPORTED = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}

    def __init__(self, client: OllamaClient, model: str, max_image_bytes: int = 20_000_000):
        if max_image_bytes < 1:
            raise ValueError("max_image_bytes must be positive.")
        self.client, self.model, self.max_image_bytes = client, model, max_image_bytes

    def describe(self, image: str | Path, question: str = "Describe the image.", *,
                 system: str | None = None) -> VisionResult:
        path = Path(image)
        if not path.is_file():
            raise FileNotFoundError(path)
        if path.suffix.lower() not in self.SUPPORTED:
            raise ValueError(f"Unsupported image extension: {path.suffix}")
        if path.stat().st_size > self.max_image_bytes:
            raise ValueError("Image exceeds the configured size limit.")
        mime_type = guess_type(path.name)[0] or "application/octet-stream"
        return self.describe_bytes(path.read_bytes(), question, mime_type=mime_type, system=system)

    def describe_bytes(self, data: bytes, question: str = "Describe the image.", *,
                       mime_type: str = "image/png", system: str | None = None) -> VisionResult:
        if not data or len(data) > self.max_image_bytes:
            raise ValueError("Image is empty or exceeds the configured size limit.")
        if not mime_type.startswith("image/"):
            raise ValueError("mime_type must identify an image.")
        if not question.strip():
            raise ValueError("Question must not be empty.")
        import base64
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": question, "images": [base64.b64encode(data).decode("ascii")]})
        result = self.client.chat(self.model, messages, options={"temperature": 0.1})
        text = result.get("message", {}).get("content", "").strip()
        if not text:
            raise RuntimeError("Vision model returned an empty response.")
        return VisionResult(text, self.model)

    def compare(self, images: list[str | Path], question: str) -> list[VisionResult]:
        if not images:
            raise ValueError("At least one image is required.")
        return [self.describe(image, question) for image in images]
