"""Optional cross-encoder reranking; CPU is the safe default for small GPUs."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable, Sequence
from vmt_intelligence.engines.rag import Chunk


@dataclass(frozen=True)
class RankedPassage:
    chunk: Chunk
    score: float


class CrossEncoderReranker:
    def __init__(self, model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
                 *, device: str = "cpu", predictor: Callable | object | None = None):
        self.model_name, self.device, self._predictor = model_name, device, predictor

    def _load(self):
        if self._predictor is None:
            try:
                from sentence_transformers import CrossEncoder
            except ImportError as exc:
                raise RuntimeError("Install requirements-rerank.txt to enable cross-encoder reranking.") from exc
            self._predictor = CrossEncoder(self.model_name, device=self.device)
        return self._predictor

    def rerank(self, query: str, passages: Sequence[tuple[Chunk, float]], *, top: int = 5) -> list[RankedPassage]:
        if not query.strip() or top < 1:
            raise ValueError("A query and positive top value are required.")
        if not passages:
            return []
        predictor = self._load()
        pairs = [[query, chunk.text] for chunk, _ in passages]
        scores = predictor(pairs) if callable(predictor) else predictor.predict(pairs)
        if len(scores) != len(passages):
            raise RuntimeError("Reranker returned a different number of scores than passages.")
        ranked = [RankedPassage(chunk, float(score)) for (chunk, _), score in zip(passages, scores)]
        return sorted(ranked, key=lambda item: item.score, reverse=True)[:top]
