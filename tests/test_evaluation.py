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

    def test_ragas_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ragas.jsonl"
            count = export_ragas_jsonl(path, [{"question":"Q","contexts":["evidence"],"answer":"A","ground_truth":"G"}])
            self.assertEqual(count, 1)
            self.assertEqual(json.loads(path.read_text())["ground_truth"], "G")


if __name__ == "__main__":
    unittest.main()
