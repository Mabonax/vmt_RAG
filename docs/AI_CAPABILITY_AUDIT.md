# VMT Intelligence AI Capability Audit

**Audit date:** 13 December 2026  
**Audited branch:** `codex/document-lifecycle-ingestion`  
**Audited commit:** `3535e09d7a2e26a93614350318653160153b96d9`  
**Scope:** AI runtime, RAG, function calling, multimodal capabilities, tool ecosystem, orchestration and test readiness. ERP/business-system integrations are deliberately excluded from this phase.

## 1. Executive assessment

VMT Intelligence already contains a meaningful set of AI foundations: an Ollama client, local model router, hybrid RAG engine, document lifecycle and retrieval ACLs, a bounded function-calling loop, tool interfaces, speech/vision/OCR/video/voice abstractions, evaluation helpers, a LangGraph workflow and a read-only MCP server.

The primary architectural gap is **integration and operational readiness**. Several modules are standalone abstractions, not wired into the authenticated application API or registered as callable functions. The current `/v1/query` path performs retrieval-augmented answering but does not invoke the `Agent` loop. There are no production web-search, weather, exchange-rate or general live-information providers. Several modality modules depend on injected backends and are not exposed as end-to-end API capabilities.

The platform should therefore be treated as an **AI capability foundation with partial modality adapters**, not yet as a fully tool-enabled multimodal assistant.

### Overall status

| Area | Current state | Audit assessment |
|---|---|---|
| Local inference | Ollama chat, embeddings, model listing | Implemented foundation |
| Model routing | Capability defaults and installed-model check | Partial; not a general runtime registry |
| Streaming | Ollama streaming generator | Partial; not exposed as API streaming |
| RAG | SQLite index, embeddings, hybrid retrieval, evidence and citations | Implemented foundation |
| Document lifecycle | Registry, queue, versions, archive, ACL | Implemented; retain and protect |
| Function calling | Bounded Ollama tool loop and registration | Partial; not connected to API |
| Tool catalogue | Browser, database, filesystem, sandbox interfaces | Partial; no unified registration |
| Internet search | HTTPS allowlisted fetch interface only | Missing as a search capability |
| Weather / FX / live data | No providers found | Missing |
| Speech-to-text | Engine and optional faster-whisper adapter | Partial; backend optional, no API route |
| Vision | Ollama image input adapter | Partial; no API route or verified configured VLM |
| OCR | Page-aware extraction with injected OCR and PDF renderer | Partial |
| Video | Timestamp sampling and injected frame/audio callbacks | Partial |
| Text-to-speech | Backend protocol and output validation | Partial; no backend configured |
| Knowledge graph | In-memory entity/relation graph | Partial; no persistent graph service integration |
| Workflow orchestration | Optional LangGraph retrieve-answer-verify | Partial; not general agent orchestration |
| MCP | Read-only local knowledge search and source listing | Partial |
| Code execution | Fail-closed sandbox interface | Not operational |
| Evaluation | Retrieval metrics and export helpers | Partial; no complete answer-level quality gate |

## 2. Repository inventory and reuse map

### Runtime and inference

- `vmt_intelligence/models/ollama_client.py`
  - Reuse as the current Ollama transport adapter.
  - Supports model listing through `/api/tags`, embeddings, non-streaming chat with tool schemas, and streaming text fragments.
  - Gaps: no general provider protocol, no token/time metrics contract, no model load/unload/resource policy, and no API-level streaming integration.
- `vmt_intelligence/models/model_router.py`
  - Reuse as the seed for capability-aware routing.
  - Current defaults cover chat, embedding, query rewrite, reasoning, vision, speech-to-text and text-to-speech.
  - Gaps: only resolves a configured model name against an installed-name set; does not inspect model capabilities, VRAM, context size or model metadata.
- `vmt_intelligence/api/app.py`
  - Existing authenticated API, readiness, rate limiting, principal mapping and document routes should remain the application boundary.
  - `/v1/query` is currently a RAG question-answering endpoint, not a general agent endpoint.
  - `/v1/capabilities` reports adapter names, but this should not be interpreted as proof that adapters are configured or callable.

### Retrieval and document knowledge

