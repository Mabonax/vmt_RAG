import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
from pathlib import Path

from vmt_intelligence.mcp_coordination import SQLiteExecutionLease
from vmt_intelligence.mcp_governance import MCPServerRegistry


class SQLiteExecutionLeaseTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Path(self.temp_dir.name) / "registry.sqlite3"

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_separate_lease_instances_exclude_same_resource(self):
        first = SQLiteExecutionLease(self.database, wait_seconds=0.15, poll_seconds=0.01)
        second = SQLiteExecutionLease(self.database, wait_seconds=0.05, poll_seconds=0.01)
        with first.hold("tool:research"):
            with self.assertRaises(TimeoutError):
                with second.hold("tool:research"):
                    pass
        with second.hold("tool:research"):
            pass

    def test_lease_is_recovered_after_expiry(self):
        lease = SQLiteExecutionLease(self.database, wait_seconds=0.1)
        with sqlite3.connect(self.database) as db:
            db.execute(
                "INSERT INTO mcp_execution_leases(resource,owner,expires_at,acquired_at) VALUES(?,?,?,?)",
                ("tool:stale", "dead-worker", time.time() - 1, time.time() - 10),
            )
        with lease.hold("tool:stale"):
            with sqlite3.connect(self.database) as db:
                owner = db.execute(
                    "SELECT owner FROM mcp_execution_leases WHERE resource='tool:stale'"
                ).fetchone()[0]
            self.assertNotEqual(owner, "dead-worker")

    def test_release_only_removes_current_owners_lease(self):
        lease = SQLiteExecutionLease(self.database)
        with lease.hold("tool:ownership"):
            with sqlite3.connect(self.database) as db:
                db.execute(
                    "UPDATE mcp_execution_leases SET owner='replacement-owner' WHERE resource='tool:ownership'"
                )
        with sqlite3.connect(self.database) as db:
            owner = db.execute(
                "SELECT owner FROM mcp_execution_leases WHERE resource='tool:ownership'"
            ).fetchone()[0]
        self.assertEqual(owner, "replacement-owner")


    def test_registry_execution_lock_coordinates_separate_workers(self):
        with patch.dict("os.environ", {"VMT_MCP_LEASE_WAIT_SECONDS": "0.05"}):
            first = MCPServerRegistry(self.database)
            second = MCPServerRegistry(self.database)
        with first.execution_lock("server:tool"):
            with self.assertRaises(TimeoutError):
                with second.execution_lock("server:tool"):
                    pass
        with second.execution_lock("server:tool"):
            pass

    def test_different_resources_can_be_leased_concurrently(self):
        first = SQLiteExecutionLease(self.database)
        second = SQLiteExecutionLease(self.database)
        entered = []
        errors = []

        def acquire(lease, name):
            try:
                with lease.hold(name):
                    entered.append(name)
            except Exception as exc:
                errors.append(exc)

        threads = [
            threading.Thread(target=acquire, args=(first, "tool:a")),
            threading.Thread(target=acquire, args=(second, "tool:b")),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=2)
        self.assertFalse(any(thread.is_alive() for thread in threads))
        self.assertEqual(errors, [])
        self.assertEqual(sorted(entered), ["tool:a", "tool:b"])


if __name__ == "__main__":
    unittest.main()
