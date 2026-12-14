import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vmt_intelligence.mcp_governance import MCPServerCircuitOpen, MCPServerRegistry


class MCPCircuitBreakerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / "registry.sqlite3"
        with patch.dict("os.environ", {
            "VMT_MCP_CIRCUIT_FAILURE_THRESHOLD": "2",
            "VMT_MCP_CIRCUIT_COOLDOWN_SECONDS": "10",
        }):
            self.registry = MCPServerRegistry(self.database)
            self.second_worker = MCPServerRegistry(self.database)

    def test_circuit_opens_after_threshold_and_blocks_until_cooldown(self):
        with patch("vmt_intelligence.mcp_governance.time.time", return_value=100.0):
            self.assertIsNone(self.registry.begin_server_call("research"))
            self.registry.finish_server_call("research", success=False, error_type="TimeoutError")
            self.assertIsNone(self.registry.begin_server_call("research"))
            self.registry.finish_server_call("research", success=False, error_type="TimeoutError")
            self.assertEqual(self.registry.circuit_status("research")["state"], "open")
            with self.assertRaises(MCPServerCircuitOpen):
                self.second_worker.begin_server_call("research")

        with patch("vmt_intelligence.mcp_governance.time.time", return_value=109.0):
            with self.assertRaises(MCPServerCircuitOpen):
                self.second_worker.begin_server_call("research")

    def test_only_one_worker_can_claim_half_open_probe(self):
        with patch("vmt_intelligence.mcp_governance.time.time", return_value=100.0):
            self.registry.begin_server_call("research")
            self.registry.finish_server_call("research", success=False, error_type="TimeoutError")
            self.registry.begin_server_call("research")
            self.registry.finish_server_call("research", success=False, error_type="TimeoutError")
        with patch("vmt_intelligence.mcp_governance.time.time", return_value=111.0):
            owner = self.registry.begin_server_call("research")
            self.assertTrue(owner)
            with self.assertRaises(MCPServerCircuitOpen):
                self.second_worker.begin_server_call("research")
            self.registry.finish_server_call("research", success=True, probe_owner=owner)
        self.assertEqual(self.second_worker.circuit_status("research")["state"], "closed")
        self.assertEqual(self.second_worker.circuit_status("research")["failure_count"], 0)

    def test_late_success_cannot_close_an_already_open_circuit(self):
        with patch("vmt_intelligence.mcp_governance.time.time", return_value=100.0):
            self.registry.begin_server_call("research")
            self.registry.begin_server_call("research")
            self.registry.finish_server_call("research", success=False, error_type="TimeoutError")
            self.registry.finish_server_call("research", success=False, error_type="TimeoutError")
            self.registry.finish_server_call("research", success=True)
        self.assertEqual(self.registry.circuit_status("research")["state"], "open")

    def test_late_failure_cannot_close_or_clear_an_open_circuit(self):
        with patch("vmt_intelligence.mcp_governance.time.time", return_value=100.0):
            self.registry.begin_server_call("research")
            self.registry.begin_server_call("research")
            self.registry.finish_server_call("research", success=False, error_type="TimeoutError")
            self.registry.finish_server_call("research", success=False, error_type="TimeoutError")
            self.registry.finish_server_call("research", success=False, error_type="ConnectionError")
        status = self.registry.circuit_status("research")
        self.assertEqual(status["state"], "open")
        self.assertEqual(status["failure_count"], 3)

    def test_failed_half_open_probe_reopens_circuit_and_persists(self):
        with patch("vmt_intelligence.mcp_governance.time.time", return_value=100.0):
            self.registry.begin_server_call("research")
            self.registry.finish_server_call("research", success=False, error_type="ConnectionError")
            self.registry.begin_server_call("research")
            self.registry.finish_server_call("research", success=False, error_type="ConnectionError")
        with patch("vmt_intelligence.mcp_governance.time.time", return_value=111.0):
            owner = self.registry.begin_server_call("research")
            self.registry.finish_server_call(
                "research", success=False, probe_owner=owner, error_type="TimeoutError"
            )
        self.assertEqual(self.second_worker.circuit_status("research")["state"], "open")
        with patch("vmt_intelligence.mcp_governance.time.time", return_value=112.0):
            with self.assertRaises(MCPServerCircuitOpen):
                self.second_worker.begin_server_call("research")


if __name__ == "__main__":
    unittest.main()
