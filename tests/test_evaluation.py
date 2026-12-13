import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from vmt_intelligence.engines.evaluation import RetrievalCase, evaluate_retrieval, export_ragas_jsonl, load_cases


class EvaluationTests(unittest.TestCase):
    def test_retrieval_metrics(self):
        cases = [RetrievalCase("Who is caretaker?", ("agreement.pdf",))]
        def retrieve(_query, top=5):
            return [(SimpleNamespace(source="other.pdf"), .8), (SimpleNamespace(source="agreement.pdf"), .7)]
        result = evaluate_retrieval(cases, retrieve, top=2)
        self.assertEqual(result["hit_rate"], 1)
        self.assertEqual(result["mrr"], .5)
        self.assertEqual(result["mean_recall_at_k"], 1)
        self.assertEqual(result["mean_precision_at_k"], .5)

    def test_load_cases_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.jsonl"
            path.write_text(json.dumps({"question":"Q","relevant_sources":["a.pdf"]}) + "\n", encoding="utf-8")
            self.assertEqual(load_cases(path)[0].question, "Q")
            path.write_text('{"question":"Q"}', encoding="utf-8")
            with self.assertRaises(ValueError):
                load_cases(path)

    def test_timestamp_level_evidence_retrieval(self):
        from vmt_intelligence.engines.evaluation import RetrievalCase

        chunk = SimpleNamespace(
            source="townhall-evidence.md",
            text="- [00:42.000–00:45.000] **SPEECH:** The launch is Monday.",
        )
        case = RetrievalCase(
            "When is the launch?",
            ("townhall-evidence.md",),
            ({"source": "townhall-evidence.md", "timestamp_start_seconds": 43.0,
              "tolerance_seconds": 2.0},),
        )
        result = evaluate_retrieval(
            [case], lambda _query, top=5: [(chunk, 0.9)], top=1
        )
        self.assertEqual(result["evidence_locator_cases"], 1)
        self.assertEqual(result["evidence_locator_hit_rate"], 1.0)
        self.assertTrue(result["results"][0]["evidence_locator_hit"])

    def test_load_timestamp_evidence_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cases.jsonl"
            path.write_text(json.dumps({
                "question": "What was said?",
                "relevant_sources": ["townhall-evidence.md"],
                "relevant_evidence": [{
                    "source": "townhall-evidence.md",
                    "timestamp_start_seconds": 42.0,
                    "tolerance_seconds": 1.5,
                }],
            }) + "\\n", encoding="utf-8")
            case = load_cases(path)[0]
            self.assertEqual(case.relevant_evidence[0]["timestamp_start_seconds"], 42.0)

    def test_ragas_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ragas.jsonl"
            count = export_ragas_jsonl(path, [{"question":"Q","contexts":["evidence"],"answer":"A","ground_truth":"G"}])
            self.assertEqual(count, 1)
            self.assertEqual(json.loads(path.read_text())["ground_truth"], "G")


if __name__ == "__main__":
    unittest.main()
