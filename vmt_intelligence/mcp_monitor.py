"""One-shot MCP health monitor intended for cron, systemd timers or Kubernetes CronJobs."""
from __future__ import annotations

import json
import os
import sys
from urllib.request import Request, urlopen

from vmt_intelligence.institutional import VaultCredentialResolver
from vmt_intelligence.mcp_governance import MCPServerRegistry


def send_alert(event: dict) -> None:
    webhook = os.getenv("VMT_MCP_ALERT_WEBHOOK", "").strip()
    if not webhook.startswith("https://"):
        return
    payload = json.dumps({
        "source": "vmt-intelligence",
        "event": "mcp.health_check.failure",
        "details": event,
    }).encode("utf-8")
    try:
        request = Request(
            webhook, data=payload,
            headers={"Content-Type": "application/json"}, method="POST",
        )
        with urlopen(request, timeout=2) as response:
            response.read(256)
    except Exception:
        # Monitoring must report local check results even if alert delivery fails.
        return


def run_once(registry: MCPServerRegistry, *, credential_resolver=None,
             alert_callback=send_alert) -> list[dict]:
    """Probe each approved server once and emit a low-detail failure event."""
    results = []
    for server in registry.list_servers():
        if server.status != "approved":
            continue
        result = registry.test_connection(
            server.id, credential_resolver=credential_resolver,
        )
        safe_result = {
            "server_id": server.id,
            "connection_status": result.get("connection_status", "error"),
            "last_checked_at": result.get("last_checked_at"),
            "latency_ms": result.get("latency_ms"),
            "error_type": result.get("error_type"),
        }
        results.append(safe_result)
        if safe_result["connection_status"] != "online":
            try:
                alert_callback(safe_result)
            except Exception:
                pass
    return results


def main() -> int:
    allowed_hosts = {
        item.strip().lower().strip(".")
        for item in os.getenv("VMT_MCP_ALLOWED_HOSTS", "").split(",")
        if item.strip()
    }
    registry = MCPServerRegistry(
        os.getenv("VMT_MCP_REGISTRY_DB", ".rag_index/mcp_registry.sqlite3"),
        allowed_hosts=allowed_hosts,
    )
    results = run_once(registry, credential_resolver=VaultCredentialResolver())
    print(json.dumps({"checked": len(results), "results": results}, sort_keys=True))
    return 1 if any(item["connection_status"] != "online" for item in results) else 0


if __name__ == "__main__":
    sys.exit(main())
