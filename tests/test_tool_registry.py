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


class BuiltinToolTests(unittest.TestCase):
    def test_calculator_accepts_arithmetic_and_rejects_code(self):
        from vmt_intelligence.tools.builtin import calculate
        self.assertEqual(calculate("(12 + 8) * 2")["result"], 40)
        with self.assertRaises(ValueError):
            calculate("__import__('os').system('id')")
        with self.assertRaises(ValueError):
            calculate("2 ** 100")

    def test_unit_conversion_and_dimension_validation(self):
        from vmt_intelligence.tools.builtin import convert_units
        self.assertAlmostEqual(convert_units(100, "km", "m")["result"], 100000)
        self.assertAlmostEqual(convert_units(32, "f", "c")["result"], 0)
        with self.assertRaises(ValueError):
            convert_units(1, "km", "kg")

    def test_weather_uses_fixed_provider_hosts_and_normalizes_result(self):
        from unittest.mock import patch
        from vmt_intelligence.tools.builtin import get_weather
        responses = [
            {"results": [{"name": "Johannesburg", "country": "South Africa",
                          "latitude": -26.2, "longitude": 28.0, "timezone": "Africa/Johannesburg"}]},
            {"current": {"temperature_2m": 22}, "current_units": {"temperature_2m": "°C"}},
        ]
        with patch("vmt_intelligence.tools.builtin._get_json", side_effect=responses) as mocked:
            result = get_weather("Johannesburg")
        self.assertEqual(result["current"]["temperature_2m"], 22)
        self.assertTrue(mocked.call_args_list[0].args[0].startswith(
            "https://geocoding-api.open-meteo.com/"))
        self.assertTrue(mocked.call_args_list[1].args[0].startswith(
            "https://api.open-meteo.com/"))


class ExternalToolPolicyTests(unittest.TestCase):
    def test_external_read_tool_requires_explicit_network_permission(self):
        registry = ToolRegistry()
        registry.register(ToolSpec(
            name="weather", description="Fetch weather", handler=lambda: {"temp": 20},
            parameters={"type": "object", "properties": {}, "additionalProperties": False},
            risk="external", permissions=("network:read",),
        ))
        with tempfile.TemporaryDirectory() as folder:
            executor = ToolExecutor(registry, ToolAuditLog(Path(folder) / "audit.sqlite3"))
            with self.assertRaises(PermissionError):
                executor.execute("weather", {}, principal="alice", request_id="no-network")
            self.assertEqual(executor.execute("weather", {}, principal="alice",
                                              request_id="network", permissions={"network:read"}),
                             '{"temp": 20}')


class ProviderHardeningTests(unittest.TestCase):
    def test_provider_url_allowlist_requires_https_and_rejects_untrusted_hosts(self):
        from vmt_intelligence.tools.builtin import _validate_provider_url
        _validate_provider_url("https://api.open-meteo.com/v1/forecast")
        for url in ("http://api.open-meteo.com/v1/forecast",
                    "https://example.com/data",
                    "https://api.open-meteo.com.evil.test/data",
                    "https://user:pass@api.open-meteo.com/data"):
            with self.assertRaises(ValueError):
                _validate_provider_url(url)

    def test_fx_and_news_tools_validate_inputs_and_normalize_provider_data(self):
        from unittest.mock import patch
        from vmt_intelligence.tools.builtin import get_exchange_rate, search_news
        with patch("vmt_intelligence.tools.builtin._get_json", return_value={
            "amount": 1, "base": "USD", "date": "2026-12-11", "rates": {"ZAR": 16.5}
        }):
            result = get_exchange_rate("usd", "zar")
        self.assertEqual(result["rate"], 16.5)
        self.assertEqual(result["date"], "2026-12-11")
        with patch.dict("os.environ", {"BRAVE_SEARCH_API_KEY": "test-key"}), patch(
            "vmt_intelligence.tools.builtin._get_json", return_value={
                "results": [{"title": "Headline", "url": "https://example.org/story",
                             "description": "Summary", "page_age": "2 hours ago"}]
            }):
            news = search_news("South Africa", freshness="pd")
        self.assertEqual(news["results"][0]["published_at"], "2 hours ago")
        self.assertTrue(news["retrieved_at"])
        with patch.dict("os.environ", {"BRAVE_SEARCH_API_KEY": "test-key"}), self.assertRaises(ValueError):
            search_news("x", freshness="forever")
