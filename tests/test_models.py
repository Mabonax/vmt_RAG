import io
import json
import unittest
from unittest.mock import patch

from vmt_intelligence.models.model_router import ModelRouter
from vmt_intelligence.models.ollama_client import OllamaClient, OllamaError


class ModelRouterTests(unittest.TestCase):
    def test_resolves_capability_defaults(self):
        router = ModelRouter(installed={"gemma4:12b", "nomic-embed-text:latest", "qwen3.5:4b", "deepseek-r1-local:7b"})
        self.assertEqual(router.resolve("chat"), "gemma4:12b")
        self.assertEqual(router.resolve("embedding"), "nomic-embed-text:latest")
        self.assertEqual(router.resolve("query_rewrite"), "qwen3.5:4b")
        self.assertEqual(router.resolve("reasoning"), "deepseek-r1-local:7b")

    def test_rejects_missing_local_model(self):
        with self.assertRaises(LookupError):
            ModelRouter(installed=set()).resolve("chat")

    def test_rejects_cloud_alias(self):
        with self.assertRaises(ValueError):
            ModelRouter().resolve("chat", "example:cloud")


class OllamaStreamingTests(unittest.TestCase):
    def test_stream_chat_yields_content_until_done(self):
        events = (
            {"message": {"content": "Hello"}, "done": False},
            {"message": {"content": " world"}, "done": True},
        )
        response = io.BytesIO(b"".join(
            (json.dumps(event) + "\n").encode() for event in events
        ))
        client = OllamaClient()
        with patch.object(client._opener, "open", return_value=response):
            result = list(client.stream_chat("local-model", [{"role": "user", "content": "Hi"}]))
        self.assertEqual(result, ["Hello", " world"])

    def test_stream_chat_rejects_incomplete_stream(self):
        response = io.BytesIO(b'{"message":{"content":"partial"},"done":false}\n')
        client = OllamaClient()
        with patch.object(client._opener, "open", return_value=response):
            with self.assertRaises(OllamaError):
                list(client.stream_chat("local-model", [{"role": "user", "content": "Hi"}]))


if __name__ == "__main__":
    unittest.main()
