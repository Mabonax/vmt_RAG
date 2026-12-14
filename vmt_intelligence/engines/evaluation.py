"""Labelled retrieval metrics and JSONL export for RAGAS/DeepEval workflows."""
from __future__ import annotations
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Iterable

from vmt_intelligence.engines.evidence import evidence_locator


@dataclass(frozen=True)
class RetrievalCase:
    question: str
    relevant_sources: tuple[str, ...]
    relevant_evidence: tuple[dict, ...] = ()


def load_cases(path: str | Path) -> list[RetrievalCase]:
    cases = []
    for line_no, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
            question = str(row["question"]).strip()
            relevant = tuple(dict.fromkeys(str(x) for x in row["relevant_sources"] if str(x)))
            evidence = tuple(row.get("relevant_evidence", ()))
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ValueError(f"Invalid evaluation case on line {line_no}.") from exc
        if not question or not relevant or not isinstance(evidence, tuple) or any(
            not isinstance(item, dict) or not item.get("source")
            or ("timestamp_start_seconds" in item and not isinstance(item["timestamp_start_seconds"], (int, float)))
            for item in evidence
        ):
            raise ValueError(f"Evaluation case on line {line_no} needs a question, relevant_sources and valid optional relevant_evidence.")
        cases.append(RetrievalCase(question, relevant, evidence))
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
        locator_hit = None
        if case.relevant_evidence:
            locator_hit = any(
                item[0].source == target["source"] and (
                    "timestamp_start_seconds" not in target or (
                        any(
                        abs(locator["start_seconds"] - float(target["timestamp_start_seconds"]))
                        <= float(target.get("tolerance_seconds", 2.0))
                        for locator in evidence_locator(item[0].source, item[0].text).get("timestamp_ranges_seconds", [])
                    )
                    )
                )
                for item in found for target in case.relevant_evidence
            )
        rows.append({
            "question": case.question, "retrieved_sources": names,
            "relevant_sources": sorted(relevant), "hit": bool(hits),
            "reciprocal_rank": 1.0 / hits[0] if hits else 0.0,
            "recall_at_k": len(set(names) & relevant) / len(relevant),
            "precision_at_k": len(set(names) & relevant) / top,
            "evidence_locator_hit": locator_hit,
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
        "evidence_locator_cases": sum(r["evidence_locator_hit"] is not None for r in rows),
        "evidence_locator_hit_rate": (
            sum(bool(r["evidence_locator_hit"]) for r in rows if r["evidence_locator_hit"] is not None)
            / sum(r["evidence_locator_hit"] is not None for r in rows)
            if any(r["evidence_locator_hit"] is not None for r in rows) else None
        ),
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


# Answer-level metrics are kept separate from retrieval metrics.
from vmt_intelligence.engines.answer_evaluation import (  # noqa: E402
    AnswerCase, AnswerClaim, evaluate_answers, extract_citation_ids, load_answer_cases,
)
