import asyncio
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from pathlib import Path
from types import SimpleNamespace

from vmt_intelligence.mcp_governance import MCPServerRegistry, MCPToolGovernance
from vmt_intelligence.tools.registry import ToolAuditLog, ToolExecutor, ToolRegistry, validate_arguments
from vmt_intelligence.mcp_client import MCPRemoteClient


class FakeRemoteClient:
    def __init__(self, endpoint, bearer_token=None):
        self.endpoint = endpoint
        self.bearer_token = bearer_token

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def discover(self):
        return {"tools": [{
            "name": "lookup", "description": "Search records",
            "inputSchema": {"type": "object", "properties": {
                "query": {"type": "string"}
            }, "required": ["query"]},
        }]}

    async def call_tool(self, name, arguments):
        return SimpleNamespace(is_error=False, content=[
            SimpleNamespace(type="text", text=f"{name}:{arguments['query']}")
        ])


class MCPGovernanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = MCPServerRegistry(
            Path(self.temp.name) / "mcp.sqlite3",
            allowed_hosts={"approved.example.org"},
        )

    def register_approved_server(self):
        self.store.register_server(
            server_id="research", name="research",
            endpoint="https://approved.example.org/mcp",
            created_by="admin",
        )
        self.store.approve_server("research", actor="admin", reason="Security review passed.")

    def test_unapproved_server_cannot_be_discovered(self):
        self.store.register_server(
            server_id="research", name="research",
            endpoint="https://approved.example.org/mcp",
            created_by="admin",
        )
        with self.assertRaises(PermissionError):
            self.store.record_discovery("research", [], actor="admin")

    def test_registration_rejects_untrusted_hosts_and_plain_http(self):
        with self.assertRaises(PermissionError):
            self.store.register_server(
                server_id="bad", name="bad",
                endpoint="https://attacker.example/mcp", created_by="admin",
            )
        with self.assertRaises(ValueError):
            self.store.register_server(
                server_id="bad", name="bad",
                endpoint="http://approved.example.org/mcp", created_by="admin",
            )

    def test_discovery_is_pending_and_schema_changes_revoke_approval(self):
        self.register_approved_server()
        discovered = self.store.record_discovery(
            "research",
            [{"name": "lookup", "description": "Search remote records",
              "inputSchema": {"type": "object", "properties": {
                  "query": {"type": "string", "maxLength": 100}
              }, "required": ["query"]}}],
            actor="admin",
        )
        self.assertEqual(discovered[0].status, "pending")
        with self.assertRaises(PermissionError):
            MCPToolGovernance(self.store).approved_tool_spec(discovered[0].id)
        approved = self.store.approve_tool(
            discovered[0].id, actor="admin", reason="Read-only research use approved.",
            permissions=("mcp:server:research", "mcp:tool:research_lookup"),
        )
        self.assertEqual(approved.status, "approved")
        changed = self.store.record_discovery(
            "research",
            [{"name": "lookup", "description": "Search remote records",
              "inputSchema": {"type": "object", "properties": {
                  "query": {"type": "string", "maxLength": 200}
              }, "required": ["query"]}}],
            actor="scanner",
        )
        self.assertEqual(changed[0].status, "pending")
        with self.assertRaises(PermissionError):
            MCPToolGovernance(self.store).approved_tool_spec(changed[0].id)

    def test_approved_tool_projects_into_host_registry_but_not_before_approval(self):
        self.register_approved_server()
        item = self.store.record_discovery(
            "research",
            [{"name": "lookup", "description": "Search records",
              "inputSchema": {"type": "object", "properties": {
                  "query": {"type": "string"}
              }, "required": ["query"]}}],
            actor="admin",
        )[0]
        with self.assertRaises(PermissionError):
            MCPToolGovernance(self.store).approved_tool_spec(item.id)
        self.store.approve_tool(item.id, actor="admin", reason="Reviewed.",
                                permissions=("mcp:server:research", "mcp:tool:research_lookup"))
        spec = MCPToolGovernance(self.store).approved_tool_spec(item.id)
        host = ToolRegistry()
        host.register(spec)
        self.assertIsNotNone(host.get("mcp_research_lookup"))

    def test_bearer_credentials_are_referenced_not_stored(self):
        server = self.store.register_server(
            server_id="secure", name="secure",
            endpoint="https://approved.example.org/mcp",
            created_by="admin", auth_mode="bearer", credential_ref="vault_research",
        )
        self.assertEqual(server.credential_ref, "vault_research")
        self.assertNotIn("secret-token", repr(server))

    def test_schema_rejects_unsupported_keywords_and_deep_objects(self):
        self.register_approved_server()
        with self.assertRaises(ValueError):
            self.store.record_discovery(
                "research",
                [{"name": "unsafe", "inputSchema": {"type": "object",
                  "properties": {"url": {"type": "string", "pattern": ".*"}}}}],
                actor="admin",
            )

    def test_controlled_discovery_and_remote_invocation(self):
        self.register_approved_server()
        discovered = self.store.discover_server(
            "research", actor="scanner", client_factory=FakeRemoteClient
        )
        self.assertEqual(discovered[0].status, "pending")
        self.store.approve_tool(
            discovered[0].id, actor="admin", reason="Reviewed.",
            permissions=("mcp:server:research", "mcp:tool:research_lookup"),
        )
        self.store.grant_tool(discovered[0].id, principal="analyst", actor="admin", reason="Test principal access.")
        spec = MCPToolGovernance(
            self.store, client_factory=FakeRemoteClient
        ).approved_tool_spec(discovered[0].id)
        self.assertEqual(spec.handler(_vmt_principal="analyst", query="policy")[0]["text"], "lookup:policy")
        self.store.revoke_tool(discovered[0].id, actor="admin", reason="Access withdrawn.")
        self.assertEqual(self.store.permissions_for_principal("analyst"), set())
        with self.assertRaises(PermissionError):
            spec.handler(_vmt_principal="analyst", query="policy")

    def test_principal_grants_are_removed_when_tool_is_revoked(self):
        self.register_approved_server()
        tool = self.store.record_discovery(
            "research", [{"name": "lookup", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}}}],
            actor="admin",
        )[0]
        self.store.approve_tool(tool.id, actor="admin", reason="Reviewed.")
        self.store.grant_tool(
            tool.id, principal="analyst", actor="admin", reason="Analyst requires policy lookup.",
        )
        granted = self.store.permissions_for_principal("analyst")
        spec = MCPToolGovernance(self.store, client_factory=FakeRemoteClient).approved_tool_spec(tool.id)
        self.assertEqual(granted, set(spec.permissions))
        self.assertEqual(spec.handler(_vmt_principal="analyst", query="policy")[0]["text"], "lookup:policy")
        self.store.revoke_tool_grant(
            tool.id, principal="analyst", actor="admin", reason="Role changed.",
        )
        self.assertNotIn(f"mcp:tool:{tool.id}", self.store.permissions_for_principal("analyst"))
        with self.assertRaises(PermissionError):
            spec.handler(_vmt_principal="analyst")

    def test_disabling_server_disables_its_tools(self):
        self.register_approved_server()
        tool = self.store.record_discovery(
            "research", [{"name": "lookup", "inputSchema": {"type": "object", "properties": {}}}],
            actor="admin",
        )[0]
        self.store.approve_tool(tool.id, actor="admin", reason="Reviewed.")
        self.store.disable_server("research", actor="admin", reason="Server compromise.")
        self.assertEqual(self.store.get_server("research").status, "disabled")
        self.assertEqual(self.store.list_tools()[0].status, "disabled")


    def test_schema_validator_rejects_unsafe_nested_and_array_keywords(self):
        self.register_approved_server()
        invalid_schemas = [
            {"type": "object", "additionalProperties": True, "properties": {}},
            {"type": "object", "properties": {"payload": {
                "type": "object", "properties": {"value": {"type": "string", "pattern": ".*"}}
            }}},
            {"type": "object", "properties": {"items": {
                "type": "array", "items": {"type": "string", "pattern": ".*"}
            }}},
            {"type": "object", "properties": {"items": {
                "type": "array", "items": {"type": "integer"}, "maxItems": -1
            }}},
            {"type": "object", "properties": {"count": {
                "type": "integer", "minimum": 10, "maximum": 1
            }}},
            {"type": "object", "properties": {"name": {
                "type": "string", "minLength": 5, "maxLength": 2
            }}},
            {"type": "object", "properties": {"choice": {
                "type": "string", "enum": []
            }}},
        ]
        for schema in invalid_schemas:
            with self.subTest(schema=schema):
                with self.assertRaises(ValueError):
                    self.store.record_discovery(
                        "research", [{"name": "invalid", "inputSchema": schema}], actor="admin"
                    )

    def test_nested_object_and_primitive_array_schema_are_normalized(self):
        self.register_approved_server()
        schema = {"type": "object", "properties": {
            "filter": {"type": "object", "properties": {
                "status": {"type": "string", "enum": ["open", "closed"]}
            }, "required": ["status"], "additionalProperties": False},
            "ids": {"type": "array", "items": {
                "type": "integer", "minimum": 1, "maximum": 10
            }, "maxItems": 3},
        }, "required": ["filter"]}
        tool = self.store.record_discovery(
            "research", [{"name": "lookup", "inputSchema": schema}], actor="admin"
        )[0]
        self.assertEqual(tool.status, "pending")
        validate_arguments(tool.input_schema, {"filter": {"status": "open"}, "ids": [1, 5]})
        for arguments in (
            {"filter": {"status": "other"}},
            {"filter": {"status": "open", "extra": True}},
            {"filter": {"status": "open"}, "ids": [1, 11]},
            {"filter": {"status": "open"}, "ids": [1, 2, 3, 4]},
            {"filter": {"status": "open"}, "ids": [True]},
        ):
            with self.subTest(arguments=arguments):
                with self.assertRaises(ValueError):
                    validate_arguments(tool.input_schema, arguments)

    def test_concurrent_grants_and_revocations_are_consistent(self):
        self.register_approved_server()
        tool = self.store.record_discovery(
            "research", [{"name": "lookup", "inputSchema": {"type": "object", "properties": {}}}],
            actor="admin",
        )[0]
        self.store.approve_tool(tool.id, actor="admin", reason="Reviewed.")
        principals = [f"analyst-{index}" for index in range(12)]

        def grant(principal):
            self.store.grant_tool(tool.id, principal=principal, actor="admin", reason="Concurrent grant test.")

        with ThreadPoolExecutor(max_workers=12) as pool:
            list(pool.map(grant, principals))
        for principal in principals:
            self.assertIn(f"mcp:tool:{tool.id}", self.store.permissions_for_principal(principal))

        def revoke(principal):
            self.store.revoke_tool_grant(tool.id, principal=principal, actor="admin", reason="Concurrent revoke test.")

        with ThreadPoolExecutor(max_workers=12) as pool:
            list(pool.map(revoke, principals))
        for principal in principals:
            self.assertEqual(self.store.permissions_for_principal(principal), set())

    def test_old_tool_spec_cannot_dispatch_after_server_disablement(self):
        self.register_approved_server()
        tool = self.store.record_discovery(
            "research", [{"name": "lookup", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}}}],
            actor="admin",
        )[0]
        self.store.approve_tool(tool.id, actor="admin", reason="Reviewed.")
        spec = MCPToolGovernance(self.store, client_factory=FakeRemoteClient).approved_tool_spec(tool.id)
        self.store.disable_server("research", actor="admin", reason="Server disabled for security review.")
        with self.assertRaises(PermissionError):
            spec.handler(_vmt_principal="analyst", query="must not dispatch")

    def test_remote_client_rejects_lookalike_loopback_hosts_and_embedded_credentials(self):
        for endpoint in (
            "http://localhost.attacker.example/mcp",
            "http://127.0.0.1.attacker.example/mcp",
            "http://user:pass@localhost/mcp",
            "https://approved.example.org/mcp#fragment",
        ):
            with self.subTest(endpoint=endpoint):
                with self.assertRaises(ValueError):
                    MCPRemoteClient(endpoint)

    def test_remote_client_disables_redirects_for_authenticated_and_anonymous_http(self):
        import sys
        from types import ModuleType
        from unittest.mock import patch

        captured = []

        class FakeHttpClient:
            def __init__(self, **kwargs):
                captured.append(kwargs)
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False

        class FakeMCPClient:
            def __init__(self, transport):
                self.transport = transport
            async def __aenter__(self):
                return self
            async def __aexit__(self, *args):
                return False

        httpx = ModuleType("httpx2")
        httpx.AsyncClient = FakeHttpClient
        httpx.Timeout = lambda *args, **kwargs: ("timeout", args, kwargs)
        mcp = ModuleType("mcp")
        mcp.Client = FakeMCPClient
        mcp_client = ModuleType("mcp.client")
        streamable = ModuleType("mcp.client.streamable_http")
        streamable.streamable_http_client = lambda url, http_client: ("transport", url, http_client)
        modules = {
            "httpx2": httpx, "mcp": mcp, "mcp.client": mcp_client,
            "mcp.client.streamable_http": streamable,
        }

        async def exercise(token):
            async with MCPRemoteClient("https://approved.example.org/mcp", bearer_token=token):
                pass

        with patch.dict(sys.modules, modules):
            asyncio.run(exercise("secret-token"))
            asyncio.run(exercise(None))
        self.assertEqual(len(captured), 2)
        self.assertFalse(captured[0]["follow_redirects"])
        self.assertFalse(captured[1]["follow_redirects"])
        self.assertEqual(captured[0]["headers"], {"Authorization": "Bearer secret-token"})
        self.assertEqual(captured[1]["headers"], {})


    def test_revocation_waits_for_in_flight_call_and_blocks_next_dispatch(self):
        self.register_approved_server()
        tool = self.store.record_discovery(
            "research", [{"name": "lookup", "inputSchema": {"type": "object", "properties": {}}}],
            actor="admin",
        )[0]
        self.store.approve_tool(tool.id, actor="admin", reason="Reviewed.")
        self.store.grant_tool(tool.id, principal="analyst", actor="admin", reason="Concurrent execution test.")
        entered, release = Event(), Event()

        class BlockingClient(FakeRemoteClient):
            async def call_tool(self, name, arguments):
                entered.set()
                await asyncio.to_thread(release.wait, 5)
                return SimpleNamespace(is_error=False, content=[])

        spec = MCPToolGovernance(self.store, client_factory=BlockingClient).approved_tool_spec(tool.id)
        with ThreadPoolExecutor(max_workers=2) as pool:
            running = pool.submit(spec.handler, _vmt_principal="analyst")
            self.assertTrue(entered.wait(2), "remote call did not start")
            revoking = pool.submit(
                self.store.revoke_tool_grant, tool.id, principal="analyst",
                actor="admin", reason="Concurrent grant revocation."
            )
            self.assertFalse(revoking.done(), "revocation must wait for the active dispatch to drain")
            release.set()
            running.result(timeout=3)
            revoking.result(timeout=3)

        with self.assertRaises(PermissionError):
            spec.handler(_vmt_principal="analyst")


    def test_tool_executor_injects_principal_and_live_grant_is_enforced(self):
        self.register_approved_server()
        tool = self.store.record_discovery(
            "research", [{"name": "lookup", "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}}}],
            actor="admin",
        )[0]
        self.store.approve_tool(tool.id, actor="admin", reason="Reviewed.")
        self.store.grant_tool(tool.id, principal="analyst", actor="admin", reason="Analyst access.")
        host = ToolRegistry()
        spec = MCPToolGovernance(self.store, client_factory=FakeRemoteClient).approved_tool_spec(tool.id)
        host.register(spec)
        audit = ToolAuditLog(Path(self.temp.name) / "tool-audit.sqlite3")
        executor = ToolExecutor(host, audit)
        self.assertIn("lookup:", executor.execute(
            spec.name, {"query": "policy"}, principal="analyst", request_id="grant-check",
            permissions=self.store.permissions_for_principal("analyst"),
        ))
        self.store.revoke_tool_grant(
            tool.id, principal="analyst", actor="admin", reason="Access removed."
        )
        with self.assertRaises(PermissionError):
            executor.execute(
                spec.name, {"query": "policy"}, principal="analyst", request_id="stale-permissions",
                permissions={f"mcp:server:research", f"mcp:tool:{tool.id}"},
            )


    def test_connection_test_persists_health_and_capability_counts(self):
        self.register_approved_server()
        result = self.store.test_connection("research", client_factory=FakeRemoteClient)
        self.assertEqual(result["connection_status"], "online")
        self.assertEqual(result["tools_available"], 1)
        self.assertIsNotNone(result["last_checked_at"])
        server = self.store.get_server("research")
        self.assertEqual(server.connection_status, "online")
        self.assertIsNone(server.last_error)

    def test_discovery_and_schema_version_history_are_persisted(self):
        self.register_approved_server()
        first = self.store.record_discovery("research", [{
            "name": "lookup", "description": "Version one",
            "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}},
        }], actor="scanner")[0]
        self.store.record_discovery("research", [{
            "name": "lookup", "description": "Version two",
            "inputSchema": {"type": "object", "properties": {"query": {"type": "string", "maxLength": 100}}},
        }], actor="scanner")
        versions = self.store.schema_versions(first.id)
        self.assertEqual([item["version"] for item in versions], [2, 1])
        self.assertEqual(versions[0]["description"], "Version two")
        history = self.store.discovery_history("research")
        self.assertEqual(len(history), 2)
        self.assertTrue(all(item["status"] == "success" for item in history))
        self.assertEqual(history[0]["tools_seen"], 1)

    def test_failed_discovery_is_recorded_without_losing_diagnostic(self):
        self.register_approved_server()

        class BrokenClient(FakeRemoteClient):
            async def discover(self):
                raise TimeoutError("remote endpoint timed out")

        with self.assertRaises(TimeoutError):
            self.store.discover_server("research", actor="scanner", client_factory=BrokenClient)
        history = self.store.discovery_history("research")
        self.assertEqual(history[0]["status"], "failed")
        self.assertIn("TimeoutError", history[0]["error"])
        self.assertIn("timed out", self.store.get_server("research").last_error)

    def test_approval_queue_and_principal_grant_directory(self):
        self.register_approved_server()
        tool = self.store.record_discovery(
            "research", [{"name": "lookup", "inputSchema": {"type": "object", "properties": {}}}],
            actor="scanner",
        )[0]
        queue = self.store.approval_queue()
        self.assertEqual(queue["servers"], [])
        self.assertEqual(queue["tools"][0]["id"], tool.id)
        self.store.approve_tool(tool.id, actor="admin", reason="Approved for analysts.")
        self.store.grant_tool(tool.id, principal="analyst", actor="admin", reason="Role grant.")
        self.assertEqual(self.store.principals()[0]["principal"], "analyst")
        self.assertEqual(self.store.principal_grants("analyst")[0]["tool_id"], tool.id)
        self.assertIn(f"mcp:tool:{tool.id}", self.store.permissions_for_principal("analyst"))


if __name__ == "__main__":
    unittest.main()


class MCPStrictEgressTests(MCPGovernanceTests):
    def test_strict_egress_rejects_private_dns_answers(self):
        from unittest.mock import patch
        import os
        with patch.dict(os.environ, {"VMT_MCP_EGRESS_ENFORCE_DNS": "1"}):
            registry = MCPServerRegistry(
                Path(self.temp.name) / "strict-egress.sqlite3",
                allowed_hosts={"approved.example.org"},
            )
            private_answer = [(None, None, None, None, ("10.20.0.5", 443))]
            with patch("vmt_intelligence.mcp_governance.socket.getaddrinfo", return_value=private_answer):
                with self.assertRaises(PermissionError):
                    registry.check_egress("https://approved.example.org/mcp")

    def test_strict_egress_accepts_public_dns_answers(self):
        from unittest.mock import patch
        import os
        with patch.dict(os.environ, {"VMT_MCP_EGRESS_ENFORCE_DNS": "1"}):
            registry = MCPServerRegistry(
                Path(self.temp.name) / "strict-egress-public.sqlite3",
                allowed_hosts={"approved.example.org"},
            )
            public_answer = [(None, None, None, None, ("93.184.216.34", 443))]
            with patch("vmt_intelligence.mcp_governance.socket.getaddrinfo", return_value=public_answer):
                registry.check_egress("https://approved.example.org/mcp")


class MCPClientEgressProxyTests(unittest.TestCase):
    def test_required_proxy_fails_closed_when_missing(self):
        from unittest.mock import patch
        import os
        with patch.dict(os.environ, {"VMT_MCP_EGRESS_REQUIRE_PROXY": "1"}, clear=True):
            with self.assertRaises(PermissionError):
                MCPRemoteClient("https://approved.example.org/mcp")

    def test_https_proxy_is_selected_when_configured(self):
        from unittest.mock import patch
        import os
        with patch.dict(os.environ, {
            "VMT_MCP_EGRESS_REQUIRE_PROXY": "1",
            "VMT_MCP_EGRESS_PROXY": "https://egress.example.org:8443",
        }, clear=True):
            client = MCPRemoteClient("https://approved.example.org/mcp")
        self.assertEqual(client.egress_proxy, "https://egress.example.org:8443")


class MCPInvocationTelemetryTests(MCPGovernanceTests):
    def test_invocations_record_success_and_blocked_attempts_without_arguments(self):
        self.register_approved_server()
        tool = self.store.record_discovery(
            "research", [{"name": "lookup", "inputSchema": {
                "type": "object", "properties": {"query": {"type": "string"}},
                "required": ["query"],
            }}], actor="scanner",
        )[0]
        self.store.approve_tool(tool.id, actor="admin", reason="Reviewed.")
        self.store.grant_tool(tool.id, principal="analyst", actor="admin", reason="Read access.")
        alerts = []
        spec = MCPToolGovernance(
            self.store, client_factory=FakeRemoteClient,
            on_invocation_failure=alerts.append,
        ).approved_tool_spec(tool.id)
        spec.handler(_vmt_principal="analyst", query="confidential query")
        self.store.revoke_tool_grant(
            tool.id, principal="analyst", actor="admin", reason="Access removed.",
        )
        with self.assertRaises(PermissionError):
            spec.handler(_vmt_principal="analyst", query="confidential query")
        metrics = self.store.invocation_metrics()
        self.assertEqual(metrics["total"], 2)
        self.assertEqual(metrics["success"], 1)
        self.assertEqual(metrics["blocked"], 1)
        self.assertEqual(alerts[0]["outcome"], "blocked")
        self.assertNotIn("confidential query", repr(metrics))
        self.assertNotIn("confidential query", repr(alerts))