- `vmt_intelligence/engines/rag.py`: retain as the canonical retrieval engine; inspect its retrieval/index internals before changing them.
- `vmt_intelligence/documents/lifecycle.py`: retain document registry, ingestion jobs, versioning, archive and ACL lifecycle.
- Retrieval ACL filtering is applied before ranking and evidence construction in the API query/retrieval path. New tool functions must use the authenticated principal and this same ACL-aware retrieval path; do not create a second unrestricted document search path.
- `vmt_intelligence/engines/evaluation.py`: reuse retrieval metrics and JSONL export. Extend with answer grounding, citation entailment, tool-call correctness and modality-specific tests.

### Agent and tools

- `vmt_intelligence/engines/agent.py`
  - Existing `ToolSpec`, JSON schema exposure, function registration, basic argument checks, bounded rounds, per-round call limit, result truncation and optional approval callback are valuable and should be extended rather than replaced.
  - Gaps: no application API integration, no built-in tool catalogue, no persistent audit record, no per-tool timeout/isolation, shallow JSON Schema validation, no tool-level principal policy, and no streaming agent loop.
  - Tool approval is only effective when the host supplies a trustworthy callback. The default behavior for approval-required tools is deny.
- `vmt_intelligence/tools/browser.py`: URL fetch abstraction only; requires injected backend and exact allowlisted HTTPS host. It is not internet search.
- `vmt_intelligence/tools/database.py`: bounded read-only SQLite query tool; retain as a constrained tool, with database-specific allowlists and principal policy before exposure.
- `vmt_intelligence/tools/filesystem.py`: root-confined list/read tool; retain, but do not expose broad filesystem access by default.
- `vmt_intelligence/tools/sandbox.py`: deliberately fail-closed. No isolated executor is configured; do not advertise code execution as available.
- `vmt_intelligence/mcp_server.py`: optional stdio MCP server with two read-only knowledge tools. It is not currently a general MCP client or a universal external-tool gateway. Review identity/ACL expectations before exposing it outside a trusted local process.

### Multimodal engines

- `engines/speech.py` + `engines/adapters/faster_whisper.py`: reusable speech-to-text contract and optional local backend. faster-whisper is optional and defaults to CPU/int8. No public API route is wired.
- `engines/vision.py`: image-to-Ollama adapter. Requires a configured vision-capable model and is not wired to the API. Model capability must be verified rather than inferred from a model name.
- `engines/ocr.py`: page-aware OCR contract with native PDF text preference. Image OCR and blank-page OCR require injected backend; PDF OCR additionally requires a page renderer.
- `engines/video.py`: bounded timestamp sampling and injected frame describer/transcriber/OCR callbacks. It does not itself decode video frames or extract audio.
- `engines/voice.py`: validated TTS output contract; requires an injected backend.
- `engines/graph.py`: in-memory graph structure and traversal; no persistent graph storage or extraction pipeline.
- `orchestration/langgraph_workflow.py`: optional retrieve-answer-verify workflow accepting host callbacks. It is not yet a general-purpose tool-using agent runtime.

### Test coverage observed in repository tree

Existing test modules include API, document lifecycle, evaluation, models, multimodal adapters, RAG, reranking and runtime configuration. The multimodal adapter test specifically exercises faster-whisper with an injected fake model. No dedicated test modules were found for the agent tool loop, browser/database/filesystem/sandbox tools, vision, OCR, video, voice, MCP server or LangGraph workflow. CI passing therefore does not establish live model/provider functionality for those components.

## 3. Main gaps to close

1. **Agent integration:** the tool-calling loop is not connected to an authenticated chat/agent endpoint.
2. **Tool registry:** no central catalogue that discovers tools, filters them by principal/capability, supplies schemas to the model and records executions.
3. **External live-data providers:** no actual search engine, weather or exchange-rate provider exists.
4. **Capability truthfulness:** `/v1/capabilities` should distinguish implemented, configured, available and tested states.
5. **Model capability discovery:** installed tags are not enough to establish support for tools, vision, context size or resource requirements.
6. **Streaming:** the transport can stream plain chat fragments, but there is no streaming agent/tool execution contract or API event stream.
7. **Security and isolation:** per-tool authorization, network egress policy, SSRF controls, timeouts, quotas, approval workflow and persistent audit events need a unified policy layer.
8. **Multimodal operational wiring:** speech, vision, OCR, video and TTS need configured backends, API routes, validation and real acceptance tests.
9. **Evaluation:** retrieval metrics alone do not measure answer faithfulness, citation validity, tool selection, tool execution correctness or multimodal quality.
10. **Operations:** model/GPU resource management, concurrency budgets, provider health, retries and observability need to be first-class runtime services.

