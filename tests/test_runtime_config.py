import os
import unittest
from unittest.mock import patch

from vmt_intelligence.engines.rag import Ollama


class RuntimeConfigTests(unittest.TestCase):
    def test_ollama_url_can_be_configured_for_container_deployment(self):
        with patch.dict(os.environ, {"VMT_OLLAMA_URL": "http://ollama.internal:11434"}):
            client = Ollama()
        self.assertEqual(client.base_url, "http://ollama.internal:11434")

    def test_explicit_ollama_url_overrides_environment(self):
        with patch.dict(os.environ, {"VMT_OLLAMA_URL": "http://ignored:11434"}):
            client = Ollama(base_url="http://127.0.0.1:11434/")
        self.assertEqual(client.base_url, "http://127.0.0.1:11434")


if __name__ == "__main__":
    unittest.main()
