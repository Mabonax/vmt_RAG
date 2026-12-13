# VMT Intelligence — local-first multimodal RAG

VMT Intelligence is a composable Python platform for local document retrieval,
grounded question answering and optional multimodal adapters. Core inference
uses Ollama; optional integrations are installed separately.

## Production status

The repository is an actively developed foundation, not a certified production
service. The RAG CLI and SQLite index have regression coverage. The HTTP API
now fails closed without authentication, separates administrative refresh,
validates local model availability, serializes access to the shared SQLite
engine, and exposes health/readiness checks. Production deployment still
requires environment-specific security review, TLS/reverse proxy, backups,
monitoring, retention policy, and real-model acceptance tests.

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
TXT, Markdown, CSV, PDF, DOCX, HTML, JSON and XML. Uploads create managed records, durable processing jobs and an initial
version. Administrators can add new versions and archive records. Each source file is limited
to 100 MiB by the core indexer; oversized or unreadable files are reported as
failed and are not indexed.

## API setup

Install the optional server dependencies:

```powershell
uv pip install -r requirements-api.txt
$env:VMT_API_TOKEN = "use-a-long-random-secret"
$env:VMT_API_ADMIN_TOKEN = "use-a-different-long-random-secret"
$env:VMT_DOCUMENTS = "documents"
$env:VMT_INDEX = ".rag_index/index.sqlite3"
$env:VMT_CHAT_MODEL = "gemma4:12b"
$env:VMT_API_DOCS = "1" # Optional: enable interactive API docs for local development only
uv run uvicorn vmt_intelligence.api.app:app --host 127.0.0.1 --port 8765
```

- `GET /health` is public and returns process health only.
- Interactive OpenAPI docs are disabled by default; set `VMT_API_DOCS=1` only in a trusted development environment.
- `GET /ready` requires bearer authentication and checks Ollama plus the embedding model.
- `GET /v1/capabilities` lists implemented interfaces and optional integrations.
- `POST /v1/retrieve` accepts `{"query":"...","top":5}`.
- `POST /v1/query` accepts `{"question":"...","top":5,"max_output":1200}`.
- `POST /v1/documents` accepts multipart uploads and requires the admin bearer token.
- `GET /v1/documents` lists metadata; `GET /v1/documents/{id}` retrieves one record.
- `GET /v1/documents/{id}/versions` lists retained versions; `POST /v1/documents/{id}/versions` uploads a new version (admin only).
- `GET /v1/documents/jobs` lists durable ingestion jobs (admin only).
- `POST /v1/documents/{id}/retry` retries failed ingestion; `POST /v1/documents/{id}/archive` archives the record.
- `POST /v1/documents/refresh` requires the admin bearer token and accepts `{"force":false}`.

Use `Authorization: Bearer <token>` on protected endpoints. The upload route is admin-only; metadata listing is available to authenticated API clients. The background worker retries transient failures up to three attempts with backoff. If
`VMT_API_TOKEN` is missing, protected routes return 503 instead of becoming
open. The refresh route uses `VMT_API_ADMIN_TOKEN` (falls back to the API token
only if no separate admin token is configured). Unauthenticated mode is only
available by explicitly calling `create_app(allow_unauthenticated=True)` in
isolated tests; it is not enabled by the module-level production app.

Keep the API bound to loopback unless it is behind TLS, authentication,
network-level access controls and a production ASGI deployment. Do not expose
Ollama's port 11434 publicly. The API currently has a single shared index and
does not provide tenant isolation or per-user document permissions. Owner and
classification fields are descriptive metadata, not access-control identities.
The background worker is single-host and uses a durable SQLite queue.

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
- MCP exposes read-only document search and source listing.
- faster-whisper defaults to CPU/int8.
- OCR rasterization, TTS and video frame decoding require explicitly configured adapters.

## Retrieval evaluation

Create `eval/questions.jsonl` with labelled source filenames, then use
`load_cases` and `evaluate_retrieval` from
`vmt_intelligence.engines.evaluation` with `RAGEngine.retrieve`. Metrics
include hit rate, MRR, recall@k and precision@k. They measure source retrieval,
not answer faithfulness, legal correctness or citation entailment. RAGAS and
DeepEval require a curated gold dataset and answer-level evaluation pipeline.

## Security and operations

- The API's protected routes fail closed when no token is configured.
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
