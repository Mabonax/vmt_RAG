import json
import tempfile
import unittest
from pathlib import Path

from vmt_intelligence.engines.answer_evaluation import load_answer_cases

from vmt_intelligence.engines.answer_evaluation import AnswerCase, AnswerClaim
from vmt_intelligence.engines.semantic_evaluation import (
    OllamaSemanticJudge, evaluate_semantic_support,
)


class FakeJudge:
    def __init__(self, label):
        self.label = label

    def judge(self, claim, evidence):
        return {
            "label": self.label,
            "rationale": "Test evaluator result.",
            "supporting_citations": [item["citation_id"] for item in evidence],
        }


class FakeOllama:
    def __init__(self, content):
        self.content = content
        self.calls = []

    def chat(self, model, messages, *, options):
        self.calls.append((model, messages, options))
        return {"message": {"content": self.content}}


class SemanticEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.case = AnswerCase(
            question="What is the scheduled day?",
            answer="Tuesday [Source 1].",
            sources=({
                "citation_id": 1,
                "source": "fixture.md",
                "evidence": "The scheduled day is Tuesday.",
            },),
            claims=(AnswerClaim("The scheduled day is Tuesday.", True, (1,), "supported"),),
        )

    def test_calibration_scores_against_human_labels(self):
        report = evaluate_semantic_support([self.case], FakeJudge("supported"))
        self.assertEqual(report["accuracy"], 1.0)
        self.assertEqual(report["per_label"]["supported"]["recall"], 1.0)
        self.assertEqual(report["confusion_matrix"]["supported"]["supported"], 1)

    def test_wrong_prediction_is_counted(self):
        report = evaluate_semantic_support([self.case], FakeJudge("contradicted"))
        self.assertEqual(report["accuracy"], 0.0)
        self.assertEqual(report["confusion_matrix"]["supported"]["contradicted"], 1)

    def test_requires_human_gold_label(self):
        case = AnswerCase(
            question="Q", answer="A",
            sources=({"citation_id": 1, "source": "x", "evidence": "Evidence."},),
            claims=(AnswerClaim("A", True, (1,), None),),
        )
        with self.assertRaises(ValueError):
            evaluate_semantic_support([case], FakeJudge("supported"))

    def test_no_cited_evidence_is_not_sent_to_model(self):
        client = FakeOllama("")
        judge = OllamaSemanticJudge(client, "judge-model")
        result = judge.judge("A claim", [])
        self.assertEqual(result["label"], "uncertain")
        self.assertEqual(client.calls, [])

    def test_empty_evidence_text_is_not_sent_to_model(self):
        case = AnswerCase(
            question="Q", answer="A",
            sources=({"citation_id": 1, "source": "x", "evidence": ""},),
            claims=(AnswerClaim("A", True, (1,), "uncertain"),),
        )
        client = FakeOllama("")
        report = evaluate_semantic_support([case], OllamaSemanticJudge(client, "judge-model"))
        self.assertEqual(report["results"][0]["predicted"], "uncertain")
        self.assertEqual(client.calls, [])

    def test_curated_dataset_loads_and_preserves_evidence(self):
        cases = load_answer_cases("eval/answer_quality_smoke.jsonl")
        self.assertEqual(len(cases), 8)
        self.assertEqual(cases[0].sources[0]["evidence"], "The scheduled day is Tuesday.")
        self.assertEqual({case.claims[0].support for case in cases},
                         {"supported", "unsupported", "contradicted", "uncertain"})

    def test_ollama_judge_parses_strict_json_and_uses_zero_temperature(self):
        client = FakeOllama(json.dumps({
            "label": "supported",
            "rationale": "The source states the same fact.",
            "supporting_citations": [1],
        }))
        judge = OllamaSemanticJudge(client, "judge-model")
        result = judge.judge("A claim", [{"citation_id": 1, "source": "x", "text": "Evidence."}])
        self.assertEqual(result["label"], "supported")
        self.assertEqual(client.calls[0][2]["temperature"], 0)

    def test_rejects_unknown_citation_from_judge(self):
        client = FakeOllama(json.dumps({
            "label": "supported", "rationale": "Reason.", "supporting_citations": [99],
        }))
        judge = OllamaSemanticJudge(client, "judge-model")
        with self.assertRaises(ValueError):
            judge.judge("A claim", [{"citation_id": 1, "source": "x", "text": "Evidence."}])


if __name__ == "__main__":
    unittest.main()
