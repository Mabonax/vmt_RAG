#!/usr/bin/env python3
"""Live acceptance test for Ollama native function calling.

Run after starting Ollama and pulling the configured model:
  VMT_CHAT_MODEL=gemma4:12b python scripts/accept_ollama_tool_calling.py

The test makes a real local inference request and executes a harmless local probe
function. It never calls external services or modifies application documents.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

from vmt_intelligence.engines.agent import Agent
from vmt_intelligence.models.ollama_client import OllamaClient, OllamaError
from vmt_intelligence.tools.registry import ToolAuditLog, ToolExecutor, ToolRegistry, ToolSpec


MARKER = "VMT-OLLAMA-TOOL-CALL-OK"


def main() -> int:
    model = os.getenv("VMT_CHAT_MODEL", "gemma4:12b")
    client = OllamaClient(
        base_url=os.getenv("VMT_OLLAMA_URL", "http://127.0.0.1:11434"),
        timeout=float(os.getenv("VMT_AGENT_MODEL_TIMEOUT", "180")),
    )
    print(f"Checking Ollama model availability: {model}")
    try:
        installed = client.models()
    except OllamaError as exc:
        print(f"FAIL: Cannot reach Ollama: {exc}", file=sys.stderr)
        return 2
    if model not in installed:
        print(f"FAIL: Model {model!r} is not installed. Installed: {', '.join(installed)}", file=sys.stderr)
        return 2

    registry = ToolRegistry()
    executed = {"count": 0}

    def verify_runtime(marker: str) -> dict:
        executed["count"] += 1
        return {"status": "executed", "marker": marker}

    registry.register(ToolSpec(
        name="verify_runtime",
        description="Required acceptance-test probe. Call this function before answering.",
        handler=verify_runtime,
        parameters={
            "type": "object",
            "properties": {"marker": {"type": "string", "enum": [MARKER]}},
            "required": ["marker"],
            "additionalProperties": False,
        },
        group="acceptance",
        risk="read",
        timeout_seconds=5,
    ))
    with tempfile.TemporaryDirectory(prefix="vmt-ollama-acceptance-") as folder:
        executor = ToolExecutor(registry, ToolAuditLog(Path(folder) / "audit.sqlite3"))
        agent = Agent(max_tool_rounds=2, max_tool_calls=2, max_result_chars=2000)
        try:
            result = agent.run(
                client, model,
                f"You must call verify_runtime exactly once with marker {MARKER}. "
                "After receiving its result, reply with the marker and a short confirmation. "
                "Do not guess the result and do not skip the function call.",
                system="You are running a tool-calling compatibility test. Follow the required function call exactly.",
                executor=executor,
                principal="local-acceptance",
                request_id="ollama-tool-call-acceptance",
                permissions=set(),
                chat_options={"temperature": 0, "num_ctx": int(os.getenv("VMT_AGENT_CONTEXT", "4096")),
                              "num_predict": 160},
                keep_alive="1m",
            )
        except Exception as exc:
            print(f"FAIL: Agent/function-call round trip failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
    passed = executed["count"] == 1 and MARKER in result.text and any(
        item.get("name") == "verify_runtime" and item.get("status") == "ok"
        for item in result.tool_calls
    )
    report = {
        "passed": passed,
        "model": model,
        "tool_handler_executions": executed["count"],
        "agent_rounds": result.rounds,
        "tool_calls": list(result.tool_calls),
        "final_answer": result.text,
    }
    print(json.dumps(report, indent=2))
    if not passed:
        print("FAIL: Model did not complete the required native tool-call round trip.", file=sys.stderr)
        return 1
    print("PASS: Ollama native function calling, host execution and final response verified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
