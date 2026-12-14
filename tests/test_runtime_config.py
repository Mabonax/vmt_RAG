import os
import unittest
import tempfile
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from vmt_intelligence.engines.rag import Index, Ollama


class RuntimeConfigTests(unittest.TestCase):
    def test_ollama_url_can_be_configured_for_container_deployment(self):
        with patch.dict(os.environ, {"VMT_OLLAMA_URL": "http://ollama.internal:11434"}):
            client = Ollama()
        self.assertEqual(client.base_url, "http://ollama.internal:11434")

    def test_explicit_ollama_url_overrides_environment(self):
        with patch.dict(os.environ, {"VMT_OLLAMA_URL": "http://ignored:11434"}):
            client = Ollama(base_url="http://127.0.0.1:11434/")
        self.assertEqual(client.base_url, "http://127.0.0.1:11434")


    def test_sqlite_index_connection_can_be_used_by_api_worker_threads(self):
        class Client:
            embedding_model = "nomic-embed-text:latest"

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            index = Index(root / "index.sqlite3", root / "documents", Client())
            errors = []

            def load_index():
                try:
                    chunks, vectors = index.load()
                    self.assertEqual(chunks, [])
                    self.assertEqual(vectors.shape, (0, 0))
                except Exception as exc:
                    errors.append(exc)

            worker = Thread(target=load_index)
            worker.start()
            worker.join(timeout=5)
            index.close()
            self.assertFalse(worker.is_alive(), "Index worker did not finish.")
            self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
