# VMT Intelligence — Enterprise AI Readiness Audit

**Assessment date:** 14 December 2026  
**Repository reviewed:** `Mabonax/vmt_RAG`  
**Scope:** Current repository implementation, tests, CI workflow, deployment configuration and documented operating boundaries.  
**Assessment type:** Engineering readiness review; not a penetration test, formal compliance certification, legal opinion or live institutional acceptance test.

## Executive assessment

VMT Intelligence has moved beyond a basic RAG prototype. The repository contains a substantial local-first AI application foundation: hybrid retrieval, evidence/citation handling, managed document lifecycle and access controls, agent/tool execution, multimodal adapters, an MCP client and governance registry, optional institutional JWT/JWKS identity, Vault credential resolution, egress policy hooks, invocation telemetry and an administrative governance console.

The platform is best classified as an **advanced prototype / controlled-pilot foundation (approximately Level 2 of a five-level maturity model)**. It is **not yet an enterprise production service**. The most important remaining work is not adding more model features; it is closing data exposure, tenancy, security enforcement, multi-host reliability, operational recovery, evaluation and institutional acceptance gaps.

The maturity level is a qualitative engineering judgement, not a percentage-complete calculation. Capabilities are uneven: MCP governance is comparatively mature, while operational assurance and data governance remain materially behind.

## Immediate critical finding

### P0 — Potentially sensitive document tracked in a public repository

The reviewed Git tree contains an agreement-like PDF under the repository's `documents/` directory. The repository is publicly accessible, and `SECURITY.md` explicitly prohibits committing private agreements and client documents.

- Do not assume deleting the file in a new commit is sufficient.
- Confirm immediately whether the tracked document contains real personal, family, client or institutional information.
- If it is real or cannot be confidently classified as synthetic, treat it as disclosed: remove it from the working tree, purge it from all Git history using a coordinated history rewrite, review forks/clones and repository caches where possible, and notify affected parties through the applicable incident process.
- Rotate any credentials or secrets that may have appeared in repository history.
- Keep synthetic fixtures only; add CI checks that reject non-allowlisted files in `documents/`.

This finding blocks a production-readiness claim until resolved. The audit deliberately does not reproduce or inspect the document contents.

## Maturity model

| Level | Meaning | Evidence required |
|---|---|---|
| 1 — Prototype | Core AI workflow works in a developer environment | Repeatable local run and basic tests |
| 2 — Controlled pilot | Access controls and operational boundaries exist; limited users and controlled data | Pilot threat model, monitored deployment, restore test and representative acceptance |
| 3 — Production | Secure, supportable service with measurable SLOs and recovery | Security validation, HA design, operational runbooks, evaluation gates and tested DR |
| 4 — Enterprise scale | Multi-team/tenant operation with policy, governance and platform integration | Multi-region/cluster resilience, centralized identity/policy/telemetry, lifecycle controls and independent assurance |
| 5 — Regulated/mission-critical assurance | Formal assurance and continuously evidenced control effectiveness | Independent audits, compliance mapping, continuous control monitoring and approved risk acceptance |

**Current position:** Level 2 foundation, with P0 data-handling remediation and multiple Level 3 controls outstanding.

## Capability assessment

Ratings are based on repository evidence, not vendor feature comparisons.

| Domain | Current assessment | Maturity | Main remaining work |
|---|---|---:|---|
| RAG and retrieval | Hybrid lexical/vector retrieval, citation IDs, evidence filtering and source ACLs exist | 3/5 | Representative corpus benchmarks, answer faithfulness, freshness, retrieval regression gates and scale testing |
| Document lifecycle | Managed ingestion queue, versions, archive and principal grants exist | 3/5 | Retention/deletion policies, legal hold, malware scanning, immutable provenance, restore drills and tenant boundaries |
| Agent runtime | Bounded tool loop and host-owned tool registry exist | 2.5/5 | Per-task budgets, cancellation, durable sessions, approval checkpoints, isolation and adversarial agent tests |
| Multimodal AI | Vision, OCR, speech, voice and video adapters exist | 2/5 | Canonical page/time provenance, ingestion pipeline integration, resource quotas and modality-specific evaluation |
| MCP interoperability | Streamable HTTP client and discovery are implemented | 2.5/5 | Institutional live-server acceptance, OAuth 2.1 protected-resource flow, scopes, pagination and protocol compatibility matrix |
| MCP governance | Server/tool approval, schema versioning, risk classes, grants, revocation and audit exist | 3.5/5 | Policy-as-code, separation of duties, tamper-evident audit export and cross-host coordination |
| Identity and access | Static principal mapping and optional JWT/JWKS with admin role exist | 2.5/5 | Full OIDC lifecycle, group/scope mapping, service identities, tenant isolation and identity-provider acceptance |
| Secrets management | Vault KV v2 resolver and token-file rotation support exist | 3/5 | Workload identity, short-lived credentials, Vault policy provisioning and rotation/failure drills |
| Network security | Exact host allowlist, optional DNS checks and HTTPS proxy configuration exist | 2.5/5 | Enforced host/container firewall, proxy bypass tests, DNS rebinding controls and egress telemetry |
| Resilience | SQLite same-host execution leases and per-server circuit breaker are being added in this phase | 2/5 | CI verification, lease renewal/fencing, multi-host backend, bounded retries for idempotent operations and chaos tests |
| Observability | Request IDs, persistent invocation events, JSON/Prometheus metrics and webhook alerts exist | 2/5 | Central logs, distributed traces, durable service metrics, SLO dashboards, alert ownership and alert-delivery monitoring |
| Evaluation and model governance | Retrieval/answer evaluation scaffolding and model routing exist | 2/5 | Curated institutional gold sets, hallucination/faithfulness gates, model/version registry, drift tests and human review |
| Deployment and release | Docker/Compose and CI test/build workflow exist | 2/5 | Signed images, SBOM, dependency/container scanning, staged promotion, rollback, secrets injection and production topology |
| Backup and disaster recovery | SQLite-backed stores and filesystem data paths exist | 1.5/5 | Consistent backup orchestration, encryption, off-site copies, RPO/RTO, restore validation and index rebuild runbooks |
| Governance and compliance | Technical controls and audit records exist | 2/5 | Data classification, retention, POPIA controls, DPIA/AI impact assessment, risk register, control owners and evidence collection |

