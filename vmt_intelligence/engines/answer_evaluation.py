"""Human-labelled answer quality metrics for grounded RAG responses.

This module deliberately does not claim to infer semantic entailment. Claim support
labels must come from a human reviewer or a separately validated evaluator.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Iterable

_CITATION = re.compile(r"\[([^\[\]]+)\]")
_SOURCE_NUMBER = re.compile(r"\bSource\s+(\d+)\b", re.IGNORECASE)
_SUPPORT = {"supported", "unsupported", "contradicted", "uncertain"}


def extract_citation_ids(answer: str) -> set[int]:
    """Return citation IDs using the same [Source N] convention as the RAG engine."""
    found: set[int] = set()
    for group in _CITATION.findall(answer or ""):
        found.update(int(value) for value in _SOURCE_NUMBER.findall(group))
    return found


@dataclass(frozen=True)
class AnswerClaim:
    text: str
    factual: bool
    citation_ids: tuple[int, ...]
    support: str | None


@dataclass(frozen=True)
class AnswerCase:
    question: str
    answer: str
    sources: tuple[dict, ...]
    claims: tuple[AnswerClaim, ...]
    expected_abstention: bool | None = None
    answer_abstained: bool | None = None


def _parse_case(row: dict, line_no: int) -> AnswerCase:
    try:
        question = str(row["question"]).strip()
        answer = str(row["answer"])
        raw_sources = row["sources"]
        raw_claims = row["claims"]
        if not isinstance(raw_sources, list) or not isinstance(raw_claims, list):
            raise TypeError
        sources = []
        seen_ids = set()
        for source in raw_sources:
            if not isinstance(source, dict):
                raise TypeError
            citation_id = source["citation_id"]
            if isinstance(citation_id, bool) or not isinstance(citation_id, int) or citation_id < 1:
                raise ValueError
            name = str(source["source"]).strip()
            evidence_text = source.get("evidence", "")
            if not name or citation_id in seen_ids or not isinstance(evidence_text, str):
                raise ValueError
            seen_ids.add(citation_id)
            sources.append({
                "citation_id": citation_id,
                "source": name,
                "evidence": evidence_text,
            })
        claims = []
        for claim in raw_claims:
            if not isinstance(claim, dict):
                raise TypeError
            text = str(claim["text"]).strip()
            factual = claim.get("factual", True)
            citation_ids = claim.get("citation_ids", [])
            support = claim.get("support")
            if not text or not isinstance(factual, bool) or not isinstance(citation_ids, list):
                raise ValueError
            if any(isinstance(value, bool) or not isinstance(value, int) or value < 1 for value in citation_ids):
                raise ValueError
            if support is not None and support not in _SUPPORT:
                raise ValueError
            if factual and support is None:
                raise ValueError
            claims.append(AnswerClaim(text, factual, tuple(dict.fromkeys(citation_ids)), support))
        expected = row.get("expected_abstention")
        abstained = row.get("answer_abstained")
        if expected is not None and not isinstance(expected, bool):
            raise ValueError
        if abstained is not None and not isinstance(abstained, bool):
            raise ValueError
        if not question:
            raise ValueError
        return AnswerCase(question, answer, tuple(sources), tuple(claims), expected, abstained)
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"Invalid answer evaluation case on line {line_no}.") from exc


def load_answer_cases(path: str | Path) -> list[AnswerCase]:
    """Load human-labelled answer cases from JSON Lines."""
    cases = []
    for line_no, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid answer evaluation case on line {line_no}.") from exc
            if not isinstance(row, dict):
                raise ValueError(f"Invalid answer evaluation case on line {line_no}.")
            cases.append(_parse_case(row, line_no))
    if not cases:
        raise ValueError("At least one answer evaluation case is required.")
    return cases


def evaluate_answers(cases: Iterable[AnswerCase]) -> dict:
    """Score citation mechanics and human claim annotations; no model calls are made."""
    rows = []
    total_citations = valid_citations = 0
    factual_claims = cited_factual_claims = 0
    labelled_claims = supported_claims = unsupported_claims = 0
    abstention_cases = abstention_correct = 0

    for case in cases:
        allowed = {source["citation_id"] for source in case.sources}
        answer_ids = extract_citation_ids(case.answer)
        invalid_answer_ids = sorted(answer_ids - allowed)
        total_citations += len(answer_ids)
        valid_citations += len(answer_ids & allowed)
        factual = [claim for claim in case.claims if claim.factual]
        factual_claims += len(factual)
        cited_factual_claims += sum(bool(claim.citation_ids) for claim in factual)
        case_labelled = [claim for claim in factual if claim.support is not None]
        labelled_claims += len(case_labelled)
        supported_claims += sum(claim.support == "supported" for claim in case_labelled)
        unsupported_claims += sum(claim.support in {"unsupported", "contradicted"} for claim in case_labelled)
        invalid_claim_ids = sorted({
            citation_id for claim in case.claims for citation_id in claim.citation_ids
            if citation_id not in allowed
        })
        abstention_correct_case = None
        if case.expected_abstention is not None and case.answer_abstained is not None:
            abstention_cases += 1
            abstention_correct_case = case.expected_abstention == case.answer_abstained
            abstention_correct += int(abstention_correct_case)
        rows.append({
            "question": case.question,
            "answer_citation_ids": sorted(answer_ids),
            "invalid_answer_citation_ids": invalid_answer_ids,
            "factual_claims": len(factual),
            "factual_claims_with_citations": sum(bool(claim.citation_ids) for claim in factual),
            "claim_citation_coverage": (
                sum(bool(claim.citation_ids) for claim in factual) / len(factual) if factual else None
            ),
            "invalid_claim_citation_ids": invalid_claim_ids,
            "claim_support": {
                "labelled": len(case_labelled),
                "supported": sum(claim.support == "supported" for claim in case_labelled),
                "unsupported_or_contradicted": sum(claim.support in {"unsupported", "contradicted"} for claim in case_labelled),
            },
            "abstention_correct": abstention_correct_case,
        })

    count = len(rows)
    if not count:
        raise ValueError("At least one answer evaluation case is required.")
    return {
        "cases": count,
        "citation_validity_rate": valid_citations / total_citations if total_citations else None,
        "citation_count": total_citations,
        "invalid_citation_count": total_citations - valid_citations,
        "claim_citation_coverage": cited_factual_claims / factual_claims if factual_claims else None,
        "factual_claims": factual_claims,
        "labelled_claim_support_rate": supported_claims / labelled_claims if labelled_claims else None,
        "unsupported_or_contradicted_claim_rate": unsupported_claims / labelled_claims if labelled_claims else None,
        "labelled_claims": labelled_claims,
        "abstention_accuracy": abstention_correct / abstention_cases if abstention_cases else None,
        "abstention_cases": abstention_cases,
        "results": rows,
        "limitations": (
            "Citation validity checks IDs against the supplied source list; citation coverage checks "
            "whether reviewed factual claims have citations. Support and abstention scores depend on "
            "human labels. These metrics do not prove semantic entailment, completeness or factual truth."
        ),
    }
