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
2. Replace both tokens with different high-entropy secrets. For example,
   generate them with a password manager or a cryptographically secure
   generator. Do not commit `.env`.
3. For multiple principals, set `VMT_API_PRINCIPALS` to a JSON object mapping unique bearer tokens to stable principal IDs. The legacy single-token setup maps `VMT_API_TOKEN` to `default`.
4. Ensure `documents/` and `document-archive/` are private persistent directories. The document mount must be writable for authenticated uploads and version staging.
5. Confirm the configured Ollama model tags match `ollama list`.

## Start

    docker compose -f compose.yaml build
    docker compose -f compose.yaml up -d
    docker compose -f compose.yaml ps
    docker compose -f compose.yaml logs --tail=100 vmt-intelligence

Interactive API documentation is disabled by default. Enable `VMT_API_DOCS=1` only for trusted development environments.

The API is published only on host loopback at port 8765. Put a TLS reverse
proxy in front if remote access is needed. Configure that proxy to validate
identity and apply per-user rate limits; the application's simple in-process
rate limiter is not a multi-worker or multi-instance control.

## Verify

    curl http://127.0.0.1:8765/health
    curl -H "Authorization: Bearer $VMT_API_TOKEN" http://127.0.0.1:8765/ready

PowerShell:

    Invoke-RestMethod http://127.0.0.1:8765/health
    $headers = @{ Authorization = "Bearer $env:VMT_API_TOKEN" }
    Invoke-RestMethod http://127.0.0.1:8765/ready -Headers $headers

## Operations

- The core indexer accepts TXT, Markdown, CSV, PDF, DOCX, HTML, JSON and XML. Files larger than 100 MiB are rejected by the indexer.
- Source documents and archived versions use persistent host mounts; registry, queue and index data live in the named `vmt-index` Docker volume.
- Back up source documents and the index volume together. Test restore to a
  clean host before relying on backups.
- Use the admin token for upload, version, ACL changes, archive, retry and refresh routes.
- Grant documents only to the principals that require access. Existing registry records have no automatic grants after the ACL migration.
- Files manually copied into the filesystem ingestion directory are excluded from API retrieval until registered and granted.
- For index rebuilds, use the admin token on
  `POST /v1/documents/refresh` with `{"force":true}`.
- Monitor container health, disk space, Ollama availability, model memory and
  request latency. Avoid collecting prompts or retrieved document text in logs.
- Update dependencies and base images on a planned cadence; scan and rebuild
  images, then test against a staging corpus before rollout.
- Keep one worker while the service shares one in-process SQLite-backed engine.
  Do not scale replicas until storage and concurrency are redesigned.

## Current deployment boundary

The API now has token-to-principal mapping and per-document read ACLs enforced
before retrieval. It is still a single-tenant/single-host deployment with no
institutional SSO/user-directory integration, distributed rate limiter,
distributed queue, backup automation, automatic OCR pipeline or end-to-end
multimodal indexing. Do not expose it as a shared public multi-tenant service
without a further identity and isolation review.