## 4. Target architecture

Keep the existing FastAPI application and document lifecycle as the service boundary. Add a modular runtime and tool layer; do not replace the RAG engine or create parallel document storage.

```text
vmt_intelligence/
  runtime/
    providers/             # Ollama first; future local providers behind protocol
    model_registry.py      # model metadata and declared capabilities
    model_router.py        # task/capability and resource-aware routing
    resource_manager.py    # bounded concurrency, keep-alive and budgets
  agents/
    agent.py               # adapt existing bounded tool loop
    orchestrator.py        # request lifecycle, model/tool turns
    conversation.py        # bounded conversation state
  tools/
    registry.py            # registration, discovery and schema publication
    policy.py              # principal, risk, approval and egress policy
    executor.py            # validation, timeout, result limits and audit
    web/                   # search, fetch, extract
    live_data/              # weather, time, FX and other providers
    knowledge/              # ACL-aware RAG and graph tools
    documents/              # document operations under existing ACL rules
    vision/
    audio/
    video/
    computing/
    external/               # later approved integrations
  engines/                  # reuse current RAG and modality engines
  orchestration/            # optional LangGraph workflows
```

### Architectural rules

- The model proposes a tool call; the host registry and policy decide whether it may run.
- Never execute arbitrary model-generated Python, shell, SQL writes or URLs.
- Validate tool arguments against full JSON Schema, including nested fields, bounds and enums.
- Every tool has a stable name, description, schema, capability group, risk class, required permissions, timeout, result-size limit and audit metadata.
- Filter tool availability by authenticated principal and task. Never trust a principal ID supplied in model arguments.
- Require explicit human approval for consequential actions such as sending messages, modifying records, deleting files, payments or external submissions.
- Use allowlisted providers and controlled outbound network access. Protect against SSRF, redirects to private addresses, DNS rebinding, oversized responses and prompt injection in retrieved web content.
- Tool outputs are untrusted data. Keep them separate from system instructions and include source/time metadata where applicable.
- Keep external providers optional and configuration-driven; core local inference and local RAG must still work without internet access.
- Do not make LangChain/LangGraph a mandatory dependency for simple tool execution. Use the existing bounded loop for direct calls; adopt LangGraph when durable multi-step state, branching, retries or human checkpoints justify it.

## 5. Recommended function catalogue

### Initial release: read-only and low-risk

| Function | Group | Description | Provider / reuse |
|---|---|---|---|
| `web_search` | Web | Search public web and return ranked snippets/URLs | Add search-provider adapter |
| `web_fetch` | Web | Fetch and extract a public HTTPS page | Extend BrowserTool with SSRF-safe fetcher |
| `news_search` | Web | Search recent news with dates/sources | Search provider |
| `get_weather` | Live data | Current conditions for a location | Weather provider adapter |
| `get_weather_forecast` | Live data | Forecast for a location and date range | Weather provider adapter |
| `get_current_time` | Utilities | Local time for an IANA timezone | Standard library/timezone database |
| `convert_currency` | Utilities | Convert an amount using dated FX rates | FX provider adapter |
| `calculate` | Utilities | Safe arithmetic expression evaluation | Restricted parser; never eval |
| `convert_units` | Utilities | Convert supported physical units | Unit conversion library or explicit tables |
| `search_knowledge_base` | Knowledge | Search only sources ACL-accessible to current principal | Existing RAG + DocumentStore ACL |
| `read_document` | Documents | Read an authorised registered document | Existing lifecycle and ACL |
| `analyse_image` | Vision | Ask a VLM about an uploaded image | Existing VisionEngine |
| `extract_image_text` | Vision | OCR an image | Existing OCREngine + configured backend |
| `transcribe_audio` | Audio | Transcribe uploaded audio with timestamps | Existing SpeechEngine |
| `analyse_video` | Video | Describe sampled frames and optional transcript | Existing VideoEngine plus real decoder |

