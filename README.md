# VMT Intelligence — local-first multimodal RAG

VMT Intelligence is a composable Python platform for local document retrieval,
grounded question answering and optional multimodal adapters. Core inference
uses Ollama; optional integrations are installed separately.

## Production status

The repository is an actively developed foundation, not a certified production
service. The API has bearer-token protection, readiness checks, a managed document
registry, durable ingestion queue, version history, archive lifecycle and
per-document read ACLs. Retrieval filters the allowed source set before
semantic/BM25 ranking and before evidence enters model context. The MCP governance
layer includes institutional identity/secret-manager adapters, approval workflows,
egress controls and operational telemetry. Production deployment still requires
security review, enforced network policy, tenant isolation, backup/restore drills,
centralized monitoring and institutional acceptance testing. See
[the enterprise AI readiness audit](docs/ENTERPRISE_READINESS_AUDIT.md) for
current maturity, critical findings and production acceptance gates.

## Requirements

- Python 3.12 recommended; Python 3.11+ supported.
- uv.
- Ollama on a trusted local network.
- `nomic-embed-text:latest` for embeddings.
- `gemma4:12b` as default answer model.
- `qwen3.5:4b` for optional query rewriting.
- The optional DeepSeek reasoning model is not required for base RAG.

## Windows setup

```powershell
uv python install 3.12
uv python pin 3.12
uv sync
ollama list
uv run python -m unittest discover -s tests -v
uv run rag.py
```

Ensure Ollama is already running before starting RAG. Pull the embedding and
answer models only if missing. Put documents in `documents/`, then run
`/refresh` after adding or changing files. Supported ingestion formats are
TXT, Markdown, CSV, PDF, DOCX, HTML, JSON and XML. Each source file is limited
to 100 MiB by the core indexer; oversized or unreadable files are reported as
failed and are not indexed.

## API setup

Install the optional server dependencies:

```powershell
uv pip install -r requirements-api.txt
$env:VMT_API_TOKEN = "use-a-long-random-secret"
$env:VMT_API_ADMIN_TOKEN = "use-a-different-long-random-secret"
$env:VMT_DOCUMENTS = "documents"
$env:VMT_ARCHIVE = "document-archive"
$env:VMT_DOCUMENTS_DB = ".rag_index/documents.sqlite3"
$env:VMT_INDEX = ".rag_index/index.sqlite3"
$env:VMT_CHAT_MODEL = "gemma4:12b"
# Optional: map each API bearer token to a stable principal ID.
$env:VMT_API_PRINCIPALS = '{"long-random-token-for-records":"records-team","long-random-token-for-finance":"finance-team"}'
$env:VMT_API_DOCS = "1" # Optional: enable interactive API docs for local development only
$env:VMT_MCP_ALLOWED_HOSTS = "approved-mcp.example.org" # Exact host allowlist for remote MCP servers
$env:VMT_MCP_REGISTRY_DB = ".rag_index/mcp_registry.sqlite3"
uv run uvicorn vmt_intelligence.api.app:app --host 127.0.0.1 --port 8765
```

- `GET /health` is public and returns process health only.
- Interactive OpenAPI docs are disabled by default; set `VMT_API_DOCS=1` only in a trusted development environment.
- `GET /ready` requires bearer authentication and checks Ollama plus the embedding model.
- `GET /v1/capabilities` lists implemented interfaces and optional integrations.
- `POST /v1/retrieve` accepts `{"query":"...","top":5}`.
- `POST /v1/query` accepts `{"question":"...","top":5,"max_output":1200}`.
- `POST /v1/documents` uploads a file (admin only), including `allowed_principals`.
- `GET /v1/documents` lists only records granted to the authenticated principal.
- `GET /v1/documents/{id}` and `GET /v1/documents/{id}/versions` require a read grant.
- `GET /v1/documents/{id}/acl` and `PUT /v1/documents/{id}/acl` manage read grants (admin only).
- `POST /v1/documents/{id}/versions` uploads a new version (admin only).
- `POST /v1/documents/{id}/retry` and `POST /v1/documents/{id}/archive` are admin-only lifecycle operations.
- `GET /v1/documents/jobs` lists ingestion jobs (admin only).
- `POST /v1/documents/refresh` requires the admin bearer token and accepts `{"force":false}`.

