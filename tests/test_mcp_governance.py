import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from vmt_intelligence.mcp_governance import MCPServerRegistry, MCPToolGovernance
from vmt_intelligence.tools.registry import ToolRegistry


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
        spec = MCPToolGovernance(
            self.store, client_factory=FakeRemoteClient
        ).approved_tool_spec(discovered[0].id)
        self.assertEqual(spec.handler(query="policy")[0]["text"], "lookup:policy")
        self.store.revoke_tool(discovered[0].id, actor="admin", reason="Access withdrawn.")
        with self.assertRaises(PermissionError):
            spec.handler(query="policy")

    def test_principal_grants_are_removed_when_tool_is_revoked(self):
        self.register_approved_server()
        tool = self.store.record_discovery(
            "research", [{"name": "lookup", "inputSchema": {"type": "object", "properties": {}}}],
            actor="admin",
        )[0]
        self.store.approve_tool(tool.id, actor="admin", reason="Reviewed.")
        self.store.grant_tool(
            tool.id, principal="analyst", actor="admin", reason="Analyst requires policy lookup.",
        )
        granted = self.store.permissions_for_principal("analyst")
        spec = MCPToolGovernance(self.store).approved_tool_spec(tool.id)
        self.assertEqual(granted, set(spec.permissions))
        self.store.revoke_tool_grant(
            tool.id, principal="analyst", actor="admin", reason="Role changed.",
        )
        self.assertNotIn(f"mcp:tool:{tool.id}", self.store.permissions_for_principal("analyst"))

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


if __name__ == "__main__":
    unittest.main()