### Second release: analytical and workflow tools

- `summarise_document`, `compare_documents`, `extract_tables`, `extract_entities`
- `analyse_csv`, `analyse_dataframe`, `generate_chart`
- `search_knowledge_graph`, `trace_relationships`
- `generate_speech`
- `research_topic`, which orchestrates search, fetch, source comparison and a cited synthesis
- `execute_python`, only after a real isolated sandbox, quotas, filesystem/network restrictions and approval policy exist

### Later release: write/action tools

- `send_email`, `create_calendar_event`, `create_task`, `create_notification`
- `write_file`, `update_document_metadata`, `call_approved_api`

These require explicit user approval, scoped credentials and durable audit logs. Application/ERP integrations are outside the current AI-first scope and should be considered only after core capabilities are reliable.

## 6. Phased implementation roadmap and acceptance criteria

### Phase 0 — Baseline and capability truthfulness

**Work**
- Preserve current branch and PR #5; do not merge it as part of this work.
- Add a machine-readable capability status model: `implemented`, `configured`, `available`, `tested`, with reason and optional provider/model details.
- Replace optimistic static adapter labels in `/v1/capabilities` with truthful status reporting.
- Add baseline tests for existing agent and tool contracts before refactoring.

**Acceptance**
- API reports an unconfigured vision/speech/TTS backend as unavailable, not ready.
- Tests prove capability states change correctly when optional packages/providers are missing or configured.
- Existing RAG, lifecycle and ACL tests remain unchanged and pass.

### Phase 1 — Unified tool registry and secure agent API (highest priority)

**Work**
- Adapt existing `Agent` to a central registry and policy/executor.
- Add authenticated `POST /v1/agent` (or a versioned chat route) with question, conversation context and optional tool-group restrictions.
- Supply only tools authorised for the request principal.
- Add structured tool-call/result events, per-tool timeout, concurrency and output limits, and persistent redacted audit events.
- Keep current `POST /v1/query` as a predictable RAG-only endpoint.
- Add explicit approval handshakes for approval-required tools; do not treat an in-process callback as a complete user approval UX.

**Acceptance**
- A fake model requests a registered tool; host validates, executes and returns its result; model produces a final answer.
- Unknown tools, malformed JSON, invalid nested arguments, too many calls, oversized results and timeouts are rejected safely.
- Parallel calls are bounded and do not bypass per-tool policies.
- A principal cannot discover or invoke tools outside its grants.
- Approval-required tools cannot execute without a recorded approval.
- Audit log records actor, tool, request ID, status, timing and redacted arguments/result metadata.
- Existing RAG endpoint behavior and document ACL isolation remain intact.

### Phase 2 — Internet search and live-data functions

**Work**
- Introduce provider protocols for search, page extraction, weather and FX.
- Implement `web_search`, `web_fetch`, `news_search`, `get_weather`, `get_weather_forecast`, `get_current_time`, `convert_currency`, `calculate` and `convert_units`.
- Add caching, provider timeouts, source attribution, retrieval timestamps and provider health.
- Enforce outbound host policy, redirect validation, private-network blocking and response-size limits.

**Acceptance**
- Live integration tests can be run against configured providers; CI uses deterministic mocks.
- Search returns title, URL, snippet, provider and retrieval timestamp.
- Weather returns units, location and observation/forecast time.
- FX conversion returns rate date and source; stale data is clearly identified.
- No provider key is committed or returned to the model.
- SSRF and redirect-to-private-IP test cases are blocked.

### Phase 3 — Model runtime and streaming

**Work**
- Define provider protocol and model metadata/capability registry.
- Add model discovery and capability checks; support task-aware routing for chat, embeddings, reasoning and vision.
- Add bounded generation/embedding concurrency and configurable keep-alive/resource policy.
- Add API streaming for normal chat and agent events, including tool-start, tool-result, token and completion/error events.
- Capture duration, time-to-first-token and provider/model identifiers.

**Acceptance**
- Installed models are listed with configured capability declarations and verification status.
- Requests fail clearly when a model is missing or lacks the required capability.
- Streaming terminates with an explicit completion/error event and handles disconnects.
- Concurrency limits prevent uncontrolled simultaneous model loads.
- Live Ollama smoke tests verify chat, embeddings, tool calls and streaming with the actual installed models.

