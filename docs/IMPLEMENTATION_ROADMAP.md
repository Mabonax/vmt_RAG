# Production readiness roadmap

This roadmap is aligned with the current repository state and the enterprise readiness review in [ENTERPRISE_READINESS_AUDIT.md](ENTERPRISE_READINESS_AUDIT.md).

## Implemented foundation

- Local RAG with incremental SQLite indexing, hybrid BM25/vector retrieval and citation IDs.
- Evidence filtering against document principal grants before model context construction.
- Managed document ingestion, queue, version history, archive lifecycle and access control.
- Protected FastAPI endpoints with static bearer authentication and optional institutional JWT/JWKS.
- Agent runtime with bounded tool rounds and host-owned tool registry.
- MCP Streamable HTTP client, persistent server/tool registry, separate approvals, schema history, risk classes, principal grants and revocation.
- Vault KV v2 credential resolution, hostname allowlist, optional DNS preflight and mandatory HTTPS proxy mode.
- MCP admin console, invocation telemetry, Prometheus exposition and best-effort webhook alerts.
- Same-host cross-process MCP execution leases, persistent server circuit breakers, bounded retries for safe discovery/health reads and a one-shot health monitor.
- Docker/Compose deployment foundation and GitHub Actions unit-test/container-build workflow.

## Remaining before enterprise production

1. **P0 data exposure:** confirm and remediate any private agreement/client document tracked in the public repository; purge sensitive Git history where applicable.
2. **Identity and tenancy:** implement explicit tenant boundaries, OIDC lifecycle, group/scope mapping and tenant-isolation tests.
3. **MCP authorization:** complete OAuth 2.1 protected-resource interoperability, scope/audience validation, token refresh and representative institutional acceptance.
4. **Network security:** enforce host/container firewall policy, proxy-only egress and DNS rebinding/bypass tests.
5. **Distributed reliability:** replace SQLite leases before multi-host operation with PostgreSQL/dedicated coordination including renewal and fencing; add idempotency-aware retries, cancellation and failure-injection.
6. **Data durability:** encrypted backups, retention/deletion/legal-hold policies, off-site copies and verified restore procedures for source documents, metadata, indexes, registry and audit.
7. **Observability:** centralized structured logs, distributed traces, durable metrics, SLO dashboards, alert ownership and on-call runbooks.
8. **AI quality and governance:** institutional gold sets, retrieval/answer quality gates, prompt-injection evaluation, model/version inventory, drift checks and human review.
9. **Multimodal provenance:** integrate OCR/Docling and audio/video extraction into canonical page/time-aware indexing.
10. **Supply chain and release:** secret scanning, SAST, dependency/container scanning, SBOM, signed artifacts, staged rollout and rollback.
11. **Operational validation:** live non-production MCP/IdP acceptance, load/soak/concurrency tests, real-model/GPU validation and independent security testing.

## Important operating boundaries

- API bearer tokens are not a tenant model; a principal and a tenant are distinct concepts.
- The API request rate limiter and HTTP request counters are process-local.
- The document index and registry are SQLite-backed; they are not a multi-host data architecture.
- MCP execution leases coordinate processes sharing one local SQLite database only. Do not share the database over NFS/SMB or across hosts.
- The one-shot MCP health monitor must be run by an external scheduler; do not start one copy in every API worker.
- Remote MCP tool calls are not automatically retried. Only idempotent discovery and health reads receive bounded transient-error retries.
- Reranking is available as an adapter but is not automatically invoked by the existing RAG query path.
- Docling/OCR adapters are not yet integrated into canonical page-aware index refresh.
- Existing evaluation tests do not constitute an institution-approved answer-quality benchmark.
- CI unit tests and container builds do not substitute for live external interoperability, penetration, load or restore testing.
