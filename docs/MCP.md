# VMT Model Context Protocol (MCP)

VMT exposes its existing knowledge capabilities through the official MCP Python
SDK v2. The SDK v2 line supports the 2026-07-28 MCP protocol revision and serves
compatible earlier clients.

## VMT MCP server

Install the optional dependency:

```bash
uv pip install -r requirements-mcp.txt
```

### Local STDIO

STDIO is intended for a trusted local MCP host that launches the process:

```bash
VMT_MCP_TRANSPORT=stdio
VMT_MCP_STDIO_PRINCIPAL=research-team
uv run python -m vmt_intelligence.mcp_server
```

The principal must have explicit read grants in the VMT document registry.
STDIO defaults to the unassigned principal (with no implicit grants). Set an explicit principal and grant only the documents it needs. STDIO has no HTTP authentication; the process launcher and its environment are
the trust boundary. Do not configure an untrusted desktop host to inherit
institutional credentials.

### Streamable HTTP

HTTP transport is disabled from unauthenticated operation. Configure:

- `VMT_MCP_TRANSPORT=streamable-http`
- `VMT_MCP_HTTP_AUTH=1`
- `VMT_MCP_RESOURCE_URL=https://mcp.example.org/mcp`
- `VMT_MCP_ISSUER_URL=https://identity.example.org/`
- `VMT_API_PRINCIPALS` or `VMT_MCP_TOKENS`: JSON mapping bearer tokens to VMT
  principal IDs, for the transitional static verifier.
- `VMT_MCP_ALLOWED_HOSTS` and `VMT_MCP_ALLOWED_ORIGINS` when deployed behind
  a hostname/reverse proxy.
- `VMT_MCP_HOST` and `VMT_MCP_PORT` (default loopback and 8766).

The configured issuer URL must be a real trusted OAuth authorization server
that issues tokens for this resource. The built-in static verifier is a
transitional adapter for the existing VMT token-to-principal mapping, not a
replacement for institutional SSO, token introspection, key rotation or
revocation. For production, replace it with a verifier for the institution's
JWT/JWKS or RFC 7662 introspection service.

The SDK's Streamable HTTP transport includes MCP authorization discovery and
host/origin protections. Keep the endpoint behind TLS. Never expose Ollama's
port or the MCP endpoint directly to the public internet without a reviewed
identity and network-security configuration.

## Exposed primitives

### Tools

- `search_knowledge_base`: ACL-filtered hybrid retrieval.
- `list_indexed_sources`: only indexed documents explicitly granted to the caller.
- `get_document_metadata`: checks the caller's ACL before returning metadata.

No write, shell, filesystem mutation, database mutation or ERP transaction
tools are exposed by this initial MCP surface.

### Resources

- `vmt://knowledge/sources`
- `vmt://knowledge/documents/{document_id}`

Resource reads enforce the same principal ACL as tools. Protected and unknown
document IDs return the same unavailable response to avoid identifier probing.

### Prompts

- `grounded_question`
- `document_review`

Prompts are templates, not privileged instructions. Retrieved document text
remains untrusted evidence.

## Outbound MCP client

`vmt_intelligence.mcp_client.MCPRemoteClient` connects to approved remote MCP
servers over Streamable HTTP or STDIO, discovers tools/resources/prompts, and
allows an application to call a selected remote capability.

Example:

```python
from vmt_intelligence.mcp_client import MCPRemoteClient

async with MCPRemoteClient(
    "https://approved-mcp.example.org/mcp",
    bearer_token="TOKEN_FROM_TRUSTED_IDENTITY_PROVIDER",
) as remote:
    catalogue = await remote.discover()
    result = await remote.call_tool("search", {"query": "policy"})
```

The client does not automatically trust or register remote tools with the VMT
agent. A future connector-governance layer must validate server identity,
tool schemas, scopes, risk, quotas and approval requirements before exposing
remote capabilities to an LLM.

## Compatibility and testing

- The SDK v2 implements the 2026-07-28 protocol revision and interoperates with
  earlier supported protocol versions.
- New HTTP deployments use Streamable HTTP, not legacy SSE.
- Use the official MCP Inspector against the server before connecting an
  external AI host.
- Test with the same principal and grants used by the target deployment.
- Test invalid tokens, wrong resource/audience, revoked grants, inaccessible
  document IDs, malformed tool arguments, oversized queries and hostile
  document prompt-injection text.

## Current limitations

This is the first governed MCP layer, not the completed AI platform:

- HTTP token verification reuses the existing VMT token-to-principal mapping;
  institutional OAuth/JWT introspection, rotation and revocation remain to be
  integrated.
- The outbound client is a transport and discovery adapter. It does not yet
  implement remote server registration, trust scoring, tool proxy registration
  into `ToolRegistry`, or user approval UI.
- No write-capable MCP tools are exposed.
- Resource subscriptions/change notifications and MCP Apps are not enabled.
- MCP task extensions are not implemented by the Python SDK v2 line used here.
- Multi-tenant deployment, distributed policy, observability and load testing
  remain separate production-readiness work.
