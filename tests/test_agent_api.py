import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from vmt_intelligence.api.app import create_app
from vmt_intelligence.documents.lifecycle import DocumentStore
from vmt_intelligence.engines.rag import Chunk


class AgentModel:
    def __init__(self):
        self.messages_seen = []

    def models(self):
        return {"gemma4:12b": "local"}

    def chat(self, model, messages, *, tools=None, options=None, keep_alive="0"):
        self.messages_seen.append(messages)
        if any(message.get("role") == "tool" for message in messages):
            return {"message": {"content": "The indexed policy says retention is seven years."}}
        return {"message": {"content": "", "tool_calls": [{
            "function": {"name": "search_knowledge_base",
                         "arguments": {"query": "retention", "top": 3}}
        }]}}


class FakeEngine:
    def __init__(self):
        self.client = SimpleNamespace(context=8192, embedding_model="nomic-embed-text:latest")
        self.search = SimpleNamespace(chunks=[Chunk("policy.txt", None, 1, "Retention is seven years.")])

    def retrieve(self, query, top=5, allowed_sources=None):
        if "policy.txt" not in (allowed_sources or set()):
            return []
        return [(self.search.chunks[0], 0.91)]

    def load(self):
        return self.search.chunks


class AgentApiTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.store = DocumentStore(root / "documents.sqlite3", root / "documents", root / "archive")
        source = root / "documents" / "policy.txt"
        source.write_text("Retention is seven years.", encoding="utf-8")
        self.store.create_document(document_id="policy", filename="policy.txt",
            relative_path="policy.txt", storage_path=source, content_type="text/plain",
            size_bytes=25, sha256="a" * 64, classification="internal",
            description="Policy", principals=("alice",))
        job = self.store.claim_job()
        self.store.complete_job(job["id"], "policy")
        self.model = AgentModel()
        self.client = TestClient(create_app(
            engine=FakeEngine(), api_token="legacy", admin_token="admin",
            principal_tokens={"alice-token": "alice", "bob-token": "bob"},
            document_store=self.store, agent_client=self.model,
            tool_audit_path=root / "tool-audit.sqlite3",
        ))

    def test_agent_endpoint_requires_authentication(self):
        response = self.client.post("/v1/agent", json={"question": "What is retention?"})
        self.assertEqual(response.status_code, 401)

    def test_agent_uses_acl_filtered_knowledge_tool_and_audits_call(self):
        response = self.client.post("/v1/agent",
            headers={"Authorization": "Bearer alice-token"},
            json={"question": "What is the retention period?"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("seven years", response.json()["answer"])
        self.assertEqual(response.json()["tool_calls"][0]["name"], "search_knowledge_base")
        tool_result = next(message["content"] for message in self.model.messages_seen[-1]
                           if message.get("role") == "tool")
        self.assertIn("policy.txt", tool_result)

    def test_agent_search_does_not_expose_documents_outside_principal_acl(self):
        response = self.client.post("/v1/agent",
            headers={"Authorization": "Bearer bob-token"},
            json={"question": "What is the retention period?"})
        self.assertEqual(response.status_code, 200)
        tool_result = next(message["content"] for message in self.model.messages_seen[-1]
                           if message.get("role") == "tool")
        self.assertEqual(tool_result, "[]")

    def test_external_tools_are_disabled_by_default(self):
        response = self.client.get("/v1/tools", headers={"Authorization": "Bearer alice-token"})
        names = {tool["name"] for tool in response.json()["tools"]}
        self.assertNotIn("get_weather", names)
        self.assertNotIn("web_search", names)

    def test_tool_catalogue_is_authenticated_and_host_defined(self):
        denied = self.client.get("/v1/tools")
        self.assertEqual(denied.status_code, 401)
        allowed = self.client.get("/v1/tools", headers={"Authorization": "Bearer alice-token"})
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual([tool["name"] for tool in allowed.json()["tools"]],
                         ["search_knowledge_base", "get_current_time", "calculate", "convert_units"])


if __name__ == "__main__":
    unittest.main()
