import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import io
import json
import numpy as np
import rag
from vmt_intelligence.engines import rag as engine_rag


class FakeOllama:
    context = 8192

    def __init__(self):
        self.calls = 0
        self.fail = False

    def embed(self, texts):
        self.calls += 1
        if self.fail:
            raise rag.OllamaError("simulated outage")
        vectors = np.array([[1.0, 0.0] if "moya" in t.lower()
                            else [0.0, 1.0] for t in texts], dtype=np.float32)
        return vectors

    def chat(self, model, system, prompt, stream=False, max_output=2048):
        if stream:
            return "The budget is R125,000. [Source 1]"
        return "Project Moya budget"


class RAGTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.docs = self.root / "documents"
        self.docs.mkdir()
        self.client = FakeOllama()
        self.index = rag.Index(self.root / "index.sqlite3", self.docs, self.client)
        self.models = {rag.EMBED_MODEL: "digest-1"}
        self.addCleanup(self.temp.cleanup)
        self.addCleanup(self.index.close)

    def write(self, name, value):
        (self.docs / name).write_text(value, encoding="utf-8")

    def test_chunk_overlap_and_progress(self):
        chunks = list(rag.chunk_text(" ".join(str(i) for i in range(12)), 5, 2))
        self.assertEqual(chunks, ["0 1 2 3 4", "3 4 5 6 7", "6 7 8 9 10", "9 10 11"])
        self.assertEqual(list(rag.chunk_text(" ")), [])
        with self.assertRaises(ValueError):
            list(rag.chunk_text("a", 2, 2))

    def test_incremental_refresh_and_delete(self):
        self.write("moya.txt", "Moya budget R125,000.")
        self.assertEqual(self.index.refresh(self.models)["updated"], 1)
        calls = self.client.calls
        self.assertEqual(self.index.refresh(self.models)["unchanged"], 1)
        self.assertEqual(self.client.calls, calls)
        self.write("moya.txt", "Moya budget R150,000.")
        self.index.refresh(self.models)
        self.assertIn("R150,000", self.index.load()[0][0].text)
        (self.docs / "moya.txt").unlink()
        self.assertEqual(self.index.refresh(self.models)["removed"], 1)
        self.assertEqual(len(self.index.load()[0]), 0)

    def test_model_digest_invalidates_cache(self):
        self.write("moya.txt", "Moya")
        self.index.refresh(self.models)
        self.assertEqual(self.index.refresh({rag.EMBED_MODEL: "new"})["updated"], 1)

    def test_rollback_on_ollama_outage(self):
        self.write("moya.txt", "Moya original")
        self.index.refresh(self.models)
        self.write("moya.txt", "Moya updated")
        self.client.fail = True
        with self.assertRaises(rag.OllamaError):
            self.index.refresh(self.models)
        self.assertEqual(self.index.load()[0][0].text, "Moya original")

    def test_hybrid_search(self):
        self.write("moya.txt", "Moya VMT-MOYA-001 budget R125,000.")
        self.write("other.txt", "Other project has no cost estimate.")
        self.index.refresh(self.models)
        search = rag.Search(*self.index.load(), self.client)
        result = search.retrieve(["Moya budget", "VMT-MOYA-001"], top=1)
        self.assertEqual(result[0][0].source, "moya.txt")
        self.assertGreater(search.bm25.search("VMT-MOYA-001").max(), 0)

    def test_retrieval_filters_sources_before_ranking(self):
        self.write("moya.txt", "Moya budget R125,000.")
        self.write("other.txt", "Other project confidential budget R900,000.")
        self.index.refresh(self.models)
        search = rag.Search(*self.index.load(), self.client)
        result = search.retrieve(["budget"], top=5, allowed_sources={"other.txt"})
        self.assertTrue(result)
        self.assertEqual({chunk.source for chunk, _ in result}, {"other.txt"})
        self.assertEqual(search.retrieve(["budget"], allowed_sources=set()), [])

    def test_single_document_bm25(self):
        bm25 = rag.BM25([rag.Chunk("a", None, 1, "reference X123")])
        self.assertGreater(bm25.search("X123")[0], 0)

    def test_context_and_citations(self):
        passage = rag.Chunk("a.pdf", 7, 1, "A fact.")
        text, sources = rag.context_for([(passage, 0.9)], 200)
        self.assertIn("PDF page 7", text)
        self.assertEqual(len(sources), 1)
        self.assertEqual(rag.citation_ids("Fact [Source 1]."), {1})
        media = rag.Chunk("townhall-evidence.md", None, 2,
                          "- [00:42.000–00:45.000] **SPEECH:** Launch is Monday.")
        media_context, _ = rag.context_for([(media, 0.8)], 500)
        self.assertIn("media timestamp 42.000s–45.000s", media_context)
        self.assertEqual(rag.context_for([(passage, 0.9)], 1), ("", []))

    def test_empty_search(self):
        self.assertEqual(rag.Search([], np.empty((0, 0)), self.client).retrieve(["x"]), [])

    def test_document_formats(self):
        from docx import Document
        from pypdf import PdfWriter
        doc = Document()
        doc.add_paragraph("Moya paragraph")
        doc.add_table(rows=1, cols=1).cell(0, 0).text = "Moya table"
        doc.save(self.docs / "word.docx")
        text = rag.extract(self.docs / "word.docx", self.docs)[0].text
        self.assertIn("Moya paragraph", text)
        self.assertIn("Moya table", text)
        pdf = PdfWriter()
        pdf.add_blank_page(width=100, height=100)
        pdf.write(self.docs / "scan.pdf")
        self.assertEqual(rag.extract(self.docs / "scan.pdf", self.docs), [])

    def test_html_json_and_xml_ingestion(self):
        (self.docs / "brief.html").write_text(
            "<html><head><title>Ignore title</title><script>secret()</script></head>"
            "<body><h1>Project Moya</h1><p>Budget R125,000.</p>"
            "<style>.hidden{display:none}</style></body></html>",
            encoding="utf-8",
        )
        (self.docs / "data.json").write_text(
            '{"project":"Moya","budget":"R125,000"}', encoding="utf-8"
        )
        (self.docs / "policy.xml").write_text(
            "<policy><name>Records Policy</name><retention>7 years</retention></policy>",
            encoding="utf-8",
        )
        html = rag.extract(self.docs / "brief.html", self.docs)[0].text
        self.assertIn("Project Moya", html)
        self.assertIn("Budget R125,000", html)
        self.assertNotIn("secret()", html)
        self.assertNotIn(".hidden", html)
        json_text = rag.extract(self.docs / "data.json", self.docs)[0].text
        self.assertIn('"budget": "R125,000"', json_text)
        xml_text = rag.extract(self.docs / "policy.xml", self.docs)[0].text
        self.assertIn("Records Policy", xml_text)
        self.assertIn("7 years", xml_text)

    def test_oversized_document_is_rejected_without_indexing(self):
        self.write("oversized.txt", "this content is larger than the configured test limit")
        with patch.object(engine_rag, "MAX_DOCUMENT_BYTES", 8):
            counts = self.index.refresh(self.models)
        self.assertEqual(counts["failed"], 1)
        self.assertEqual(self.index.load()[0], [])

    def test_stream_adapter(self):
        with patch.object(rag.Ollama, "stream_chat", return_value=iter(["Hello", " world"])):
            with patch("builtins.print"):
                self.assertEqual(rag.Ollama().chat("model", "system", "prompt", stream=True), "Hello world")

    def test_end_to_end_mock(self):
        self.write("moya.txt", "Moya budget R125,000.")
        self.index.refresh(self.models)
        search = rag.Search(*self.index.load(), self.client)
        history = []
        rag.answer_question("Moya budget?", search, self.client, "fake", history, True, 1, None)
        self.assertIn("R125,000", history[0]["answer"])


if __name__ == "__main__":
    unittest.main()
