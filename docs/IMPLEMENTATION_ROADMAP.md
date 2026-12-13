# VMT Intelligence integration roadmap

## What this branch adds
- Optional FastAPI service for health, capabilities, retrieval, grounded query and index refresh.
- Labelled retrieval evaluation: hit rate, MRR, recall@k and precision@k.
- JSONL export suitable for RAGAS/DeepEval evaluation pipelines.
- Optional cross-encoder reranking, CPU by default to preserve GPU memory for Ollama.
- Optional Docling parser for PDF and Office documents.
- Optional LangGraph retrieve -> answer -> verify workflow.
- Optional read-only MCP tools for knowledge-base search and source listing.
- Optional faster-whisper adapter, CPU/int8 by default.
- Optional dependencies are isolated in requirements files so the base RAG install stays lightweight.

## Install
    uv sync
    uv run python -m unittest discover -s tests -v

    uv pip install -r requirements-api.txt
    uv pip install -r requirements-rerank.txt
    uv pip install -r requirements-docling.txt
    uv pip install -r requirements-agents.txt
    uv pip install -r requirements-evaluation.txt
    uv pip install -r requirements-mcp.txt
    uv pip install -r requirements-speech.txt

## API
    $env:VMT_DOCUMENTS = "documents"
    $env:VMT_INDEX = ".rag_index/index.sqlite3"
    $env:VMT_CHAT_MODEL = "granite4.2:8b-q3_K_M"
    $env:VMT_API_TOKEN = "replace-with-a-long-random-secret"
    uv run uvicorn vmt_intelligence.api.app:app --host 127.0.0.1 --port 8765

Routes:
- GET /health
- GET /v1/capabilities
- POST /v1/retrieve with query and top
- POST /v1/query with question, top and max_output
- POST /v1/documents/refresh

The API binds to loopback by default. Set a bearer token before non-loopback exposure.
Do not expose Ollama directly to untrusted networks.

## Retrieval evaluation
Create eval/questions.jsonl with one case per line:
    {"question":"Who was appointed caretaker?","relevant_sources":["The family agreement Ramogodu stand.pdf"]}
    {"question":"What is the stand number?","relevant_sources":["The family agreement Ramogodu stand.pdf"]}

Use load_cases and evaluate_retrieval from vmt_intelligence.engines.evaluation
with RAGEngine.retrieve. Metrics are labelled-source retrieval metrics, not
answer faithfulness, legal correctness or citation entailment.

## Reranking
CrossEncoderReranker can rerank the top 20 retrieved passages down to 5.
It is an explicit second stage and does not alter the existing CLI path.
Keep it on CPU on 6 GB GPUs unless profiling proves adequate headroom.

## Docling
DoclingParser converts a supported file into Markdown. This adapter is not
silently substituted into the existing indexer. Review the extracted output
and preserve page provenance before indexing it.

## LangGraph
build_research_graph accepts host-provided retrieve, answer and verify callables.
It does not grant models arbitrary filesystem, shell or network access.

## MCP
The optional stdio MCP server exposes only two read-only tools:
search_knowledge_base and list_indexed_sources.
Run it with:
    uv run python -m vmt_intelligence.mcp_server
Configure the MCP client to launch this command from the repository root.
The server reads the configured local document index and does not expose
filesystem writes, shell execution or arbitrary network access.

## Speech
FasterWhisperBackend lazily loads faster-whisper. The default is CPU/int8 to
avoid competing with local Ollama models for 6 GB of VRAM. Install the optional
dependency and inject the backend into SpeechEngine.

## Limits and next work
- Existing vision/OCR/speech/voice/video modules remain adapter-based; install and configure runtime backends explicitly.
- The API has no user/tenant authorization model. Keep it loopback-only until integrated with an authenticated host.
- The retrieval evaluator measures source-file hits only.
- Citation checks validate IDs, not claim entailment.
- Docling page-level output is not yet wired into the SQLite index.
- Add local PaddleOCR and OpenCV frame adapters, then integrate multimodal extraction into indexing.
- Add persistent vector-store abstraction and answer-level RAGAS/DeepEval evaluation with a curated gold dataset.
