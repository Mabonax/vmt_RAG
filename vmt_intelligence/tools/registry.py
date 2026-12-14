"""Central tool catalogue, policy enforcement and bounded execution for VMT agents."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from contextvars import copy_context
from dataclasses import dataclass
import json
import sqlite3
from pathlib import Path
from threading import BoundedSemaphore
from time import monotonic
from datetime import datetime, timezone
from typing import Any, Callable


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    handler: Callable[..., Any]
    parameters: dict
    group: str = "general"
    risk: str = "read"
    permissions: tuple[str, ...] = ()
    timeout_seconds: float = 10.0
    max_result_chars: int = 12000

    def ollama_schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": self.parameters,
        }}


class ToolRegistry:
    """Application-owned tool catalogue. Models can discover schemas, never handlers."""
    def __init__(self):
        self._tools: dict[str, ToolSpec] = {}

    def register(self, spec: ToolSpec) -> None:
        if not spec.name.isidentifier() or spec.name in self._tools:
            raise ValueError("Tool names must be unique Python identifiers.")
        if not spec.description.strip() or not callable(spec.handler):
            raise ValueError("Tools need a description and callable handler.")
        if spec.risk not in {"read", "write", "external", "execution"}:
            raise ValueError("Unsupported tool risk class.")
        if spec.timeout_seconds <= 0 or spec.max_result_chars < 100:
            raise ValueError("Tool limits must be positive and result limit at least 100.")
        if spec.parameters.get("type") != "object" or not isinstance(spec.parameters.get("properties"), dict):
            raise ValueError("Tool parameters must be an object JSON schema.")
        self._tools[spec.name] = spec

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def unregister(self, name: str) -> ToolSpec | None:
        """Remove a tool from future model discovery and execution."""
        return self._tools.pop(name, None)

    def list(self, *, groups: set[str] | None = None) -> list[ToolSpec]:
        return [tool for tool in self._tools.values() if groups is None or tool.group in groups]

    def schemas(self, *, groups: set[str] | None = None) -> list[dict]:
        return [tool.ollama_schema() for tool in self.list(groups=groups)]


def validate_arguments(schema: dict, value: Any, path: str = "arguments") -> None:
    """Validate the bounded JSON Schema subset used by registered tools."""
    if not isinstance(value, dict):
        raise ValueError("Tool arguments must be a JSON object.")
    properties = schema.get("properties", {})
    required = schema.get("required", [])
    missing = set(required) - value.keys()
    if missing:
        raise ValueError("Required tool arguments are missing.")
    if schema.get("additionalProperties", False) is False and value.keys() - properties.keys():
        raise ValueError("Tool arguments contain unknown fields.")
    for key, item in value.items():
        rule = properties.get(key)
        if rule is None:
            continue
        kind = rule.get("type")
        checks = {
            "string": lambda x: isinstance(x, str),
            "integer": lambda x: isinstance(x, int) and not isinstance(x, bool),
            "number": lambda x: isinstance(x, (int, float)) and not isinstance(x, bool),
            "boolean": lambda x: isinstance(x, bool),
            "object": lambda x: isinstance(x, dict),
            "array": lambda x: isinstance(x, list),
            "null": lambda x: x is None,
        }
        if kind in checks and not checks[kind](item):
            raise ValueError(f"Invalid value type for {key}.")
        if "enum" in rule and item not in rule["enum"]:
            raise ValueError(f"Invalid value for {key}.")
        if isinstance(item, str):
            if len(item) < rule.get("minLength", 0) or len(item) > rule.get("maxLength", 100000):
                raise ValueError(f"Invalid string length for {key}.")
        if isinstance(item, (int, float)) and not isinstance(item, bool):
            import math
            if not math.isfinite(item) or item < rule.get("minimum", float("-inf")) or item > rule.get("maximum", float("inf")):
                raise ValueError(f"Numeric value out of range for {key}.")
        if isinstance(item, dict) and kind == "object":
            validate_arguments(rule, item, f"{path}.{key}")
        if isinstance(item, list) and kind == "array":
            if len(item) > rule.get("maxItems", 100):
                raise ValueError(f"Too many items for {key}.")
            child = rule.get("items")
            if child:
                for index, element in enumerate(item):
                    child_type = child.get("type")
                    valid = {
                        "string": lambda x: isinstance(x, str),
                        "integer": lambda x: isinstance(x, int) and not isinstance(x, bool),
                        "number": lambda x: isinstance(x, (int, float)) and not isinstance(x, bool),
                        "boolean": lambda x: isinstance(x, bool),
                    }.get(child_type, lambda _x: False)(element)
                    if not valid:
                        raise ValueError(f"Invalid array item for {key}.")
                    if "enum" in child and element not in child["enum"]:
                        raise ValueError(f"Invalid array item value for {key}.")
                    if isinstance(element, str):
                        if len(element) < child.get("minLength", 0) or len(element) > child.get("maxLength", 100000):
                            raise ValueError(f"Invalid array item length for {key}.")
                    if isinstance(element, (int, float)) and not isinstance(element, bool):
                        import math
                        if not math.isfinite(element) or element < child.get("minimum", float("-inf")) or element > child.get("maximum", float("inf")):
                            raise ValueError(f"Array item out of range for {key}.")


class ToolAuditLog:
    """Append-only operational metadata; never stores raw arguments or tool output."""
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(self.path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS tool_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT NOT NULL,
                request_id TEXT NOT NULL, principal TEXT NOT NULL, tool_name TEXT NOT NULL,
                status TEXT NOT NULL, duration_ms INTEGER NOT NULL, error_type TEXT
            )""")
            db.execute("CREATE INDEX IF NOT EXISTS tool_audit_request_idx ON tool_audit(request_id)")

    def record(self, *, request_id: str, principal: str, tool_name: str,
               status: str, duration_ms: int, error_type: str | None = None) -> None:
        with sqlite3.connect(self.path, timeout=5) as db:
            db.execute("""INSERT INTO tool_audit
                (created_at, request_id, principal, tool_name, status, duration_ms, error_type)
                VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (datetime.now(timezone.utc).isoformat(), request_id, principal,
                 tool_name[:80], status, max(0, duration_ms), (error_type or "")[:80] or None))


class ToolExecutor:
    """Host-side policy and bounded worker pool for registered tools."""
    def __init__(self, registry: ToolRegistry, audit: ToolAuditLog, *,
                 max_workers: int = 4, max_pending: int = 8):
        self.registry, self.audit = registry, audit
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="vmt-tool")
        self._slots = BoundedSemaphore(max_pending)

    def execute(self, name: str, arguments: dict, *, principal: str, request_id: str,
                permissions: set[str] | None = None, approved: bool = False) -> Any:
        started = monotonic()
        spec = self.registry.get(name)
        status, error_type = "denied", None
        try:
            if spec is None:
                raise PermissionError("Tool is not registered.")
            if spec.risk in {"write", "execution"} and not approved:
                raise PermissionError("Tool requires an explicit host approval.")
            if spec.permissions and not set(spec.permissions).issubset(permissions or set()):
                raise PermissionError("Principal is not permitted to use this tool.")
            validate_arguments(spec.parameters, arguments)
            if not self._slots.acquire(blocking=False):
                raise RuntimeError("Tool execution capacity is full.")
            try:
                context = copy_context()
                handler_arguments = dict(arguments)
                if spec.group.startswith("mcp:"):
                    # Reserved host-injected identity is never accepted from model arguments.
                    handler_arguments["__vmt_principal"] = principal
                future = self._pool.submit(context.run, spec.handler, **handler_arguments)
            except Exception:
                self._slots.release()
                raise
            try:
                result = future.result(timeout=spec.timeout_seconds)
            except FutureTimeout:
                future.cancel()
                future.add_done_callback(lambda _future: self._slots.release())
                raise TimeoutError("Tool execution exceeded its time limit.")
            except Exception:
                self._slots.release()
                raise
            else:
                self._slots.release()
            encoded = json.dumps(result, ensure_ascii=False, default=str)
            if len(encoded) > spec.max_result_chars:
                encoded = encoded[:spec.max_result_chars] + "… [result truncated]"
            status = "ok"
            return encoded
        except Exception as exc:
            error_type = type(exc).__name__
            raise
        finally:
            self.audit.record(request_id=request_id, principal=principal, tool_name=name,
                              status=status, duration_ms=int((monotonic() - started) * 1000),
                              error_type=error_type)
