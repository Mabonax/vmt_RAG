# Document registry and ingestion lifecycle

## Document record

Every uploaded source receives an immutable document ID and a managed storage
directory. The registry stores filename, relative path, media type, byte size,
SHA-256 checksum, owner label, classification label, description, current
version, timestamps and lifecycle status.

Owner and classification are descriptive metadata in this release. They are
not identity claims or authorization rules. All document listing currently
uses the shared authenticated API principal. Per-user ownership enforcement
and tenant isolation require the later identity/ACL phase.

## Version history

The first upload creates version 1. A new version must retain the original
file extension. The previous file is moved outside the active index tree to
`VMT_ARCHIVE/<document-id>/versions/vN/`; the replacement takes the active
document path and is queued for re-indexing. Version metadata retains each
version's checksum, size, media type and creation timestamp.

Version uploads are rejected while a document is actively processing or
after it has been archived. Existing versions are retained in the archive
directory; this release does not provide a restore-version endpoint yet.

## Lifecycle states

```text
uploaded -> queued -> processing -> indexed
                         |             |
                         v             v
                       queued       archived
                         |
                         v
                       failed -> admin retry -> queued
```

- `queued`: source stored and durable job created.
- `processing`: a worker has leased the job.
- `indexed`: searchable passages for the current version exist in the index.
- `failed`: retry budget exhausted or the parser produced no searchable text.
- `archived`: source moved outside the active document tree and index refreshed.

The worker retries transient failures up to three attempts with exponential
backoff. Failed jobs can be retried by an administrator. The SQLite queue is
durable across process restarts; the worker is currently a single-host worker
and should not be horizontally scaled.

## API

All routes require `Authorization: Bearer <token>`, except `/health`.
Uploads, version changes, retries, archives, job listing and index refresh
require the administrative token.

- `POST /v1/documents`: multipart fields `file`, `owner`,
  `classification` and `description`.
- `GET /v1/documents`: authenticated metadata list with status and pagination.
- `GET /v1/documents/{id}`: one document record.
- `GET /v1/documents/{id}/versions`: version history.
- `POST /v1/documents/{id}/versions`: multipart `file`, new version.
- `GET /v1/documents/jobs`: administrative job queue view.
- `POST /v1/documents/{id}/retry`: retry a failed document.
- `POST /v1/documents/{id}/archive`: archive the current document and refresh the index.
- `POST /v1/documents/refresh`: manual full index refresh.

Uploads are streamed in 1 MiB blocks, hashed during transfer and capped at
100 MiB. Supported formats are TXT, Markdown, CSV, PDF, DOCX, HTML, JSON and
XML. File extensions are checked; parsers still validate the actual content.