## Implemented capabilities evidenced in the repository

### AI and knowledge layer
- Local-first model integration through Ollama and model routing.
- Hybrid BM25/vector retrieval and citation/evidence handling.
- Retrieval filtering against document access grants before evidence is supplied to the model.
- Managed document ingestion, versioning, archive lifecycle and background processing.
- Optional reranking, graph, speech, vision, OCR, voice and video adapters.
- Retrieval and answer-evaluation test scaffolding.

### Agent and tool layer
- Host-owned tool registry and bounded agent tool rounds.
- Tool permission checks, risk metadata and execution audit.
- MCP tools are not automatically trusted merely because a server advertises them.
- MCP server and tool approval are separate steps.
- Remote tool schema changes invalidate prior approval.
- Principal grants are rechecked at dispatch; revocation drains active execution within the supported coordination boundary.

### Institutional MCP layer
- SQLite server registry and discovery history.
- Immutable tool schema/description versions with hashes.
- Per-tool approval, risk classification and per-principal grants.
- Admin-only management API and browser console.
- Optional JWT/JWKS identity and Vault KV v2 secret resolution.
- Exact hostname allowlisting, optional DNS preflight and mandatory HTTPS proxy mode.
- Persistent invocation outcome/latency telemetry, Prometheus exposition and webhook alerts.
- Opt-in live Streamable HTTP interoperability test; no institution-provided production endpoint has been accepted in CI.

### Phase 5 additions under review
- Same-host, multi-process SQLite execution leases.
- Durable per-server circuit state with threshold, cooldown and one half-open probe.
- One-shot scheduled health monitor intended for cron, systemd or Kubernetes CronJob.
- No automatic retries for remote tool calls: ambiguous timeouts may follow a completed remote side effect, so retries require idempotency contracts.

## Highest-priority gaps and delivery order

### P0 — Resolve data exposure
1. Confirm and remediate the agreement-like PDF tracked in the public repository.
2. Purge sensitive material from Git history if confirmed; review clones/forks and rotate exposed credentials.
3. Add repository and CI guardrails preventing private source documents, local indexes, secrets and generated artifacts from being committed.

### P1 — Finish platform security
1. Implement tenant-aware data model and authorization boundaries; do not equate a principal with a tenant.
2. Complete institutional OIDC and MCP OAuth 2.1 protected-resource interoperability, including scope/audience enforcement and token lifecycle.
3. Enforce outbound policy at the host/container firewall and test proxy bypass and DNS rebinding scenarios.
4. Add tamper-evident audit export, security event retention and separation of duties.
5. Run SAST, dependency vulnerability scanning, secret scanning, container scanning and an independent penetration test.

### P1 — Production reliability
1. Complete CI validation of circuit breaker and scheduled health monitor.
2. Replace SQLite leases before multi-host operation with PostgreSQL advisory/row locks or a dedicated lease service with lease renewal and fencing tokens.
3. Add explicit idempotency contracts and safe retries only for operations proven safe to repeat.
4. Add service-level objectives, centralized telemetry, dashboards and actionable alert routes.
5. Add bounded concurrency, queue back-pressure, cancellation and graceful shutdown tests.

### P1 — Data and AI quality
1. Build an institution-specific evaluation corpus with labelled evidence, expected citations and human-reviewed answer criteria.
2. Gate releases on retrieval recall/precision, citation correctness, groundedness, refusal behaviour and prompt-injection resilience.
3. Integrate page-aware OCR/Docling and media timestamps into the canonical document index with source provenance.
4. Add model/version inventory, approved model policy, upgrade evaluation and rollback.

### P1 — Operations and recovery
1. Define RPO/RTO and backup ownership for documents, metadata, vector/lexical indexes, MCP registry, audit and configuration.
2. Implement encrypted backups and scheduled restore tests; document rebuild procedures for derived indexes.
3. Provide deployment profiles for development, single-host pilot and multi-host production.
4. Add release versioning, SBOM, image signing, staged rollout and rollback runbooks.