### Phase 4 — Operational multimodal APIs

**Work**
- Wire VisionEngine, OCREngine, SpeechEngine and VideoEngine into authenticated upload/analysis routes.
- Configure and test local VLM, OCR backend, PDF page renderer, faster-whisper and video decoder.
- Add a TTS backend only when a suitable local backend and deployment requirements are selected.
- Connect extracted transcripts, OCR text and frame descriptions to a unified ingestion/retrieval pipeline with source provenance.

**Acceptance**
- Image Q&A returns model and input provenance.
- OCR returns page/region provenance where available and distinguishes native PDF text from OCR.
- Speech transcription returns language, timestamps and segments.
- Video analysis returns frame timestamps and optional transcript.
- Upload limits, MIME validation, resource limits and malformed media tests pass.
- Live tests run against actual configured local backends; optional missing backends report unavailable.

### Phase 5 — Evaluation, reliability and advanced orchestration

**Work**
- Add a curated test corpus for RAG answers, citations, tool selection, tool arguments, tool outcomes and multimodal tasks.
- Add answer faithfulness/citation evaluation and tool-use success metrics.
- Add multi-step research workflow with source comparison and verification.
- Introduce LangGraph only for workflows requiring state, branching, retries or human checkpoints.
- Add operational dashboards/metrics and documented recovery procedures.

**Acceptance**
- Regression suite measures retrieval quality, answer grounding, citation correctness, tool selection/execution and latency.
- Multi-step workflows have bounded steps, retry policies and persisted state.
- Evaluation results are versioned and reproducible.
- Failures in optional providers do not break local RAG or local inference.

## 7. Minimum test matrix

| Test domain | Required cases |
|---|---|
| Agent loop | No tool call, one call, sequential calls, parallel calls, max rounds, malformed call |
| Schema validation | Required fields, unknown fields, nested objects, enums, bounds, type coercion rejection |
| Permissions | Tool hidden from principal, invocation denied, ACL-aware RAG tool |
| Approval | Denied by default, approved action, expired/replayed approval |
| Network | Invalid scheme, disallowed host, redirect, private IP, DNS/SSRF protections, oversized response |
| Providers | Timeout, rate limit, malformed payload, stale response, provider unavailable |
| Runtime | Missing model, unsupported capability, streaming error, model contention, cancellation |
| Vision/OCR | Invalid image, oversized image, missing VLM, native PDF text, scanned page, missing renderer |
| Audio/video | Invalid media, long media, missing backend, timestamp validation, frame cap |
| Security | Prompt injection in web/document/tool output, secret redaction, request isolation |
| Regression | Existing API auth, document lifecycle, ACL retrieval isolation, RAG citations |

## 8. Risks and deployment boundaries

- The current API principal model is bearer-token-to-principal mapping, not institutional SSO or general multi-tenant identity.
- The document queue and index remain single-host SQLite/in-process components.
- Existing document ACL filtering must be reused by any knowledge tool.
- The current browser interface is not a hardened web-search implementation.
- The current sandbox has no isolated backend; do not enable command execution.
- MCP server tools should be treated as local read-only functionality until access-control expectations are explicitly addressed.
- Live provider/model acceptance has not been established by ordinary unit tests.
- The user's local RTX 3060 has 6 GB VRAM; runtime concurrency, model quantisation, CPU fallback and unload/keep-alive behavior must be measured against actual deployment hardware.
- Keep the existing family-agreement PDF and its history untouched; it is not part of this audit or implementation scope.

## 9. Immediate next engineering milestone

**Implement Phase 1: Unified Tool Registry and Secure Agent API.**

Do not begin by adding dozens of providers. First make the existing agent foundation usable, observable, permission-aware and testable through the API. Then add the initial read-only web/live-data functions and wire modality engines in later phases.

The first deliverable should include:
1. Central tool registry and schema validation.
2. Per-tool policy, timeouts, result limits and audit.
3. Authenticated agent endpoint separate from RAG-only `/v1/query`.
4. ACL-aware knowledge search tool.
5. Deterministic tests using a fake Ollama client.
6. A live Ollama acceptance script for the actual installed model set.

**No ERP integration work is included in this roadmap.**
