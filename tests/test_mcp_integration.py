import asyncio
import unittest
from types import SimpleNamespace

from mcp import Client

from vmt_intelligence.mcp_server import build_server


class FakeStore:
    def __init__(self):
        self.documents = {
            "doc-allowed": {
                "id": "doc-allowed", "filename": "allowed.md",
                "relative_path": "records/allowed.md", "status": "indexed",
                "classification": "internal", "description": "Accessible fixture",
                "version": 1, "size_bytes": 20, "content_type": "text/markdown",
                "sha256": "a" * 64, "updated_at": "2026-12-13T00:00:00Z",
            },
            "doc-private": {
                "id": "doc-private", "filename": "private.md",
                "relative_path": "records/private.md", "status": "indexed",
                "classification": "confidential", "description": "Private fixture",
                "version": 1, "size_bytes": 22, "content_type": "text/markdown",
                "sha256": "b" * 64, "updated_at": "2026-12-13T00:00:00Z",
            },
        }

    def accessible_sources(self, principal):
        if principal == "reader":
            return {"records/allowed.md"}
        return set()

    def list_documents(self, *, status=None, limit=50, offset=0, principal=None):
        rows = list(self.documents.values())
        if status:
            rows = [row for row in rows if row["status"] == status]
        if principal == "reader":
            rows = [row for row in rows if row["id"] == "doc-allowed"]
        else:
            rows = []
        return rows[offset:offset + limit]

    def get_document(self, document_id):
        return self.documents.get(document_id)

    def can_read_document(self, document_id, principal):
        return principal == "reader" and document_id == "doc-allowed"


class FakeEngine:
    def retrieve(self, query, top=5, allowed_sources=None):
        source = "records/allowed.md"
        if allowed_sources is not None and source not in allowed_sources:
            return []
        chunk = SimpleNamespace(
            source=source, page=2, number=1,
            text="The approved programme budget is R125,000.",
        )
        return [(chunk, 0.91)][:top]


class MCPIntegrationTests(unittest.TestCase):
    def test_tools_and_resources_enforce_document_acl(self):
        server, _engine, _store = build_server(
            engine=FakeEngine(),
            document_store=FakeStore(),
            stdio_principal="reader",
            http_auth=False,
        )

        async def exercise():
            async with Client(server) as client:
                sources = await client.call_tool("list_indexed_sources", {})
                self.assertFalse(sources.is_error)
                self.assertIn("allowed.md", sources.content[0].text)
                self.assertNotIn("private.md", sources.content[0].text)

                results = await client.call_tool(
                    "search_knowledge_base", {"query": "programme budget", "top": 5}
                )
                self.assertFalse(results.is_error)
                self.assertIn("R125,000", results.content[0].text)

                metadata = await client.call_tool(
                    "get_document_metadata", {"document_id": "doc-private"}
                )
                self.assertTrue(metadata.is_error)
                self.assertIn("Document is unavailable", metadata.content[0].text)

                resource = await client.read_resource("vmt://knowledge/documents/doc-allowed")
                self.assertIn("allowed.md", resource.contents[0].text)

        asyncio.run(exercise())

    def test_http_auth_refuses_unconfigured_tokens(self):
        with self.assertRaises(RuntimeError):
            build_server(
                engine=FakeEngine(),
                document_store=FakeStore(),
                http_auth=True,
                token_map={},
                resource_url="https://mcp.example.org/mcp",
                issuer_url="https://identity.example.org/",
            )


if __name__ == "__main__":
    unittest.main()
