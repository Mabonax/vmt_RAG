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
- Revocation or server disablement removes tools from the active host registry
  through the administrative API. Independently, every projected MCP handler
  re-reads server and tool state immediately before dispatch, so an older
  ToolSpec retained by an agent cannot start a new remote call after the policy
  change has been committed.
- This invocation-time check does not cancel a remote request that was already
  dispatched before revocation/disablement. Treat revocation as blocking new
  dispatches, not as remote cancellation or guaranteed termination of work
  already in flight. Deployments requiring a strict drain barrier need a
  coordinated execution lease shared by all API workers.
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

This phase supplies the persistent policy store, approval lifecycle, bounded
schema validation, administrative HTTP API, and projection into VMT's existing
ToolRegistry. The API unregisters tools on approval changes, revocation and
server disablement; projected handlers also re-check current server/tool state
before dispatch. The deployment-specific secret-vault adapter, scheduled
discovery worker, live remote-server acceptance testing, and cross-worker
execution draining remain integration tasks. The current in-process drain
barrier must not be treated as a distributed lock. Hostname allowlisting must be
combined with host/container DNS and IP egress controls. A request already
dispatched to a remote server cannot be recalled by a local policy change.

## Administrative API

All routes below require the configured administrative bearer token.

| Method | Route | Purpose |
|---|---|---|
| GET | `/v1/mcp/servers` | List registered servers |
| POST | `/v1/mcp/servers` | Register a pending Streamable HTTP server |
| POST | `/v1/mcp/servers/{id}/approve` | Approve a server |
| POST | `/v1/mcp/servers/{id}/discover` | Discover tools from an approved server |
| POST | `/v1/mcp/servers/{id}/disable` | Disable server and its tools/grants |
| GET | `/v1/mcp/servers/{id}/health` | Read current connection status, last check, latency and error |
| POST | `/v1/mcp/servers/{id}/test-connection` | Test an approved server and report available capabilities |
| GET | `/v1/mcp/servers/{id}/discovery-history` | Read successful and failed discovery runs |
| GET | `/v1/mcp/tools/{tool_id}/schema-versions` | Read immutable schema/description versions |
| GET | `/v1/mcp/approvals` | List pending server and tool approvals |
| GET | `/v1/mcp/principals` | List principals with MCP grants |
| GET | `/v1/mcp/principals/{principal}/grants` | List a principal's grants and effective permissions |
| GET | `/v1/mcp/grants` | List grants, optionally filtered by principal |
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

Connection tests are permitted only for approved servers. They record the
connection result, timestamp, latency, and a bounded diagnostic message, and
report tool/resource/prompt counts. A connection test does not run tool calls,
approve tools, or modify schema versions. Discovery history records successful
and failed discovery attempts. Each distinct tool schema/description pair is
stored as an immutable numbered version; a changed version resets the tool to
pending approval. All management endpoints require the administrative bearer
token.

An approved tool is added to the host-owned registry, but it is not available
to every principal. An administrator must grant it to a VMT principal. The
agent receives only the permissions attached to that principal's approved
tool grants. Revocation is checked again at invocation time, so stale agent
snapshots cannot continue calling a revoked server or tool.


## Management console

The administrative web console is served at `/admin/mcp`. It is a static client for the `/v1/mcp` management API; the page itself contains no governance data. Enter the administrative bearer token in the page to make authenticated requests. The token is held only in the page's in-memory JavaScript state and is not written to local storage or cookies. Protect the console with the same TLS, network-access and administrator access controls as the API. The console supports server registration, approval, connection checks, discovery, disablement, tool review and risk classification, schema history, principal grants and revocations, approval queue review, and audit inspection.


## Institutional integration and operations

### Identity: JWT/JWKS

