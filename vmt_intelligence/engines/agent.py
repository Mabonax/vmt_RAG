"""Bounded Ollama tool-calling loop with host-controlled capabilities.

The model may request only registered functions. Risky functions can require an
application-supplied approval callback; the default is deny. This is not an OS sandbox.
"""
from collections.abc import Callable
from dataclasses import dataclass
import json
from typing import Any


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    handler: Callable[..., Any]
    parameters: dict
    requires_approval: bool = False

    def ollama_schema(self) -> dict:
        return {"type": "function", "function": {
            "name": self.name, "description": self.description,
            "parameters": self.parameters,
        }}


@dataclass(frozen=True)
class AgentResult:
    text: str
    rounds: int
    tool_calls: tuple[dict, ...]
    messages: tuple[dict, ...]


class Agent:
    def __init__(self, *, max_tool_rounds: int = 5, max_result_chars: int = 12000,
                 max_tool_calls: int = 20):
        if not 1 <= max_tool_rounds <= 20:
            raise ValueError("max_tool_rounds must be between 1 and 20.")
        if max_result_chars < 100 or not 1 <= max_tool_calls <= 100:
            raise ValueError("Invalid agent execution limits.")
        self.max_tool_rounds, self.max_result_chars = max_tool_rounds, max_result_chars
        self.max_tool_calls = max_tool_calls
        self._tools: dict[str, ToolSpec] = {}

    def register(self, name: str, description: str, handler: Callable[..., Any], *,
                 parameters: dict | None = None, requires_approval: bool = False) -> None:
        if not name.isidentifier() or name in self._tools:
            raise ValueError("Tool names must be unique Python identifiers.")
        if not callable(handler) or not description.strip():
            raise ValueError("Tools need a description and callable handler.")
        schema = parameters or {"type": "object", "properties": {}, "additionalProperties": False}
        if schema.get("type") != "object" or not isinstance(schema.get("properties"), dict):
            raise ValueError("Tool parameters must be an object schema with properties.")
        self._tools[name] = ToolSpec(name, description, handler, schema, requires_approval)

    def tools(self) -> list[dict[str, str]]:
        return [{"name": tool.name, "description": tool.description,
                 "requires_approval": tool.requires_approval}
                for tool in self._tools.values()]

    def call(self, name: str, arguments: dict[str, Any] | None = None, *,
             approve: Callable[[ToolSpec, dict], bool] | None = None) -> Any:
        tool = self._tools.get(name)
        if tool is None:
            raise PermissionError(f"Tool is not registered: {name}")
        args = arguments or {}
        if not isinstance(args, dict):
            raise ValueError("Tool arguments must be an object.")
        properties = tool.parameters.get("properties", {})
        missing = set(tool.parameters.get("required", ())) - args.keys()
        if missing:
            raise ValueError("Required tool arguments are missing.")
        if tool.parameters.get("additionalProperties", False) is False and args.keys() - properties.keys():
            raise ValueError("Tool arguments contain unknown fields.")
        for key, value in args.items():
            definition = properties.get(key)
            if definition is None:
                continue
            expected = definition.get("type")
            valid = {
                "string": lambda v: isinstance(v, str),
                "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
                "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
                "boolean": lambda v: isinstance(v, bool),
                "object": lambda v: isinstance(v, dict),
                "array": lambda v: isinstance(v, list),
                "null": lambda v: v is None,
            }.get(expected)
            if valid and not valid(value):
                raise ValueError(f"Tool argument has the wrong type: {key}")
            if "enum" in definition and value not in definition["enum"]:
                raise ValueError(f"Tool argument is outside its allowed values: {key}")
        if tool.requires_approval and (approve is None or not approve(tool, args)):
            raise PermissionError(f"Tool requires host approval: {name}")
        return tool.handler(**args)

    def run(self, client, model: str, prompt: str, *, system: str = "You are a careful assistant.",
            history: list[dict] | None = None,
            approve: Callable[[ToolSpec, dict], bool] | None = None,
            executor=None, principal: str = "default", request_id: str = "local",
            permissions: set[str] | None = None, chat_options: dict | None = None,
            keep_alive: str | None = None, model_lock=None) -> AgentResult:
        """Run a bounded loop; executor, when supplied, owns policy and audit."""
        if not prompt.strip():
            raise ValueError("Prompt must not be empty.")
        messages = [{"role": "system", "content": system}]
        if history:
            messages.extend(dict(m) for m in history[-12:] if m.get("role") in {"user", "assistant"})
        messages.append({"role": "user", "content": prompt})
        schemas = executor.registry.schemas() if executor else [
            tool.ollama_schema() for tool in self._tools.values()
        ]
        audit: list[dict] = []
        total_calls = 0
        for round_no in range(self.max_tool_rounds + 1):
            if model_lock is None:
                if chat_options is None and keep_alive is None:
                    response = client.chat(model, messages, tools=schemas if schemas else None)
                else:
                    response = client.chat(model, messages, tools=schemas if schemas else None,
                                           options=chat_options, keep_alive=keep_alive or "5m")
            else:
                with model_lock:
                    if chat_options is None and keep_alive is None:
                        response = client.chat(model, messages, tools=schemas if schemas else None)
                    else:
                        response = client.chat(model, messages, tools=schemas if schemas else None,
                                               options=chat_options, keep_alive=keep_alive or "5m")
            assistant = response.get("message") or {}
            calls = assistant.get("tool_calls") or []
            content = assistant.get("content", "")
            messages.append({"role": "assistant", "content": content, **({"tool_calls": calls} if calls else {})})
            if not calls:
                return AgentResult(content.strip(), round_no, tuple(audit), tuple(messages))
            if round_no >= self.max_tool_rounds:
                raise RuntimeError("Agent reached its configured tool-call limit.")
            if len(calls) > 8 or total_calls + len(calls) > self.max_tool_calls:
                raise RuntimeError("Agent response exceeded the configured tool-call limit.")
            for call in calls:
                total_calls += 1
                function = call.get("function") or {}
                name, raw_args = function.get("name", ""), function.get("arguments", {})
                if isinstance(raw_args, str):
                    try:
                        raw_args = json.loads(raw_args)
                    except json.JSONDecodeError:
                        raw_args = None
                try:
                    if raw_args is None:
                        raise ValueError("Tool arguments were not valid JSON.")
                    if executor:
                        result = executor.execute(name, raw_args, principal=principal,
                                                  request_id=request_id, permissions=permissions)
                        audit.append({"name": name, "status": "ok"})
                    else:
                        output = self.call(name, raw_args, approve=approve)
                        result = json.dumps(output, ensure_ascii=False, default=str)
                    if not executor:
                        audit.append({"name": name, "status": "ok"})
                except Exception as exc:
                    result = json.dumps({"error": "Tool was denied or failed."})
                    audit.append({"name": name or "<missing>", "status": "blocked_or_failed",
                                  "error_type": type(exc).__name__})
                if not isinstance(result, str):
                    result = json.dumps(result, ensure_ascii=False, default=str)
                messages.append({"role": "tool", "tool_name": name, "content": result[:self.max_result_chars]})
        raise RuntimeError("Agent exited without a final response.")
