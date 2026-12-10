"""Explicit tool registry and small retrieval agent shell.

This class does not let a model execute generated commands. The host decides
which named Python callables are available and dispatches calls explicitly.
"""
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    handler: Callable[..., Any]


class Agent:
    def __init__(self):
        self._tools: dict[str, ToolSpec] = {}

    def register(self, name: str, description: str, handler: Callable[..., Any]) -> None:
        if not name.isidentifier() or name in self._tools:
            raise ValueError("Tool names must be unique Python identifiers.")
        self._tools[name] = ToolSpec(name, description, handler)

    def tools(self) -> list[dict[str, str]]:
        return [{"name": t.name, "description": t.description} for t in self._tools.values()]

    def call(self, name: str, arguments: dict[str, Any] | None = None) -> Any:
        try:
            tool = self._tools[name]
        except KeyError as exc:
            raise PermissionError(f"Tool is not registered: {name}") from exc
        return tool.handler(**(arguments or {}))
