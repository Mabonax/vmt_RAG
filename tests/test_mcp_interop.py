"""Opt-in interoperability test against a real external MCP server.

Set VMT_MCP_INTEROP_URL and optionally VMT_MCP_INTEROP_TOKEN to enable.
The CI suite skips this test unless an institution supplies a test endpoint.
"""
import asyncio
import os
import json
import unittest

from vmt_intelligence.mcp_client import MCPRemoteClient


@unittest.skipUnless(os.getenv("VMT_MCP_INTEROP_URL"), "No external MCP interoperability endpoint configured.")
class ExternalMCPInteroperabilityTests(unittest.TestCase):
    def test_streamable_http_initialization_and_discovery(self):
        async def exercise():
            async with MCPRemoteClient(
                os.environ["VMT_MCP_INTEROP_URL"],
                bearer_token=os.getenv("VMT_MCP_INTEROP_TOKEN"),
            ) as client:
                discovered = await client.discover()
                self.assertIn("tools", discovered)
                self.assertIn("resources", discovered)
                self.assertIn("prompts", discovered)
                self.assertIsInstance(discovered["tools"], list)
                self.assertLessEqual(len(discovered["tools"]), 200)
                tool_name = os.getenv("VMT_MCP_INTEROP_TOOL")
                if tool_name:
                    arguments = json.loads(os.getenv("VMT_MCP_INTEROP_TOOL_ARGS", "{}"))
                    result = await client.call_tool(tool_name, arguments)
                    self.assertFalse(getattr(result, "is_error", False))
                return discovered

        discovered = asyncio.run(exercise())
        self.assertIsNotNone(discovered)
