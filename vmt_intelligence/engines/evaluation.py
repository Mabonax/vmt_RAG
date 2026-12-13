"""Labelled retrieval metrics and JSONL export for RAGAS/DeepEval workflows."""
from __future__ import annotations
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True)
class RetrievalCase:
    question: str
    relevant_sources: tuple[str, ...]


def load_cases(path: str | Path) -> list[RetrievalCase]:
    cases = []
    for line_no, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            question = str(row["question"]).strip()
            relevant = tuple(dict.fromkeys(str(x) for x in row["relevant_sources"] if str(x)))
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ValueError(f"Invalid evaluation case on line {line_no}.") from exc
        if not question or not relevant:
            raise ValueError(f"Evaluation case on line {line_no} needs a question and relevant_sources.")
        cases.append(RetrievalCase(question, relevant))
    return cases


def evaluate_retrieval(cases: Iterable[RetrievalCase], retrieve, *, top: int = 5) -> dict:
    if top < 1:
        raise ValueError("top must be positive.")
    rows = []
    for case in cases:
        found = retrieve(case.question, top=top)
        names = [item[0].source for item in found]
        relevant = set(case.relevant_sources)
        hits = [index for index, name in enumerate(names, 1) if name in relevant]
        rows.append({
            "question": case.question, "retrieved_sources": names,
            "relevant_sources": sorted(relevant), "hit": bool(hits),
            "reciprocal_rank": 1.0 / hits[0] if hits else 0.0,
            "recall_at_k": len(set(names) & relevant) / len(relevant),
            "precision_at_k": len(set(names) & relevant) / top,
        })
    count = len(rows)
    if not count:
        raise ValueError("At least one evaluation case is required.")
    return {
        "cases": count, "k": top,
        "hit_rate": sum(r["hit"] for r in rows) / count,
        "mrr": sum(r["reciprocal_rank"] for r in rows) / count,
        "mean_recall_at_k": sum(r["recall_at_k"] for r in rows) / count,
        "mean_precision_at_k": sum(r["precision_at_k"] for r in rows) / count,
        "results": rows,
        "note": "Retrieval metrics only; not answer faithfulness or factual correctness.",
    }


def export_ragas_jsonl(path: str | Path, records: Iterable[dict]) -> int:
    count = 0
    with Path(path).open("w", encoding="utf-8") as stream:
        for record in records:
            required = {"question", "contexts", "answer", "ground_truth"}
            if not required.issubset(record):
                raise ValueError(f"RAGAS record missing fields: {sorted(required - set(record))}")
            stream.write(json.dumps({key: record[key] for key in required}, ensure_ascii=False) + "\n")
            count += 1
    return count
