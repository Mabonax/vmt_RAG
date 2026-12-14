import unittest
from types import SimpleNamespace

from fastapi.testclient import TestClient

from vmt_intelligence.api.app import create_app
from vmt_intelligence.engines.rag import Chunk


class FakeClient:
    context = 8192
    embedding_model = "nomic-embed-text:latest"

    def models(self):
        return {"gemma4:12b": "digest", "nomic-embed-text:latest": "embed"}

    def chat(self, model, system, prompt, stream=False, max_output=1200):
        return "The project budget is R125,000 [Source 1]."


class FakeEngine:
    def __init__(self):
        self.client = FakeClient()
        self.search = SimpleNamespace(chunks=[Chunk("demo.txt", None, 1, "Project budget R125,000.")])

    def retrieve(self, query, top=5, allowed_sources=None):
        if allowed_sources is not None and self.search.chunks[0].source not in allowed_sources:
            return []
        return [(self.search.chunks[0], 0.8)]

    def refresh(self, force=False):
        return {"updated": 0, "unchanged": 1, "removed": 0, "failed": 0}

    def load(self):
        return self.search.chunks

    def close(self):
        pass


class ApiSecurityTests(unittest.TestCase):
    def make_indexed_demo_store(self, principals=("default",)):
        import tempfile
        from pathlib import Path
        from vmt_intelligence.documents.lifecycle import DocumentStore
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        store = DocumentStore(root / "metadata.sqlite3", root / "documents", root / "archive")
        source = root / "documents" / "demo.txt"
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text("Project budget R125,000.", encoding="utf-8")
        store.create_document(document_id="demo-doc", filename="demo.txt",
            relative_path="demo.txt", storage_path=source, content_type="text/plain",
            size_bytes=24, sha256="d" * 64, classification="internal",
            description="demo fixture", principals=principals)
        job = store.claim_job()
        store.complete_job(job["id"], "demo-doc")
        return store

    def test_mcp_registry_admin_workflow_and_principal_grant(self):
        import tempfile
        from pathlib import Path
        from vmt_intelligence.mcp_governance import MCPServerRegistry
        with tempfile.TemporaryDirectory() as folder:
            registry = MCPServerRegistry(
                Path(folder) / "mcp.sqlite3", allowed_hosts={"approved.example.org"},
            )
            client = TestClient(create_app(
                engine=FakeEngine(), api_token="user-token", admin_token="admin-token",
                mcp_registry=registry,
            ))
            user = {"Authorization": "Bearer user-token"}
            admin = {"Authorization": "Bearer admin-token"}
            denied = client.get("/v1/mcp/servers", headers=user)
            self.assertEqual(denied.status_code, 401)

            registered = client.post("/v1/mcp/servers", headers=admin, json={
                "server_id": "research", "name": "Research MCP",
                "endpoint": "https://approved.example.org/mcp",
            })
            self.assertEqual(registered.status_code, 201)
            approved = client.post("/v1/mcp/servers/research/approve", headers=admin,
                                   json={"reason": "Security review passed."})
            self.assertEqual(approved.status_code, 200)

            discovered = registry.record_discovery("research", [{
                "name": "lookup", "description": "Search research records",
                "inputSchema": {"type": "object", "properties": {
                    "query": {"type": "string", "maxLength": 200}
                }, "required": ["query"]},
            }], actor="scanner")
            tool_id = discovered[0].id
            pending = client.get("/v1/mcp/tools?status=pending", headers=admin)
            self.assertEqual(pending.status_code, 200)
            self.assertEqual(pending.json()["tools"][0]["status"], "pending")

            tool_approval = client.post(f"/v1/mcp/tools/{tool_id}/approve", headers=admin,
                json={"reason": "Read-only lookup approved.", "risk": "external"})
            self.assertEqual(tool_approval.status_code, 200)
            grant = client.post(f"/v1/mcp/tools/{tool_id}/grant", headers=admin,
                json={"principal": "analyst", "reason": "Analyst role requires this lookup."})
            self.assertEqual(grant.status_code, 200)
            self.assertIn(f"mcp:tool:{tool_id}", registry.permissions_for_principal("analyst"))

            revoke = client.post(f"/v1/mcp/tools/{tool_id}/revoke", headers=admin,
                json={"reason": "Integration test cleanup."})
            self.assertEqual(revoke.status_code, 200)
            self.assertEqual(registry.permissions_for_principal("analyst"), set())

    def test_health_is_public_and_has_request_id(self):
        client = TestClient(create_app(engine=FakeEngine(), api_token="secret"))
        response = client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers.get("x-request-id"))
        self.assertEqual(response.headers.get("cache-control"), "no-store")

    def test_protected_route_rejects_missing_or_bad_token(self):
        client = TestClient(create_app(engine=FakeEngine(), api_token="secret"))
        self.assertEqual(client.get("/v1/capabilities").status_code, 401)
        self.assertEqual(client.get("/v1/capabilities", headers={"Authorization":"Bearer wrong"}).status_code, 401)
        self.assertEqual(client.get("/v1/capabilities", headers={"Authorization":"secret"}).status_code, 401)
        self.assertEqual(client.get("/v1/capabilities", headers={"Authorization":"Basic secret"}).status_code, 401)
        self.assertEqual(client.get("/v1/capabilities", headers={"Authorization":"bearer secret"}).status_code, 200)

    def test_missing_server_token_fails_closed(self):
        client = TestClient(create_app(engine=FakeEngine(), api_token=None))
        response = client.get("/v1/capabilities")
        self.assertEqual(response.status_code, 503)

    def test_query_returns_source_and_valid_citation(self):
        store = self.make_indexed_demo_store()
        client = TestClient(create_app(engine=FakeEngine(), api_token="secret", document_store=store))
        response = client.post("/v1/query", headers={"Authorization":"Bearer secret"},
                               json={"question":"What is the budget?"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertIn("[Source 1]", body["answer"])
        self.assertTrue(body["citation_ids_valid"])
        self.assertEqual(body["sources"][0]["source"], "demo.txt")

    def test_query_rejects_uninstalled_model(self):
        client = TestClient(create_app(engine=FakeEngine(), api_token="secret", model="missing:latest"))
        response = client.post("/v1/query", headers={"Authorization":"Bearer secret"},
                               json={"question":"What is the budget?"})
        self.assertEqual(response.status_code, 503)

    def test_refresh_requires_admin_token(self):
        client = TestClient(create_app(engine=FakeEngine(), api_token="user-token", admin_token="admin-token"))
        response = client.post("/v1/documents/refresh",
                               headers={"Authorization":"Bearer user-token"}, json={})
        self.assertEqual(response.status_code, 401)
        response = client.post("/v1/documents/refresh",
                               headers={"Authorization":"Bearer admin-token"}, json={})
        self.assertEqual(response.status_code, 200)

    def test_rate_limit_protects_expensive_routes(self):
        client = TestClient(create_app(engine=FakeEngine(), api_token="secret", rate_limit=1))
        headers = {"Authorization":"Bearer secret"}
        self.assertEqual(client.get("/v1/capabilities", headers=headers).status_code, 200)
        self.assertEqual(client.get("/v1/capabilities", headers=headers).status_code, 429)

    def test_ready_checks_embedding_and_answer_models(self):
        client = TestClient(create_app(engine=FakeEngine(), api_token="secret"))
        response = client.get("/ready", headers={"Authorization":"Bearer secret"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ready")
        self.assertEqual(response.json()["answer_model"], "gemma4:12b")

    def test_ready_fails_when_answer_model_is_missing(self):
        engine = FakeEngine()
        engine.client.models = lambda: {"nomic-embed-text:latest": "embed"}
        client = TestClient(create_app(engine=engine, api_token="secret"))
        response = client.get("/ready", headers={"Authorization":"Bearer secret"})
        self.assertEqual(response.status_code, 503)

    def test_document_upload_is_admin_only_and_queued(self):
        import tempfile
        from pathlib import Path
        from vmt_intelligence.documents.lifecycle import DocumentStore
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store = DocumentStore(root / "metadata.sqlite3", root / "documents", root / "archive")
            client = TestClient(create_app(engine=FakeEngine(), api_token="user-token",
                admin_token="admin-token", background_worker=False, document_store=store))
            denied = client.post("/v1/documents", headers={"Authorization":"Bearer user-token"},
                files={"file": ("policy.txt", b"Retention is seven years.", "text/plain")})
            self.assertEqual(denied.status_code, 401)
            response = client.post("/v1/documents", headers={"Authorization":"Bearer admin-token"},
                files={"file": ("policy.txt", b"Retention is seven years.", "text/plain")},
                data={"classification":"confidential", "description":"Records policy", "owner":"POA Records Office"})
            self.assertEqual(response.status_code, 202)
            body = response.json()
            self.assertEqual(body["status"], "queued")
            self.assertEqual(body["classification"], "confidential")
            self.assertEqual(body["owner"], "POA Records Office")
            self.assertEqual(body["size_bytes"], 25)
            self.assertTrue((root / "documents" / body["relative_path"]).exists())
            listed = client.get("/v1/documents", headers={"Authorization":"Bearer user-token"})
            self.assertEqual(listed.json()["documents"][0]["id"], body["id"])
            jobs = client.get("/v1/documents/jobs", headers={"Authorization":"Bearer admin-token"})
            self.assertEqual(jobs.json()["jobs"][0]["status"], "queued")

    def test_document_upload_rejects_unsupported_extension(self):
        client = TestClient(create_app(engine=FakeEngine(), api_token="secret", background_worker=False))
        response = client.post("/v1/documents", headers={"Authorization":"Bearer secret"},
            files={"file": ("payload.exe", b"not a document", "application/octet-stream")})
        self.assertEqual(response.status_code, 415)

    def test_document_archive_removes_source_from_active_tree(self):
        import tempfile
        from pathlib import Path
        from vmt_intelligence.documents.lifecycle import DocumentStore
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store = DocumentStore(root / "metadata.sqlite3", root / "documents", root / "archive")
            client = TestClient(create_app(engine=FakeEngine(), api_token="user-token",
                admin_token="admin-token", background_worker=False, document_store=store))
            uploaded = client.post("/v1/documents", headers={"Authorization":"Bearer admin-token"},
                files={"file": ("policy.txt", b"Retention is seven years.", "text/plain")}).json()
            archived = client.post(f"/v1/documents/{uploaded['id']}/archive",
                headers={"Authorization":"Bearer admin-token"})
            self.assertEqual(archived.status_code, 200)
            self.assertEqual(archived.json()["status"], "archived")
            self.assertFalse((root / "documents" / uploaded["relative_path"]).exists())
            self.assertTrue((root / "archive" / uploaded["id"] / "versions" / "v1" / "policy.txt").exists())


    def test_document_version_endpoint_preserves_history(self):
        import tempfile
        from pathlib import Path
        from vmt_intelligence.documents.lifecycle import DocumentStore
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store = DocumentStore(root / "metadata.sqlite3", root / "documents", root / "archive")
            client = TestClient(create_app(engine=FakeEngine(), api_token="secret",
                background_worker=False, document_store=store))
            headers = {"Authorization": "Bearer secret"}
            original = client.post("/v1/documents", headers=headers,
                files={"file": ("policy.txt", b"Retention is seven years.", "text/plain")}).json()
            updated = client.post(f"/v1/documents/{original['id']}/versions", headers=headers,
                files={"file": ("policy.txt", b"Retention is ten years.", "text/plain")})
            self.assertEqual(updated.status_code, 202)
            self.assertEqual(updated.json()["version"], 2)
            history = client.get(f"/v1/documents/{original['id']}/versions", headers=headers)
            self.assertEqual([v["version"] for v in history.json()["versions"]], [2, 1])


    def test_principal_acl_blocks_retrieval_and_metadata_before_model_context(self):
        store = self.make_indexed_demo_store(principals=("alice",))
        client = TestClient(create_app(
            engine=FakeEngine(), api_token="legacy-token", admin_token="admin-token",
            principal_tokens={"alice-secret":"alice", "bob-secret":"bob"},
            document_store=store,
        ))
        alice = {"Authorization":"Bearer alice-secret"}
        bob = {"Authorization":"Bearer bob-secret"}
        allowed = client.post("/v1/query", headers=alice, json={"question":"What is the budget?"})
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual(allowed.json()["sources"][0]["source"], "demo.txt")
        denied = client.post("/v1/query", headers=bob, json={"question":"What is the budget?"})
        self.assertTrue(denied.json()["abstained"])
        self.assertEqual(denied.json()["sources"], [])
        self.assertEqual(client.post("/v1/retrieve", headers=bob,
            json={"query":"budget"}).json()["results"], [])
        self.assertEqual(client.get("/v1/documents/demo-doc", headers=bob).status_code, 404)
        self.assertEqual(client.get("/v1/documents", headers=bob).json()["documents"], [])
        self.assertEqual(client.get("/v1/documents/demo-doc", headers=alice).status_code, 200)

    def test_admin_can_replace_document_acl(self):
        store = self.make_indexed_demo_store(principals=("alice",))
        client = TestClient(create_app(engine=FakeEngine(), api_token="alice-token",
            admin_token="admin-token", principal_tokens={"alice-token":"alice", "bob-token":"bob"},
            document_store=store))
        response = client.put("/v1/documents/demo-doc/acl",
            headers={"Authorization":"Bearer admin-token"},
            json={"principals":["bob"]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([grant["principal"] for grant in response.json()["grants"]], ["bob"])
        self.assertEqual(client.get("/v1/documents/demo-doc",
            headers={"Authorization":"Bearer alice-token"}).status_code, 404)
        self.assertEqual(client.get("/v1/documents/demo-doc",
            headers={"Authorization":"Bearer bob-token"}).status_code, 200)


    def test_mcp_management_queues_history_health_and_principal_endpoints(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch
        from vmt_intelligence.mcp_governance import MCPServerRegistry
        with tempfile.TemporaryDirectory() as folder:
            registry = MCPServerRegistry(
                Path(folder) / "mcp.sqlite3", allowed_hosts={"approved.example.org"},
            )
            registry.register_server(
                server_id="research", name="Research",
                endpoint="https://approved.example.org/mcp", created_by="admin",
            )
            registry.approve_server("research", actor="admin", reason="Reviewed.")
            tool = registry.record_discovery("research", [{
                "name": "lookup", "description": "Find records",
                "inputSchema": {"type": "object", "properties": {}},
            }], actor="scanner")[0]
            client = TestClient(create_app(
                engine=FakeEngine(), api_token="user-token", admin_token="admin-token",
                mcp_registry=registry,
            ))
            admin = {"Authorization": "Bearer admin-token"}
            user = {"Authorization": "Bearer user-token"}

            self.assertEqual(client.get("/v1/mcp/approvals", headers=user).status_code, 401)
            queue = client.get("/v1/mcp/approvals", headers=admin)
            self.assertEqual(queue.status_code, 200)
            self.assertEqual(queue.json()["tools"][0]["id"], tool.id)

            registry.approve_tool(tool.id, actor="admin", reason="Approved.")
            registry.grant_tool(tool.id, principal="analyst", actor="admin", reason="Role access.")
            principals = client.get("/v1/mcp/principals", headers=admin)
            self.assertEqual(principals.json()["principals"][0]["principal"], "analyst")
            grants = client.get("/v1/mcp/principals/analyst/grants", headers=admin)
            self.assertEqual(grants.json()["grants"][0]["tool_id"], tool.id)
            self.assertIn(f"mcp:tool:{tool.id}", grants.json()["permissions"])

            health = client.get("/v1/mcp/servers/research/health", headers=admin)
            self.assertEqual(health.status_code, 200)
            self.assertEqual(health.json()["connection_status"], "unknown")

            history = client.get("/v1/mcp/servers/research/discovery-history", headers=admin)
            self.assertEqual(history.status_code, 200)
            self.assertEqual(history.json()["history"][0]["status"], "success")

            versions = client.get(f"/v1/mcp/tools/{tool.id}/schema-versions", headers=admin)
            self.assertEqual(versions.status_code, 200)
            self.assertEqual(versions.json()["versions"][0]["version"], 1)

            with patch.object(MCPServerRegistry, "test_connection", return_value={
                "server_id": "research", "connection_status": "online",
                "last_checked_at": "2026-12-14T00:00:00Z", "latency_ms": 15,
                "tools_available": 1, "resources_available": 0, "prompts_available": 0,
            }):
                tested = client.post("/v1/mcp/servers/research/test-connection", headers=admin)
            self.assertEqual(tested.status_code, 200)
            self.assertEqual(tested.json()["connection_status"], "online")


if __name__ == "__main__":
    unittest.main()


class MCPAdminConsoleTests(unittest.TestCase):
    def test_console_is_served_but_governance_data_stays_admin_protected(self):
        client = TestClient(create_app(
            engine=FakeEngine(), api_token="user-token", admin_token="admin-token",
        ))
        page = client.get("/admin/mcp")
        self.assertEqual(page.status_code, 200)
        self.assertIn("MCP GOVERNANCE CONSOLE", page.text)
        self.assertIn("/v1/mcp/servers", page.text)
        self.assertEqual(client.get("/v1/mcp/servers").status_code, 401)
        self.assertEqual(client.get("/v1/mcp/servers", headers={
            "Authorization": "Bearer user-token",
        }).status_code, 401)


class InstitutionalIntegrationTests(unittest.TestCase):
    def test_jwt_identity_mode_maps_principal_and_requires_admin_role(self):
        import os
        from unittest.mock import patch

        class FakeIdentity:
            def __init__(self, **kwargs):
                pass
            def authenticate(self, token):
                if token == "user-jwt":
                    return "department.user", {"vmt-user"}
                if token == "admin-jwt":
                    return "security.admin", {"vmt-admin"}
                raise PermissionError("bad token")
            def is_admin(self, roles):
                return "vmt-admin" in roles

        with patch.dict(os.environ, {
            "VMT_IDENTITY_MODE": "jwt",
            "VMT_JWKS_URL": "https://identity.example.org/.well-known/jwks.json",
            "VMT_JWT_ISSUER": "https://identity.example.org/",
            "VMT_JWT_AUDIENCE": "vmt-intelligence",
        }), patch("vmt_intelligence.api.app.InstitutionalIdentityProvider", FakeIdentity):
            client = TestClient(create_app(engine=FakeEngine(), api_token=None, admin_token=None))
            self.assertEqual(client.get("/v1/capabilities", headers={
                "Authorization": "Bearer user-jwt",
            }).status_code, 200)
            self.assertEqual(client.get("/v1/mcp/servers", headers={
                "Authorization": "Bearer user-jwt",
            }).status_code, 403)
            self.assertEqual(client.get("/v1/mcp/servers", headers={
                "Authorization": "Bearer admin-jwt",
            }).status_code, 200)

    def test_mcp_metrics_endpoint_is_admin_only_and_reports_counts(self):
        client = TestClient(create_app(engine=FakeEngine(), api_token="user", admin_token="admin"))
        client.get("/v1/mcp/servers", headers={"Authorization": "Bearer admin"})
        denied = client.get("/v1/mcp/metrics", headers={"Authorization": "Bearer user"})
        self.assertEqual(denied.status_code, 401)
        response = client.get("/v1/mcp/metrics", headers={"Authorization": "Bearer admin"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("vmt_mcp_http_requests_total", response.json()["prometheus"])

    def test_prometheus_metrics_route_returns_text_exposition(self):
        client = TestClient(create_app(engine=FakeEngine(), api_token="user", admin_token="admin"))
        response = client.get("/v1/mcp/metrics/prometheus", headers={
            "Authorization": "Bearer admin",
        })
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/plain", response.headers["content-type"])
        self.assertIn("vmt_mcp_servers", response.text)
