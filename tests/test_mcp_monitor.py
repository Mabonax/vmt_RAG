import unittest
from types import SimpleNamespace

from vmt_intelligence.mcp_monitor import run_once


class FakeRegistry:
    def __init__(self):
        self.servers = [
            SimpleNamespace(id="online", status="approved"),
            SimpleNamespace(id="offline", status="approved"),
            SimpleNamespace(id="pending", status="pending"),
        ]

    def list_servers(self):
        return self.servers

    def test_connection(self, server_id, credential_resolver=None):
        status = "online" if server_id == "online" else "offline"
        return {
            "connection_status": status,
            "last_checked_at": "2026-12-14T10:00:00+00:00",
            "latency_ms": 12 if status == "online" else None,
            "error_type": None if status == "online" else "TimeoutError",
            "error": "sensitive remote diagnostic that must not be forwarded",
        }


class MCPHealthMonitorTests(unittest.TestCase):
    def test_checks_approved_servers_and_sends_minimal_failure_alert(self):
        alerts = []
        results = run_once(FakeRegistry(), alert_callback=alerts.append)
        self.assertEqual([item["server_id"] for item in results], ["online", "offline"])
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0]["server_id"], "offline")
        self.assertEqual(alerts[0]["error_type"], "TimeoutError")
        self.assertNotIn("sensitive remote diagnostic", repr(alerts))

    def test_alert_delivery_failure_does_not_abort_other_checks(self):
        calls = []

        def broken_alert(_event):
            raise RuntimeError("webhook unavailable")

        results = run_once(FakeRegistry(), alert_callback=broken_alert)
        self.assertEqual(len(results), 2)


if __name__ == "__main__":
    unittest.main()
