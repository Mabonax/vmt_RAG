# MCP Server Registry and Tool Governance

VMT maintains a local inventory of remote MCP servers and their advertised
capabilities. Discovery is not trust. A server must be approved before
discovery, and each discovered tool must be approved separately before it can
be projected into the host-owned VMT ToolRegistry.

## Architecture

```text
Admin / approved configuration
        |
        v
MCPServerRegistry (SQLite)
  - server inventory and endpoint policy
  - pending / approved / disabled server state
  - discovered tool schemas
  - pending / approved / revoked tool state
  - risk, permissions, approval actor/reason
  - governance audit trail
        |
        v
MCPRemoteClient (Streamable HTTP)
        |
        v
MCPToolGovernance
  - validates discovery schema
  - resolves vault credential references
  - projects only approved tools
        |
        v
VMT ToolRegistry -> ToolExecutor
  - host-side JSON schema validation
  - principal permissions
  - bounded workers, timeouts and result caps
  - existing execution audit
```

## Policy

- Centrally registered servers use Streamable HTTP only. STDIO is intentionally
  reserved for trusted local process configuration, not arbitrary remote
  command execution through an admin API.
- Remote endpoints require HTTPS. HTTP is accepted only for loopback.
- Configure an exact hostname allowlist in the application before registering
  remote servers. Redirects are disabled by the MCP HTTP client.
- Credentials are represented by a vault reference, never stored in this
  registry. Supply a credential resolver backed by the deployment secret store.
- A server begins in `pending`. An administrator must approve it before
  discovery.
- Every discovered tool begins in `pending`. A reviewer must approve it with
  a reason, risk class and VMT permissions.
- A change to a discovered tool's description or schema resets its approval.
- Revocation or server disablement prevents new ToolSpec projection. Existing
  ToolSpecs should be rebuilt/removed from the active runtime after policy
  changes; do not keep a stale registry snapshot in a long-lived agent.
- Tool descriptions and schemas are untrusted remote metadata. Never let a
  remote server self-assign risk, VMT permissions or approval status.
- The client never auto-registers discovered tools with the LLM.

## Minimal integration

```python
from pathlib import Path
from vmt_intelligence.mcp_governance import MCPServerRegistry, MCPToolGovernance
from vmt_intelligence.tools.registry import ToolRegistry

servers = MCPServerRegistry(
    Path("data/mcp-registry.sqlite3"),
    allowed_hosts={"approved-mcp.example.org"},
)

servers.register_server(
    server_id="policy",
    name="Policy knowledge service",
    endpoint="https://approved-mcp.example.org/mcp",
    created_by="institution-admin",
    auth_mode="bearer",
    credential_ref="vault:mcp/policy/reader",
)
servers.approve_server(
    "policy", actor="institution-admin", reason="Security and data review passed."
)

# The admin API can run discovery after server approval:
# POST /v1/mcp/servers/policy/discover
# The result is persisted as pending candidates; each tool needs approval.

governance = MCPToolGovernance(
    servers,
    credential_resolver=secret_store.resolve,
)
tool_spec = governance.approved_tool_spec("policy:search_policy")
tool_registry = ToolRegistry()
tool_registry.register(tool_spec)
```

The credential resolver is an application adapter. Do not put bearer tokens in
the registry database, logs, tool schemas, or source control.

## Current boundary

This phase supplies the persistent policy store, approval lifecycle, schema
validation and safe projection into VMT's existing ToolRegistry. The admin
HTTP API, secret-vault adapter, scheduled discovery worker, live remote-server
acceptance, and automatic removal/rebuild of already-loaded agent snapshots
remain integration tasks. Until those are completed, use this module from a
trusted administrative process and rebuild the agent registry after any
approval or revocation change.

## Administrative API

All routes below require the configured administrative bearer token.

| Method | Route | Purpose |
|---|---|---|
| GET | `/v1/mcp/servers` | List registered servers |
| POST | `/v1/mcp/servers` | Register a pending Streamable HTTP server |
| POST | `/v1/mcp/servers/{id}/approve` | Approve a server |
| POST | `/v1/mcp/servers/{id}/discover` | Discover tools from an approved server |
| POST | `/v1/mcp/servers/{id}/disable` | Disable server and its tools/grants |
| GET | `/v1/mcp/tools` | List discovered tools and approval state |
| GET | `/v1/mcp/audit` | Read governance decisions and changes |
| POST | `/v1/mcp/tools/{tool_id}/approve` | Approve a tool with risk and permissions |
| POST | `/v1/mcp/tools/{tool_id}/grant` | Grant tool permissions to a VMT principal |
| POST | `/v1/mcp/tools/{tool_id}/revoke-grant` | Revoke a principal grant |
| POST | `/v1/mcp/tools/{tool_id}/revoke` | Revoke a tool globally |

Example registration:

```http
POST /v1/mcp/servers
Authorization: Bearer ADMIN_TOKEN
Content-Type: application/json

{
  "server_id": "policy",
  "name": "Policy knowledge service",
  "endpoint": "https://approved-mcp.example.org/mcp",
  "auth_mode": "bearer",
  "credential_ref": "vault:mcp/policy/reader"
}
```

Configure `VMT_MCP_ALLOWED_HOSTS` as a comma-separated exact hostname
allowlist. Also enforce outbound network egress rules at the host/container
firewall: hostname allowlisting is not a substitute for DNS/IP egress controls.
Bearer-authenticated discovery requires an injected
`mcp_credential_resolver` backed by the deployment secret store. The API does
not read arbitrary secret paths or persist credential values.

An approved tool is added to the host-owned registry, but it is not available
to every principal. An administrator must grant it to a VMT principal. The
agent receives only the permissions attached to that principal's approved
tool grants. Revocation is checked again at invocation time, so stale agent
snapshots cannot continue calling a revoked server or tool.
