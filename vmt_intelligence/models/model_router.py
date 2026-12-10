"""Route capabilities to named local models without assuming one model fits all."""
from dataclasses import dataclass, field


@dataclass
class ModelRouter:
    defaults: dict[str, str] = field(default_factory=lambda: {
        "chat": "granite4.2:8b-q3_K_M", "embedding": "nomic-embed-text:latest",
        "vision": "", "speech_to_text": "", "text_to_speech": "",
    })
    installed: set[str] | None = None

    def resolve(self, capability: str, override: str | None = None) -> str:
        model = (override or self.defaults.get(capability, "")).strip()
        if not model:
            raise LookupError(f"No model configured for capability: {capability}")
        if self.installed is not None and model not in self.installed:
            raise LookupError(f"Model {model!r} is not installed locally.")
        if model.endswith(":cloud"):
            raise ValueError("Cloud model aliases are disabled by this local-first router.")
        return model
