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
- A private directory for source documents and backups.

## Prepare

1. Copy `.env.example` to `.env`.
2. Replace both tokens with different high-entropy secrets. For example,
   generate them with a password manager or a cryptographically secure
   generator. Do not commit `.env`.
3. Ensure the `documents/` directory contains only files intended for this
   service. The container mounts it read/write for authenticated document uploads; archived versions are stored separately.
4. Confirm the configured Ollama model tags match `ollama list`.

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
- The authenticated upload API writes to the document mount and archives to a separate mount. The durable job queue is stored with the SQLite metadata database. A single-host worker runs by default for the module-level API app.\n- Source documents are mounted read-only; index data lives in the named
  `vmt-index` Docker volume.
- Back up source documents and the index volume together. Test restore to a
  clean host before relying on backups.
- For index rebuilds, use the admin token on
  `POST /v1/documents/refresh` with `{"force":true}`.
- Monitor container health, disk space, Ollama availability, model memory and
  request latency. Avoid collecting prompts or retrieved document text in logs.
- Update dependencies and base images on a planned cadence; scan and rebuild
  images, then test against a staging corpus before rollout.
- Keep one worker while the service shares one in-process SQLite-backed engine.
  Do not scale replicas until storage and concurrency are redesigned.

## Current deployment boundary

There is no end-user identity integration, tenant isolation, per-document ACL,
distributed rate limiter, background ingestion queue, backup automation,
automatic OCR pipeline or end-to-end multimodal indexing yet. Do not deploy
this configuration as a shared public multi-tenant service.