### P2 — Enterprise experience and administration
1. Tenant/team administration and delegated administration.
2. Policy-as-code for model access, data classes, tools, regions and retention.
3. Usage quotas, cost attribution, token/compute budgets and chargeback reports.
4. User feedback, human review queues and incident case management.
5. Admin dashboards for model health, retrieval quality, queue latency, data lifecycle and policy violations.

## Indicative remaining effort

These are engineering planning ranges, not contractual estimates. They assume one or two experienced engineers, working access to the institution's identity, infrastructure and security owners, and no major redesign of the existing RAG core.

| Workstream | Indicative effort | Notes |
|---|---:|---|
| P0 data exposure investigation/remediation | 1–3 days | Longer if incident response, notification or history/fork remediation is required |
| Tenant boundaries, OIDC and MCP OAuth 2.1 | 3–5 engineer-weeks | Requires IdP configuration and institutional group/scope decisions |
| Network/security hardening and independent validation | 2–3 engineer-weeks | Firewall/proxy work and penetration-test remediation may depend on external teams |
| Reliability, multi-host coordination, SLOs and DR | 2–4 engineer-weeks | PostgreSQL/dedicated lease backend, backups, restore drills and observability |
| AI evaluation, model governance and multimodal provenance | 2–3 engineer-weeks | Requires representative institutional data and human-reviewed gold sets |
| Release engineering and production acceptance | 1–2 engineer-weeks | SBOM/signing/scanning, staged deployment, runbooks and final acceptance |

**Planning total: approximately 10–16 focused engineer-weeks**, plus institutional provisioning, security review and acceptance lead time. With two engineers and responsive institutional stakeholders, this could translate to roughly 6–10 calendar weeks. A regulated or mission-critical deployment may take materially longer because formal assurance and governance approvals are not purely engineering tasks.

The critical path is: resolve P0 data handling → establish tenant and identity boundaries → enforce network and authorization policy → validate reliability/restore → pass institutional AI and security acceptance. Adding more models or agents is not on the critical path.

## Production acceptance gates

Do not declare the platform production-ready until all of the following have evidence:

- [ ] P0 repository data exposure resolved and history remediation completed where needed.
- [ ] Tenant isolation tests pass across retrieval, document APIs, agent sessions, caches and MCP grants.
- [ ] Institutional identity and OAuth/MCP authorization tested against a representative non-production IdP and MCP server.
- [ ] Firewall/proxy policy verified from inside the production container; direct egress bypass denied.
- [ ] Independent security testing completed; critical/high findings remediated or formally accepted.
- [ ] Retrieval and answer evaluation meets institution-approved thresholds on a representative corpus.
- [ ] Load, soak, concurrency and failure-injection tests meet agreed SLOs.
- [ ] Multi-host coordination backend and revocation semantics validated if multiple hosts are required.
- [ ] Encrypted backup and restore test demonstrates the approved RPO/RTO.
- [ ] Centralized monitoring, alert ownership, on-call process and incident runbooks are active.
- [ ] Release artifacts are versioned, scanned, signed and rollback-tested.
- [ ] Data classification, retention, deletion, privacy and AI risk controls are approved by institutional owners.

## Test and CI evidence

The preceding Phase 5 lease implementation passed GitHub Actions run #305 with 194 tests (one expected opt-in skip) and a production Docker build. The current Phase 5 head passed GitHub Actions run #328: 205 tests passed, one expected opt-in test skipped, and the production Docker build succeeded. Unit-test success and a container build do not replace live institutional interoperability, penetration testing, load testing or restore acceptance.

## Overall conclusion

VMT Intelligence already has a meaningful technical foundation and a stronger MCP governance layer than a typical early RAG application. It should be described as an **institutional AI platform foundation under controlled-pilot development**, not as a finished enterprise AI platform.

The shortest path to enterprise readiness is to prioritize data exposure and tenant/security boundaries, then operational reliability and recovery, and finally institutional evaluation and assurance. Adding more models or agent frameworks before these controls are complete would increase complexity without closing the principal enterprise risks.


## Reference frameworks for the institutional assurance programme

This assessment is informed by, but does not claim certification against, the following public frameworks and specifications:

- **NIST AI Risk Management Framework 1.0:** organize AI risk work across GOVERN, MAP, MEASURE and MANAGE, with risk assessment and improvement throughout the system lifecycle. <https://www.nist.gov/itl/ai-risk-management-framework>
- **OWASP GenAI Security Project — LLM Top 10 (2026):** use the current threat catalogue to structure testing for prompt injection, sensitive information disclosure, supply-chain weaknesses, data/model poisoning and excessive agency. <https://genai.owasp.org/>
- **Model Context Protocol Authorization specification (2026-07-28):** use the current HTTP authorization requirements as the interoperability target, including OAuth 2.1-based flows, protected-resource metadata discovery, audience-bound tokens and PKCE for authorization-code clients. <https://modelcontextprotocol.io/specification/2026-07-28/basic/authorization>

These references are engineering baselines. The institution must select its applicable legal, privacy, cybersecurity and sector-specific controls and formally approve the control mapping.
