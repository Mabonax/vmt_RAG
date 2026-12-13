import tempfile
import unittest
from pathlib import Path

from vmt_intelligence.tools.registry import (
    ToolAuditLog, ToolExecutor, ToolRegistry, ToolSpec, validate_arguments,
)


class ToolRegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = ToolRegistry()
        self.registry.register(ToolSpec(
            name="lookup", description="Read a value", handler=lambda key: {"key": key},
            parameters={"type": "object", "properties": {
                "key": {"type": "string", "minLength": 1, "maxLength": 12}},
                "required": ["key"], "additionalProperties": False},
            permissions=("lookup:read",),
        ))

    def test_nested_schema_validation_rejects_unknown_and_bad_values(self):
        spec = self.registry.get("lookup")
        with self.assertRaises(ValueError):
            validate_arguments(spec.parameters, {"key": "valid", "extra": True})
        with self.assertRaises(ValueError):
            validate_arguments(spec.parameters, {"key": ""})
        with self.assertRaises(ValueError):
            validate_arguments(spec.parameters, {"key": 4})

    def test_executor_enforces_permissions_and_records_metadata(self):
        with tempfile.TemporaryDirectory() as folder:
            audit = ToolAuditLog(Path(folder) / "audit.sqlite3")
            executor = ToolExecutor(self.registry, audit)
            with self.assertRaises(PermissionError):
                executor.execute("lookup", {"key": "x"}, principal="alice",
                                 request_id="req-1", permissions=set())
            result = executor.execute("lookup", {"key": "x"}, principal="alice",
                                      request_id="req-2", permissions={"lookup:read"})
            self.assertEqual(result, '{"key": "x"}')
            import sqlite3
            with sqlite3.connect(audit.path) as db:
                rows = db.execute("SELECT request_id, principal, tool_name, status FROM tool_audit ORDER BY id").fetchall()
            self.assertEqual(rows[0], ("req-1", "alice", "lookup", "denied"))
            self.assertEqual(rows[1], ("req-2", "alice", "lookup", "ok"))

    def test_non_read_tool_requires_explicit_approval(self):
        registry = ToolRegistry()
        registry.register(ToolSpec(
            name="change_setting", description="Write a setting", handler=lambda: "done",
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk="write",
        ))
        with tempfile.TemporaryDirectory() as folder:
            executor = ToolExecutor(registry, ToolAuditLog(Path(folder) / "audit.sqlite3"))
            with self.assertRaises(PermissionError):
                executor.execute("change_setting", {}, principal="admin", request_id="req")
