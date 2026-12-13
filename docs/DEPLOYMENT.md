# Container deployment (single-host, single-tenant)

This is a deployment starting point, not a substitute for a TLS reverse proxy,
firewall policy, secrets manager or host security review.

## Host prerequisites

- Docker Engine with Compose plugin.
- Ollama installed on the host with the embedding and answer models pulled.
- The Ollama service must be reachable from the Docker bridge. On Linux this
  commonly means binding Ollama to the host bridge interface and restricting
  inbound TCP/11434 with the host firewall to the Docker bridge subnet only.
  Do not open 11434 to the LAN or internet.
- Private persistent directories for source documents and archived versions.

## Prepare

1. Copy `.env.example` to `.env`.
2. Replace both tokens with different high-entropy secrets. Do not commit `.env`.
3. For multi-principal access, set `VMT_API_PRINCIPALS` to a JSON object mapping unique bearer tokens to stable principal IDs, for example `{"long-token-for-records":"records-team","long-token-for-finance":"finance-team"}`. The legacy single-token setup maps `VMT_API_TOKEN` to `default`.
4. Ensure `documents/` and `document-archive/` are private directories.
5. Confirm configured Ollama model tags match `ollama list`.

The document directory is writable by the container because authenticated
uploads and version updates need to stage files. Do not mount it read-only.
The container root filesystem remains read-only; only document, archive and
index mounts are writable.

## Start

    docker compose -f compose.yaml build
    docker compose -f compose.yaml up -d
    docker compose -f compose.yaml ps
    docker compose -f compose.yaml logs --tail=100 vmt-intelligence

Interactive API documentation is disabled by default. Enable it only in a
trusted development environment.

The API is published only on host loopback at port 8765. Put a TLS reverse
proxy in front if remote access is needed. The in-process rate limiter is not
a multi-worker or multi-instance control.

## Verify

    curl http://127.0.0.1:8765/health
    curl -H "Authorization: Bearer $VMT_API_TOKEN" http://127.0.0.1:8765/ready

## Operations

- Uploads are stored under the document mount; archived versions are moved to
  the archive mount. Registry and queue metadata are stored in the index volume.
- Back up documents, archive and index volumes together. Test restores.
- Use the admin token for upload, version, ACL changes, archive, retry and refresh routes.
- Grant each document only to the principals that require it. Existing registry records have no implicit ACL grants after the ACL migration.
- Files manually copied into the filesystem ingestion directory are intentionally not available through the authenticated API until registered and granted.
- Monitor disk space, Ollama availability, model memory and request latency.
- Avoid logging prompts, source contents, bearer tokens or raw model outputs.
- Keep one API worker while the service shares one in-process RAG engine.
- Do not scale replicas until storage and concurrency are redesigned.

## Current deployment boundary

This remains a single-tenant, single-host service. Owner and classification
are metadata labels only; there is no end-user identity integration, tenant
isolation or document-level ACL enforcement. The ingestion queue is durable
SQLite with one background worker. There is no distributed queue, OCR
pipeline, automatic backup system or real-model/load acceptance test yet.
