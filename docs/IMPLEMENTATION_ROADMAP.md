# Production readiness roadmap

## Implemented in this branch
- Local RAG with incremental SQLite indexing, hybrid BM25/vector retrieval and citation IDs.
- Protected FastAPI endpoints with fail-closed bearer authentication.
- Separate administrative token for document refresh.
- In-process request rate limiting, request IDs, no-store response headers.
- Serialized access to the shared SQLite-backed engine.
- Authenticated readiness check and local model availability validation.
- Container build and loopback-only Compose exposure with read-only root filesystem.
- Retrieval metrics, reranking, Docling, LangGraph, MCP and faster-whisper adapters.
- CI unit tests, including API security tests using simulated model clients.

## Still required before production
1. **Data governance:** remove private documents from public repository history; define retention, deletion, access, and backup policies.
2. **Identity and tenancy:** integrate real user authentication/authorization and per-tenant document ACLs before multi-user use.
3. **Network security:** TLS reverse proxy, firewall rules, secrets manager, host-level Ollama network restrictions.
4. **Durability:** SQLite WAL/backup/restore procedures; test corruption recovery and index rebuilds.
5. **Observability:** structured operational logs without document content, metrics export, alerting, disk and model health.
6. **Retrieval quality:** labelled benchmark corpus, reranking integrated into the retrieval pipeline, citation entailment and answer evaluation.
7. **Multimodal ingestion:** wire Docling and OCR into canonical page-aware indexing; add frame extraction, audio transcripts and source/time provenance.
8. **Operational validation:** real Ollama model tests on target hardware, load tests, concurrency tests, dependency/security scanning.
9. **Release management:** pinned and audited dependencies, signed/versioned releases, rollback and migration procedures.

## Important limitations
- The API's bearer tokens are service-level credentials, not user identities or tenant ACLs.
- The rate limiter is in-process and resets on restart; use a gateway/shared limiter for multi-worker deployments.
- The API uses a single SQLite index and one worker; it is not a multi-tenant architecture.
- Reranking is available as an adapter but is not automatically invoked by the existing RAG query path.
- Docling conversion and OCR backends are not yet part of the canonical index refresh.
- Retrieval evaluation currently measures labelled source retrieval, not answer correctness.
- Real-model/GPU acceptance and load tests must be run on the target deployment.
