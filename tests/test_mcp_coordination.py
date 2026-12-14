import sqlite3
import threading
import time

import pytest

from vmt_intelligence.mcp_coordination import SQLiteExecutionLease


def test_separate_lease_instances_exclude_same_resource(tmp_path):
    database = tmp_path / "registry.sqlite3"
    first = SQLiteExecutionLease(database, wait_seconds=0.15, poll_seconds=0.01)
    second = SQLiteExecutionLease(database, wait_seconds=0.05, poll_seconds=0.01)
    with first.hold("tool:research"):
        with pytest.raises(TimeoutError):
            with second.hold("tool:research"):
                pass
    with second.hold("tool:research"):
        pass


def test_lease_is_recovered_after_expiry(tmp_path):
    database = tmp_path / "registry.sqlite3"
    lease = SQLiteExecutionLease(database, wait_seconds=0.1)
    with sqlite3.connect(database) as db:
        db.execute(
            "INSERT INTO mcp_execution_leases(resource,owner,expires_at,acquired_at) VALUES(?,?,?,?)",
            ("tool:stale", "dead-worker", time.time() - 1, time.time() - 10),
        )
    with lease.hold("tool:stale"):
        with sqlite3.connect(database) as db:
            owner = db.execute(
                "SELECT owner FROM mcp_execution_leases WHERE resource='tool:stale'"
            ).fetchone()[0]
        assert owner != "dead-worker"


def test_release_only_removes_current_owners_lease(tmp_path):
    database = tmp_path / "registry.sqlite3"
    lease = SQLiteExecutionLease(database)
    with lease.hold("tool:ownership"):
        with sqlite3.connect(database) as db:
            db.execute(
                "UPDATE mcp_execution_leases SET owner='replacement-owner' WHERE resource='tool:ownership'"
            )
    with sqlite3.connect(database) as db:
        owner = db.execute(
            "SELECT owner FROM mcp_execution_leases WHERE resource='tool:ownership'"
        ).fetchone()[0]
    assert owner == "replacement-owner"


def test_different_resources_can_be_leased_concurrently(tmp_path):
    database = tmp_path / "registry.sqlite3"
    first = SQLiteExecutionLease(database)
    second = SQLiteExecutionLease(database)
    entered = []

    def acquire(lease, name):
        with lease.hold(name):
            entered.append(name)

    threads = [
        threading.Thread(target=acquire, args=(first, "tool:a")),
        threading.Thread(target=acquire, args=(second, "tool:b")),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=2)
    assert sorted(entered) == ["tool:a", "tool:b"]
