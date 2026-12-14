"""Cross-process execution leases backed by the MCP registry SQLite database.

This backend coordinates workers sharing one local SQLite database on the same
host. It is not a multi-host lock service; use PostgreSQL advisory locks or a
dedicated distributed coordination service before spanning hosts.
"""
from __future__ import annotations

from contextlib import contextmanager
import sqlite3
import time
from pathlib import Path
from uuid import uuid4


class SQLiteExecutionLease:
    def __init__(self, database: str | Path, *, lease_seconds: float = 90.0,
                 wait_seconds: float = 45.0, poll_seconds: float = 0.05):
        if lease_seconds < 35 or wait_seconds <= 0 or poll_seconds <= 0:
            raise ValueError("Invalid execution lease timing configuration.")
        self.database = str(database)
        self.lease_seconds = float(lease_seconds)
        self.wait_seconds = float(wait_seconds)
        self.poll_seconds = float(poll_seconds)
        with self._connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS mcp_execution_leases (
                    resource TEXT PRIMARY KEY,
                    owner TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    acquired_at REAL NOT NULL
                )
            """)
            db.execute("CREATE INDEX IF NOT EXISTS mcp_execution_leases_expiry_idx ON mcp_execution_leases(expires_at)")

    def _connect(self):
        db = sqlite3.connect(self.database, timeout=30, isolation_level=None)
        db.execute("PRAGMA busy_timeout=30000")
        return db

    def _try_acquire(self, resource: str, owner: str) -> bool:
        now = time.time()
        db = self._connect()
        try:
            db.execute("BEGIN IMMEDIATE")
            cursor = db.execute(
                """INSERT INTO mcp_execution_leases(resource,owner,expires_at,acquired_at)
                   VALUES(?,?,?,?)
                   ON CONFLICT(resource) DO UPDATE SET
                     owner=excluded.owner, expires_at=excluded.expires_at,
                     acquired_at=excluded.acquired_at
                   WHERE mcp_execution_leases.expires_at <= ?""",
                (resource, owner, now + self.lease_seconds, now, now),
            )
            acquired = cursor.rowcount == 1
            db.commit()
            return acquired
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _release(self, resource: str, owner: str) -> None:
        db = self._connect()
        try:
            db.execute("DELETE FROM mcp_execution_leases WHERE resource=? AND owner=?",
                       (resource, owner))
        finally:
            db.close()

    @contextmanager
    def hold(self, resource: str):
        if not isinstance(resource, str) or not resource or len(resource) > 200:
            raise ValueError("Execution lease resource must be 1 to 200 characters.")
        owner = uuid4().hex
        deadline = time.monotonic() + self.wait_seconds
        while not self._try_acquire(resource, owner):
            if time.monotonic() >= deadline:
                raise TimeoutError("Timed out waiting for the MCP execution lease.")
            time.sleep(min(self.poll_seconds, max(0.0, deadline - time.monotonic())))
        try:
            yield
        finally:
            self._release(resource, owner)