Install \`requirements-institutional.txt\` and configure \`VMT_IDENTITY_MODE=jwt\`, \`VMT_JWKS_URL\`, \`VMT_JWT_ISSUER\` and \`VMT_JWT_AUDIENCE\`. The verifier uses the issuer's JWKS keys, restricts accepted algorithms to the configured asymmetric algorithms (default RS256 and ES256), validates issuer/audience/expiry/issued-at and requires the configured principal claim. The principal defaults to \`sub\`. Administrative routes require the configured role claim to contain \`vmt-admin\` by default. In JWT mode the legacy static bearer-token maps are not used for API authentication. JWKS rotation is refreshed through the PyJWT JWKS client cache; deploy issuer-side key rotation with an overlap period.

Map institutional groups to VMT principals deliberately. Do not use email addresses as durable principal IDs unless the identity team guarantees their stability. A valid JWT establishes identity; it does not automatically grant access to documents or MCP tools.

### Secrets: HashiCorp Vault KV v2

Configure \`VAULT_ADDR\`, \`VAULT_TOKEN\` and optionally \`VAULT_NAMESPACE\`. A bearer-authenticated MCP server credential reference uses the form \`vault:<mount>/data/<secret-path>#<field>\`, for example \`vault:kv/data/mcp/research#token\`. The resolver reads KV v2's \`data.data\` field at call time. SQLite stores only the reference. Use Vault Agent, workload identity or short-lived scoped tokens in production; do not use a broad static Vault token. Restrict the policy to read only the named secret paths. Secret values must never be copied into logs, audit reasons, tool arguments or browser state.

### Network egress

Every registered MCP host must be an exact member of \`VMT_MCP_ALLOWED_HOSTS\`. Optional strict DNS preflight (\`VMT_MCP_EGRESS_ENFORCE_DNS=1\`) resolves the endpoint before registration, discovery, connection testing and invocation, and rejects non-global destination addresses. This protects against common accidental private-network destinations but cannot pin the address used by a later HTTP connection or defeat DNS rebinding by itself. For proxy-only MCP transport, set `VMT_MCP_EGRESS_PROXY` to an HTTPS egress proxy and `VMT_MCP_EGRESS_REQUIRE_PROXY=1`; the client refuses to initialize if the proxy is missing. Configure the proxy to enforce the exact approved destination list and prevent bypass. The host/container firewall must deny direct outbound traffic from the VMT service and permit only the proxy and explicitly required internal dependencies.

Production deployments MUST also enforce outbound network policy outside the Python process: restrict the container/host to approved DNS and approved MCP destinations or an institutional egress proxy, deny metadata endpoints and private infrastructure unless explicitly required, and monitor DNS changes. The application-level allowlist is not a firewall. Validate policy from inside the running container.

### Live interoperability

\`tests/test_mcp_interop.py\` is an opt-in acceptance test for a real Streamable HTTP MCP endpoint. Configure \`VMT_MCP_INTEROP_URL\` and optionally \`VMT_MCP_INTEROP_TOKEN\` in a protected test environment. It initializes a real MCP client session and checks tool/resource/prompt discovery. Add institution-specific acceptance cases for OAuth protected-resource metadata, token audience/scope, tool invocation, resource access, pagination and protocol-version compatibility before production onboarding. Never point CI at a sensitive production MCP server.

### Monitoring and alerting

The admin-authenticated \`GET /v1/mcp/metrics\` endpoint returns server/tool lifecycle gauges, in-process HTTP request counters and Prometheus exposition. Counters are process-local and reset on restart; scrape them into a durable monitoring backend. Configure \`VMT_MCP_ALERT_WEBHOOK\` with an HTTPS endpoint for discovery and connection-test failure notifications. Alert delivery is best-effort and cannot change the outcome of a governance operation. Production alerting should additionally monitor API availability, readiness, Vault lookup failures, JWT/JWKS failures, tool invocation latency/error rates, queue health, certificate expiry, egress-denial events and backup/restore status.

### Production deployment requirements

- Use TLS at the ingress and restrict access to the administrative console and management API.
- Use Vault workload identity or Vault Agent with narrowly scoped read-only policies.
- Use a dedicated institutional OIDC client/audience and asymmetric signing keys; plan key rotation.
- Enforce outbound firewall/proxy policy at the host or container boundary.
- Run the opt-in live MCP acceptance suite against a non-production representative server.
- Scrape metrics into Prometheus or an equivalent backend and configure actionable alert routes.
- MCP tool invocations and grant/revoke/disable operations now share a SQLite execution lease, coordinating workers that share the same local registry database. Configure `VMT_MCP_LEASE_SECONDS` (default 90; must exceed the 30-second tool execution limit) and `VMT_MCP_LEASE_WAIT_SECONDS` (default 45). The lease expires after a worker crash so another worker can recover. This backend is for multiple processes on one host with a local SQLite volume; SQLite WAL is not a supported multi-host coordination mechanism. Keep deployments single-host until PostgreSQL advisory locks or a dedicated distributed lease service, fencing/renewal guarantees and multi-host failure tests are implemented.


### Cross-worker execution coordination (Phase 5 foundation)

The MCP registry now creates a durable `mcp_execution_leases` table. Every remote invocation and every grant/revoke/tool-disable/server-disable drain operation acquires the same per-tool lease after taking its local re-entrant lock. This extends the existing drain guarantee across API worker processes that share the same local SQLite database. Lease acquisition is transactional, bounded by a wait timeout, and owner-checked on release; expired leases can be reclaimed after a worker crash.

This is deliberately a **same-host multi-process** capability, not a claim of multi-host distributed locking. SQLite WAL databases must live on a supported local filesystem and must not be shared across hosts over NFS/SMB. The lease duration defaults to 90 seconds, above the current 30-second MCP tool timeout. If tool execution timeouts are increased, the lease duration must be increased accordingly. Before multi-host production deployment, replace this backend with PostgreSQL advisory/row locks or a dedicated lease service that provides renewal and fencing tokens, then test worker crashes, network partitions and concurrent revocation.


### Circuit breaker and scheduled health monitoring

The MCP registry persists per-server circuit state in SQLite. The default policy opens a server circuit after five consecutive remote failures, blocks new calls during a 30-second cooldown, and permits one cross-worker half-open probe after the cooldown. A successful probe closes the circuit; a failed probe reopens it. Configure `VMT_MCP_CIRCUIT_FAILURE_THRESHOLD` and `VMT_MCP_CIRCUIT_COOLDOWN_SECONDS`. The circuit is applied to tool calls, discovery and connection tests. Bounded retries (default two attempts, maximum three) apply only to idempotent discovery and connection-health reads for transient connection, timeout and OS transport errors. Configure `VMT_MCP_SAFE_READ_RETRY_ATTEMPTS`. Automatic retries are intentionally not applied to remote tool invocations because an ambiguous timeout can occur after a remote side effect; retrying a write operation could duplicate it. Idempotency keys and per-tool retry contracts must be designed before enabling tool retries.

The one-shot monitor command is `python -m vmt_intelligence.mcp_monitor`. It checks approved servers, records health through the existing registry and sends a minimal HTTPS webhook event on failure. Run it from an external scheduler (systemd timer, cron with `flock`, or Kubernetes CronJob) rather than starting a polling loop in every API worker. Example host cron entry, assuming the project virtual environment is at `/opt/vmt/.venv`:

```cron
*/5 * * * * cd /opt/vmt && flock -n /run/lock/vmt-mcp-health.lock .venv/bin/python -m vmt_intelligence.mcp_monitor >> /var/log/vmt-mcp-health.log 2>&1
```

The monitor exits non-zero if any approved server is not online. It does not auto-disable servers, change approvals, or retry tool actions. Alert delivery is best-effort; configure independent monitoring of the monitor's exit status and log.
