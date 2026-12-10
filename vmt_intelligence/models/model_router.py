"""Resolve local models by capability and reject cloud aliases."""
from dataclasses import dataclass, field


@dataclass
class ModelRouter:
    defaults: dict[str, str] = field(default_factory=lambda: {
        "chat": "gemma4:12b",
        "embedding": "nomic-embed-text:latest",
        "query_rewrite": "qwen3.5:4b",
        "reasoning": "deepseek-r1-local:7b",
        "vision": "",
        "speech_to_text": "",
        "text_to_speech": "",
    })
    installed: set[str] | None = None

    def resolve(self, capability: str, override: str | None = None) -> str:
        model = (override if override is not None else self.defaults.get(capability, "")).strip()
        if not model:
            raise LookupError(f"No model configured for capability: {capability}")
        if model.endswith(":cloud") or ":cloud-" in model:
            raise ValueError("Cloud model aliases are disabled by this local-first router.")
        if self.installed is not None and model not in self.installed:
            raise LookupError(f"Model {model!r} is not installed locally.")
        return model
