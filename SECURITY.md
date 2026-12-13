# Security policy

## Supported deployment boundary

VMT Intelligence is local-first software. The HTTP API is intended to run on
loopback or behind a trusted TLS reverse proxy. Protected routes require
bearer authentication. Administrative document refresh uses a separate token
when configured. Ollama must not be exposed to untrusted networks.

## Sensitive documents

Never commit private source documents, identity documents, agreements,
medical records, client files, credentials or extracted indexes. Keep them in
the ignored local `documents/` and `.rag_index/` directories. Public test
fixtures must be synthetic and contain no personal information.

The repository history may retain files that were committed before ignore
rules were added. Removing a file in a later commit does not erase previous
Git objects or public clones. If sensitive material has been published,
remove it from the current branch and coordinate a history purge, then rotate
any exposed credentials. Treat the material as disclosed until that work is
complete.

## Deployment checklist

- Configure distinct high-entropy `VMT_API_TOKEN` and `VMT_API_ADMIN_TOKEN`.
- For multiple users/teams, configure `VMT_API_PRINCIPALS` with unique bearer tokens mapped to stable principal IDs; never accept caller-supplied principal headers.
- Grant document access explicitly through `allowed_principals` or the administrative ACL endpoint. Existing registry records receive no automatic grants after ACL migration and must be reviewed/granted deliberately.
- Verify retrieval isolation with separate principals before importing confidential documents.
- Keep port 8765 bound to loopback unless a TLS gateway and firewall protect it.
- Keep Ollama's API private and restrict the Docker-to-host route.
- Use private, encrypted storage and backups for documents and SQLite indexes.
- Restrict document filesystem permissions and operational access.
- Disable interactive API docs in production with `VMT_API_DOCS=0`.
- Monitor health/readiness, disk space, model availability and backup success.
- Avoid logging prompts, retrieved passages, bearer tokens or model output.
- Test restore, key rotation, model upgrades and index rebuilds before rollout.

## Reporting

Do not publish security-sensitive reports as public issues. Contact the
repository owner through a private channel with a reproducible description.
