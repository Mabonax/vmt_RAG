import json
import tempfile
import unittest
from pathlib import Path

from vmt_intelligence.engines.answer_evaluation import (
    AnswerCase, AnswerClaim, evaluate_answers, extract_citation_ids, load_answer_cases,
)


class AnswerEvaluationTests(unittest.TestCase):
    def test_extract_citation_ids(self):
        self.assertEqual(extract_citation_ids("Fact [Source 1] and [Source 2]."), {1, 2})

    def test_answer_metrics(self):
        case = AnswerCase(
            question="When is launch?",
            answer="The launch is Monday [Source 1].",
            sources=({"citation_id": 1, "source": "meeting.md"},),
            claims=(
                AnswerClaim("The launch is Monday.", True, (1,), "supported"),
                AnswerClaim("It starts at noon.", True, (), "unsupported"),
            ),
            expected_abstention=False,
            answer_abstained=False,
        )
        result = evaluate_answers([case])
        self.assertEqual(result["citation_validity_rate"], 1.0)
        self.assertEqual(result["claim_citation_coverage"], 0.5)
        self.assertEqual(result["labelled_claim_support_rate"], 0.5)
        self.assertEqual(result["unsupported_or_contradicted_claim_rate"], 0.5)
        self.assertEqual(result["abstention_accuracy"], 1.0)

    def test_invalid_citations_and_expected_abstention(self):
        case = AnswerCase(
            question="Unknown?",
            answer="I cannot determine that [Source 3].",
            sources=({"citation_id": 1, "source": "policy.md"},),
            claims=(),
            expected_abstention=True,
            answer_abstained=True,
        )
        result = evaluate_answers([case])
        self.assertEqual(result["invalid_citation_count"], 1)
        self.assertEqual(result["abstention_accuracy"], 1.0)
        self.assertEqual(result["claim_citation_coverage"], None)

    def test_load_answer_cases(self):
        row = {
            "question": "Q", "answer": "A [Source 1]",
            "sources": [{"citation_id": 1, "source": "a.md"}],
            "claims": [{"text": "A", "factual": True, "citation_ids": [1], "support": "supported"}],
            "expected_abstention": False, "answer_abstained": False,
        }
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "answers.jsonl"
            path.write_text(json.dumps(row) + "\n", encoding="utf-8")
            self.assertEqual(load_answer_cases(path)[0].question, "Q")
            row["claims"][0]["support"] = "maybe"
            path.write_text(json.dumps(row) + "\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_answer_cases(path)

    def test_empty_dataset_rejected(self):
        with self.assertRaises(ValueError):
            evaluate_answers([])


if __name__ == "__main__":
    unittest.main()
