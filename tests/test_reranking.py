import unittest
from vmt_intelligence.engines.rag import Chunk
from vmt_intelligence.engines.reranking import CrossEncoderReranker


class RerankingTests(unittest.TestCase):
    def test_reranks_with_injected_predictor(self):
        passages = [(Chunk("a", 1, 1, "less relevant"), .9), (Chunk("b", 1, 1, "more relevant"), .5)]
        result = CrossEncoderReranker(predictor=lambda pairs: [0.1, 0.9]).rerank("question", passages, top=1)
        self.assertEqual(result[0].chunk.source, "b")

    def test_rejects_empty_query(self):
        with self.assertRaises(ValueError):
            CrossEncoderReranker(predictor=lambda pairs: []).rerank(" ", [], top=1)


if __name__ == "__main__":
    unittest.main()
