# Document registry and ingestion lifecycle

## Document record

Every uploaded source receives an immutable document ID and a managed storage
directory. The registry stores filename, relative path, media type, byte size,
SHA-256 checksum, owner label, classification label, description, current
version, timestamps and lifecycle status.

Owner and classification are descriptive metadata; they are not authorization
identities. Read access is granted separately through document ACL records.
API bearer tokens are mapped to principal IDs using `VMT_API_PRINCIPALS`, a
JSON object whose keys are secrets and values are stable principal IDs. The
legacy single-token configuration maps `VMT_API_TOKEN` to the `default`
principal when no mapping is supplied. Do not
send a principal ID in a caller-controlled header.

The retrieval API resolves the bearer token to a principal, loads only that
principal's ACL-granted documents in the `indexed` state, and passes those
source paths into the retriever. Semantic ranking and BM25 ranking both run
only over this filtered subset. An empty permission set returns no passages.
This filtering occurs before evidence is assembled or sent to the language
model. Document metadata and version history are also filtered by ACL.

Only documents created in the managed registry are eligible for API retrieval. Files placed manually in the filesystem ingestion directory remain available to the local CLI, but are deliberately excluded from authenticated API retrieval until registered and granted. This prevents unowned files from bypassing the ACL.

The document status is part of the retrieval gate. New uploads, version
replacements, processing documents, failed documents and archived documents
are excluded immediately. A version becomes searchable again only after the
worker has refreshed the index and marked the new version indexed. Archiving
revokes retrieval eligibility before index refresh, so stale passages cannot
be returned during the refresh window.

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
- `GET /v1/documents/{id}/acl` and `PUT /v1/documents/{id}/acl`: administrative ACL management.
- `GET /v1/documents/jobs`: administrative job queue view.
- `POST /v1/documents/{id}/retry`: retry a failed document.
- `POST /v1/documents/{id}/archive`: archive the current document and refresh the index.
- `POST /v1/documents/refresh`: manual full index refresh.

Uploads accept an `allowed_principals` comma-separated field (default `default`). ACL changes require the administrative token. API tokens map to principals via `VMT_API_PRINCIPALS`, for example `{\"token-a-long-secret\":\"records-team\",\"another-long-secret\":\"finance-team\"}`. Uploads are streamed in 1 MiB blocks, hashed during transfer and capped at
100 MiB. Supported formats are TXT, Markdown, CSV, PDF, DOCX, HTML, JSON and
XML. File extensions are checked; parsers still validate the actual content.