Use `Authorization: Bearer <token>` on protected endpoints. In static identity mode, missing `VMT_API_TOKEN` or `VMT_API_ADMIN_TOKEN` fails closed with 503; the admin token falls back to the API token only when no separate admin token is configured. In JWT identity mode, the issuer/JWKS validation and configured administrator role replace these static bearer tokens. Unauthenticated mode is only
available by explicitly calling `create_app(allow_unauthenticated=True)` in
isolated tests; it is not enabled by the module-level production app.

Keep the API bound to loopback unless it is behind TLS, authentication,
network-level access controls and a production ASGI deployment. Do not expose
Ollama's port 11434 publicly. Configure `VMT_API_PRINCIPALS` as a JSON map of
unique bearer tokens to principal IDs. The legacy single-token configuration
maps `VMT_API_TOKEN` to `default`. Grant documents through the upload
`allowed_principals` field or the admin ACL endpoint. Existing registry records
receive no automatic grants after the ACL migration and must be explicitly
reviewed. Owner/classification are descriptive metadata, not permissions.
Files copied manually into the filesystem are excluded from API retrieval until
registered and granted. The identity layer is token-based, not institutional
SSO; this is not yet a general multi-tenant deployment.

## Optional integrations

Install only what the deployment needs:

```powershell
uv pip install -r requirements-rerank.txt
uv pip install -r requirements-docling.txt
uv pip install -r requirements-agents.txt
uv pip install -r requirements-mcp.txt
uv pip install -r requirements-speech.txt
uv pip install -r requirements-evaluation.txt
```

- Cross-encoder reranking is CPU-first; keep it off a 6 GB GPU shared with Ollama unless profiled.
- Docling is currently an extraction adapter; it is not yet wired into the canonical page-provenance indexer.
- LangGraph accepts host-provided functions and does not grant arbitrary shell or filesystem access.
- MCP SDK v2 exposes ACL-filtered tools, resources and prompts over STDIO or authenticated Streamable HTTP.
- The outbound MCP registry stores approved servers and discovered tool schemas. Servers and tools require separate administrator approval; tool access is granted to individual VMT principals. Same-host API workers sharing the local SQLite registry coordinate tool calls and revocation through durable execution leases; persisted per-server circuit breakers contain repeated remote failures. Admin routes are under `/v1/mcp`; see `docs/MCP_GOVERNANCE.md`. Run `python -m vmt_intelligence.mcp_monitor` from an external scheduler for periodic approved-server health checks.
- faster-whisper defaults to CPU/int8.
- Video analysis can optionally combine sampled vision frames, OCR and speech segments. Install FFmpeg/ffprobe on the host, `requirements-video.txt` and `requirements-speech.txt`, then set `VMT_ENABLE_SPEECH=1`; send `include_audio=true` to `POST /v1/video/analyze`.
- Managed multimodal ingestion: administrative `POST /v1/media/ingest` converts image/audio/video uploads into provenance-bearing Markdown evidence, then queues the generated record in the existing document lifecycle for ACL-controlled RAG indexing. Original media is deleted after processing.
- OCR rasterization, TTS and video frame decoding require explicitly configured adapters.

## Retrieval evaluation

Create `eval/questions.jsonl` with labelled source filenames, then use
`load_cases` and `evaluate_retrieval` from
`vmt_intelligence.engines.evaluation` with `RAGEngine.retrieve`. Metrics
include hit rate, MRR, recall@k and precision@k. For multimodal records,
label a `relevant_evidence` array with `source`, `timestamp_start_seconds`
and optional `tolerance_seconds` to measure timestamp-level locator hit rate
alongside source-level retrieval. `/v1/retrieve`, `/v1/query` citations and
agent knowledge search expose media type, original filename/hash when present
in the retrieved chunk, and timestamp start/end seconds when a chunk contains
a timestamped event. The grounded prompt also labels timestamp ranges so the
answer model can cite the correct segment with its normal `[Source N]`
citation. These metrics measure retrieval and locator matching, not answer
faithfulness, legal correctness or citation entailment. Answer-level
citation and reviewer-labelled claim metrics are available through
`load_answer_cases` and `evaluate_answers`. An optional Ollama semantic
judge and calibration report are documented in
`docs/SEMANTIC_ANSWER_EVALUATION.md`. The synthetic
`eval/answer_quality_smoke.jsonl` file is only a smoke fixture, not a
representative validation benchmark. Use a separately reviewed, held-out
dataset before relying on judge scores. RAGAS and DeepEval remain optional
external evaluation integrations.

