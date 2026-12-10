"""Small Ollama HTTP client; no SDK dependency and loopback by default."""
from __future__ import annotations

import json
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


class OllamaError(RuntimeError):
    pass


class OllamaClient:
    def __init__(self, base_url: str = "http://127.0.0.1:11434", timeout: float = 600):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        # Local document text must not be sent through a configured HTTP proxy.
        self._opener = build_opener(ProxyHandler({}))

    def request(self, path: str, payload: dict | None = None) -> dict:
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = Request(self.base_url + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with self._opener.open(req, timeout=self.timeout) as response:
                result = json.load(response)
        except HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:1000]
            raise OllamaError(f"Ollama HTTP {exc.code}: {detail}") from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise OllamaError(f"Cannot reach Ollama at {self.base_url}: {exc}") from exc
        if isinstance(result, dict) and result.get("error"):
            raise OllamaError(str(result["error"]))
        return result

    def models(self) -> dict[str, str]:
        return {item["name"]: item.get("digest", "") for item in self.request("/api/tags").get("models", [])}

    def embed(self, model: str, texts: list[str], keep_alive: str = "0"):
        if not texts:
            raise ValueError("At least one embedding input is required.")
        import numpy as np
        result = self.request("/api/embed", {"model": model, "input": texts, "truncate": False, "keep_alive": keep_alive})
        vectors = np.asarray(result["embeddings"], dtype="<f4")
        if vectors.ndim != 2 or len(vectors) != len(texts) or not np.isfinite(vectors).all():
            raise OllamaError("Invalid embedding response.")
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        if np.any(norms <= 1e-12):
            raise OllamaError("Embedding response contains a zero-length vector.")
        return vectors / norms

    def chat(self, model: str, messages: list[dict], *, stream: bool = False, options: dict | None = None, keep_alive: str = "0") -> dict:
        if stream:
            raise NotImplementedError("Streaming is exposed by the legacy RAG engine; use non-stream chat here.")
        return self.request("/api/chat", {"model": model, "messages": messages, "stream": False,
                                           "options": options or {}, "keep_alive": keep_alive})
