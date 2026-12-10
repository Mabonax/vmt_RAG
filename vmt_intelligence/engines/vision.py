"""Vision capability contract and conservative Ollama image adapter."""
from dataclasses import dataclass
from pathlib import Path
from vmt_intelligence.models.ollama_client import OllamaClient


@dataclass(frozen=True)
class VisionResult:
    text: str
    model: str


class VisionEngine:
    def __init__(self, client: OllamaClient, model: str):
        self.client, self.model = client, model

    def describe(self, image: str | Path, question: str = "Describe the image.") -> VisionResult:
        path = Path(image)
        if not path.is_file():
            raise FileNotFoundError(path)
        import base64
        encoded = base64.b64encode(path.read_bytes()).decode("ascii")
        result = self.client.chat(self.model, [{"role": "user", "content": question, "images": [encoded]}],
                                  options={"temperature": 0.1})
        return VisionResult(result.get("message", {}).get("content", "").strip(), self.model)