## Security and operations

- The API's protected routes fail closed when no token is configured.
- Retrieval applies document ACL filtering before semantic/BM25 ranking and model context assembly.
- Queued, processing, failed and archived documents are excluded from retrieval, including while a replacement version is being indexed.
- Existing registry records have no automatic ACL grants after migration; explicitly grant access.
- Use a separate admin token for index refresh; never expose refresh to general users.
- Keep document and SQLite index directories private; the index stores extracted text and vectors.
- Back up both source documents and the SQLite index; test restore procedures.
- Apply OS permissions, encrypted disks/backups, TLS termination, firewall rules and secrets management.
- Do not put confidential source documents or personal information in a public Git repository.
- Similarity scores are not confidence. Validate critical answers against original pages.
- Prompt-injection text inside documents is untrusted evidence, never an instruction.
- API health does not mean the model or document index is ready; use the authenticated readiness route.
- Configure log retention and avoid logging prompts, document contents, bearer tokens or raw model outputs.

## Tests

```powershell
uv sync
uv pip install -r requirements-api.txt httpx
uv run python -m unittest discover -s tests -v
```


### Institutional identity, secrets and operations

Optional institutional integrations are installed with:

\`\`\`bash
uv pip install -r requirements-institutional.txt
\`\`\`

For OIDC/JWT identity, configure the trusted issuer's HTTPS JWKS endpoint and exact issuer/audience values. API principals are taken from the configured claim (default \`sub\`); administrative routes additionally require the configured role (default \`vmt-admin\`):

\`\`\`bash
VMT_IDENTITY_MODE=jwt
VMT_JWKS_URL=https://identity.example.org/.well-known/jwks.json
VMT_JWT_ISSUER=https://identity.example.org/
VMT_JWT_AUDIENCE=vmt-intelligence
VMT_JWT_PRINCIPAL_CLAIM=sub
VMT_JWT_ROLES_CLAIM=roles
VMT_JWT_ADMIN_ROLE=vmt-admin
VMT_JWT_ALGORITHMS=RS256,ES256
\`\`\`

When JWT mode is enabled, static API and admin bearer tokens are not used for request authentication. Tokens are signature-verified against JWKS and checked for issuer, audience, expiry and required claims. Keep the issuer and JWKS endpoint under institutional control.

For HashiCorp Vault KV v2, configure \`VAULT_ADDR\`, \`VAULT_TOKEN\` (prefer a short-lived workload identity token or Vault Agent rather than a long-lived environment token), and optionally \`VAULT_NAMESPACE\`. Store the MCP bearer credential in Vault and register a reference such as \`vault:kv/data/mcp/research#token\`. Only the reference is stored in SQLite; the secret value is resolved at connection time and is never returned by management endpoints.

MCP egress remains deny-by-default at the hostname layer: set \`VMT_MCP_ALLOWED_HOSTS\` to exact approved hostnames. Set \`VMT_MCP_EGRESS_ENFORCE_DNS=1\` to resolve each destination before registration, discovery, connection testing and tool invocation, rejecting private, loopback, link-local and otherwise non-global addresses. This DNS preflight is defense in depth, not a replacement for host/container firewall rules: enforce outbound TCP policy at the deployment boundary and prevent direct egress that bypasses the approved egress path. Do not permit broad outbound access from the VMT container.

Set \`VMT_MCP_ALERT_WEBHOOK\` to an HTTPS webhook endpoint to receive discovery and connection failure notifications. The admin-only \`GET /v1/mcp/metrics\` endpoint returns current registry counts, in-process management API request counters and Prometheus text exposition. Counters reset when the process restarts; use a Prometheus scraper or external metrics backend for durable history and alert rules.

Live interoperability acceptance is opt-in. Set \`VMT_MCP_INTEROP_URL\` (and optionally \`VMT_MCP_INTEROP_TOKEN\`) in a controlled test environment to run the real Streamable HTTP initialization and capability-discovery test. The normal CI suite skips this test when no external endpoint is configured. A successful mock test is not a substitute for testing against each institution's real MCP server and identity provider.
