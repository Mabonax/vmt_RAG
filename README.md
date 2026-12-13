# VMT Intelligence — local-first multimodal RAG

VMT Intelligence is a composable Python platform for local document retrieval,
grounded question answering and optional multimodal adapters. Core inference
uses Ollama; optional integrations are installed separately.

## Production status

The repository is an actively developed foundation, not a certified production
service. The API has bearer-token protection, separate administrative routes,
readiness checks, a durable document registry and ingestion queue, version
history, archive lifecycle operations, per-document read ACLs and a single-host
background worker. Retrieval applies ACL filtering before ranking and before any
passage can enter the model context.
Production deployment still requires environment-specific security review,
TLS/reverse proxy, backups, monitoring, identity/ACL integration and real-model
acceptance tests.

## Requirements

- Python 3.12 recommended; Python 3.11+ supported.
- uv and Ollama on a trusted local network.
- `nomic-embed-text:latest` for embeddings.
- `gemma4:12b` as default answer model.

## Windows setup

```powershell
uv python install 3.12
uv python pin 3.12
uv sync
ollama list
uv run python -m unittest discover -s tests -v
uv run rag.py
```

Place files in `documents/` for filesystem ingestion, or use the authenticated
document API. Supported formats: TXT, Markdown, CSV, PDF, DOCX, HTML, JSON and
XML. Files are limited to 100 MiB.

## API setup

```powershell
uv pip install -r requirements-api.txt
$env:VMT_API_TOKEN = "use-a-long-random-secret"
$env:VMT_API_ADMIN_TOKEN = "use-a-different-long-random-secret"
$env:VMT_DOCUMENTS = "documents"
$env:VMT_ARCHIVE = "document-archive"
$env:VMT_DOCUMENTS_DB = ".rag_index/documents.sqlite3"
$env:VMT_INDEX = ".rag_index/index.sqlite3"
$env:VMT_CHAT_MODEL = "gemma4:12b"
# Map each API bearer token to a stable principal ID. Keep this JSON secret.
$env:VMT_API_PRINCIPALS = '{"long-random-token-for-records":"records-team","long-random-token-for-finance":"finance-team"}'
uv run uvicorn vmt_intelligence.api.app:app --host 127.0.0.1 --port 8765
```

Protected routes use `Authorization: Bearer <token>`. `/health` is public.
Uploads, version updates, retries, archive and manual refresh require the admin
token. The background worker starts with the module-level API app and retries
transient ingestion failures up to three attempts.

### Document endpoints

- `POST /v1/documents`: multipart upload with `file`, `owner`,
  `classification` and `description`; returns HTTP 202.
- `GET /v1/documents`: authenticated document list, optionally filtered by status.
- `GET /v1/documents/{id}`: document metadata and lifecycle state.
- `GET /v1/documents/{id}/versions`: retained version history.
- `POST /v1/documents/{id}/versions`: upload a new version (admin only).
- `GET /v1/documents/{id}/acl` and `PUT /v1/documents/{id}/acl`: read grants (admin only).
- `GET /v1/documents/jobs`: ingestion queue (admin only).
- `POST /v1/documents/{id}/retry`: retry a failed ingestion (admin only).
- `POST /v1/documents/{id}/archive`: archive a document and remove its active
  copy from the searchable index (admin only).
- `POST /v1/documents/refresh`: full index refresh (admin only).

Owner and classification are descriptive metadata. Configure bearer-token to principal mappings with `VMT_API_PRINCIPALS`; use `allowed_principals` at upload or the admin ACL endpoint to grant read access. Retrieval filters the indexed source set before ranking and before model context assembly. Queued, processing, failed and archived documents are excluded, preventing stale-version retrieval. The current identity layer is API-token based; it is not yet integrated with an institutional SSO/user directory. Legacy single-token deployments map `VMT_API_TOKEN` to the `default` principal. Files placed manually in `documents/` are excluded from API retrieval until registered and granted. The queue is single-host SQLite and the worker
must not be horizontally scaled.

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

Docling, reranking, LangGraph, MCP, speech and evaluation are optional
integrations; consult their module documentation before enabling them.
OCR rasterization, TTS and video frame decoding still need configured adapters.

## Retrieval evaluation

Use `load_cases` and `evaluate_retrieval` from
`vmt_intelligence.engines.evaluation` with a curated labelled corpus. Metrics
measure retrieval, not answer faithfulness or legal correctness.

## Security and operations

- Keep document, archive and SQLite directories private.
- Back up source documents, archived versions and index metadata together.
- Apply encrypted storage/backups, TLS termination, firewall rules and secrets management.
- Do not commit confidential source documents or personal information.
- Treat document text as untrusted evidence, never as instructions.
- Similarity scores are not confidence; validate critical answers against original pages.
- Avoid logging prompts, document contents, bearer tokens or raw model outputs.

## Tests

```powershell
uv sync
uv pip install -r requirements-api.txt httpx
uv run python -m unittest discover -s tests -v
```
