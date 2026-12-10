# VMT Intelligence

A reusable, local-first Python project for document retrieval and optional
vision, OCR, speech, voice and video experiments. Ollama stays at
`127.0.0.1:11434` by default. Capability integrations are injected explicitly,
so installing the core does not pull in heavyweight model runtimes.

## Requirements
- Windows 10/11, Linux or macOS
- uv and Python 3.11+ (3.12 recommended)
- Ollama running locally
- Your installed models:
  - nomic-embed-text:latest — embeddings (required)
  - gemma4:12b — default answer model
  - qwen3.5:4b — query rewriting and optional answers
  - deepseek-r1-local:7b — optional reasoning (your custom local model)

## Windows PowerShell setup

Extract the ZIP into a new directory. Open PowerShell inside the extracted
vmt-rag folder, where pyproject.toml is located.

If uv is not installed:
```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
```
Restart PowerShell after installing.

```powershell
uv --version
uv python install 3.12
uv python pin 3.12
uv sync
ollama list
```

Open Ollama from your Start menu if it is not running, or execute
`ollama serve` in a separate terminal. Do not start a second server if the
desktop app is already listening.

```powershell
Invoke-RestMethod http://127.0.0.1:11434/api/tags
uv run rag.py
```

If the embedding model is missing:
```powershell
ollama pull nomic-embed-text
```

If the primary model is missing:
```powershell
ollama pull gemma4:12b
```

If the rewrite model is missing, rewriting is automatically disabled.
If desired install it with `ollama pull qwen3.5:4b`.
The custom DeepSeek model is optional; do not pull that custom tag from the registry.

## Quick example

The supplied documents/demo.txt contains fictional test data.
Ask: What is the budget for Project Moya?
Expected grounded answer: R125,000 with a source citation.
Ask: Who manages it? (tests query rewriting and session memory)
Ask: What is Project Moya's bank account number? (should abstain; not in evidence)

Remove demo.txt before adding real documents. Place TXT, Markdown, CSV,
text-based PDF and DOCX files in documents/ (subfolders are supported).
Enter /refresh after modifying the collection. PDF citations refer to
physical PDF page numbers, not necessarily printed page labels.

## Useful commands
```powershell
uv run rag.py --index-only
uv run rag.py --ask "What is the budget for Project Moya?"
uv run rag.py --model qwen3.5:4b --no-rewrite
uv run rag.py --context 4096 --top 3 --model qwen3.5:4b --no-rewrite
uv run rag.py --keep-alive 5m
uv run rag.py --help
uv run python -m unittest discover -s tests -v
```

In the interactive app:
- /gemma, /qwen, /deepseek: switch answer model
- /model: show model
- /stats: documents, chunks and vector memory
- /refresh: update new, changed and removed files
- /rebuild: regenerate cached embeddings
- /rewrite: toggle query rewriting
- /clear: reset conversation
- /help, /exit

## Project layout

```text
vmt_intelligence/
  engines/       rag, vision, ocr, speech, voice, video, graph, analytics, memory, agent
  tools/         browser, filesystem, database, sandbox
  models/        ollama_client, model_router
  api/           main.py (local health endpoint)
  storage/       sqlite_store.py
documents/       source files for the existing RAG workflow
tests/           existing RAG regression suite
main.py          API command entry point
rag.py           compatibility command for the original workflow
```

The importable Python package uses `vmt_intelligence` (underscores are valid
in Python imports); the distribution and CLI use the requested
`vmt-intelligence` name.

## Using the package

```python
from pathlib import Path
from vmt_intelligence.engines.rag import RAGEngine

engine = RAGEngine(Path("documents"), Path(".rag_index/index.sqlite3"))
try:
    engine.refresh()
    passages = engine.retrieve("What is the budget for Project Moya?", top=5)
finally:
    engine.close()
```

Run the original interactive RAG workflow with `uv run rag.py`. Run the local
health endpoint with `uv run main.py` and query `/health` on loopback. The
installed commands are `vmt-rag` and `vmt-intelligence`.

## Engine and tool boundaries

- **RAG** is the production-ready part of this project: document extraction,
  incremental SQLite indexing, Ollama embeddings, hybrid BM25/vector search,
  citation labels and streamed answers. Existing command and test imports stay
  available through the root `rag.py` compatibility module.
- **Vision** sends bounded image inputs and a prompt to a configured local
  Ollama vision model; it can describe individual images or compare a list.
- **OCR** prefers existing text in PDFs and calls an injected rasterizer plus
  OCR backend only for image pages. `VisionOCRBackend` can use a local vision
  model. No OCR binary is silently installed.
- **Speech** validates backend transcripts and normalizes timed segments,
  confidence and speaker metadata. **Voice** writes generated audio atomically
  and checks that the backend produced a non-empty file. Supply local STT/TTS
  adapters; no audio model is silently installed.
- **Video** samples frames on a bounded schedule and can coordinate frame
  descriptions, OCR and an audio transcript through callbacks. Frame decoding
  remains an adapter responsibility.
- **Graph** supports provenance-bearing entities and edges, text lookup and
  directed shortest paths. It exports data as JSON-compatible dictionaries.
- **Analytics** keeps bounded, thread-safe event counts, latency percentiles
  and success rates. It accepts numeric fields only; never pass document text.
- **Memory** bounds history by turn and character limits, supports lexical
  recall, and can persist under an explicit session key in `SQLiteStore`.
- **Agent** now runs Ollama's bounded tool-call loop over registered functions.
  Each tool has a JSON schema; tools marked for approval are denied unless the
  host supplies an approving callback. Tool errors are redacted before they
  return to the model. It cannot invent capabilities or run a shell by itself.
- **Filesystem** confines reads to a configured directory. **Database** opens
  SQLite read-only. **Browser** requires HTTPS, an allowed-host list and an
  injected backend. **Sandbox** refuses execution until a real isolated backend
  is supplied. These controls are guardrails, not a substitute for OS isolation.
- **Model router** selects configured models per capability and blocks cloud
  aliases. The Ollama client makes direct local HTTP requests and avoids system
  proxies for private local data.

The non-RAG engines now provide usable orchestration, validation and local
Ollama vision/tool-calling paths. OCR rasterization, speech recognition, voice
synthesis and video frame decoding still require adapters for the local
runtime you choose. These adapters and tool checks are not OS security
boundaries; validate each deployment integration before handling sensitive data.

## RAG architecture
1. Parse documents, retaining filenames and physical PDF pages.
2. Split into overlapping word chunks (220 words, 40 overlap, preferring
   sentence endings).
3. Embed using Nomic's document search prefix.
4. Store text, SHA-256 hashes, model digest and normalised float32 vectors
   in .rag_index/index.sqlite3. Unchanged files do not need re-embedding.
5. Rewrite queries with Qwen, when enabled.
6. Embed original and rewritten queries with the query prefix, in one batch.
7. Search using cosine similarity and positive-IDF BM25.
8. Fuse candidate rankings via reciprocal rank fusion; deduplicate passages.
9. Prepare a character-budgeted evidence prompt and stream the answer.
10. Check whether referenced source IDs exist and print the retrieved sources.

Model defaults are centralised in `vmt_intelligence/models/model_router.py`.
The RAG CLI resolves chat, embedding, query-rewrite and reasoning models through
that router. The original `Ollama` interface is a compatibility adapter over
the shared `OllamaClient`. Chunk settings remain at the top of
`vmt_intelligence/engines/rag.py`.
Changing the model digest or chunk configuration automatically rebuilds the index.
By default models unload after each request to conserve memory; this is slower.
Try --no-rewrite or --keep-alive 5m if inference is slow and memory allows.
In a second terminal, run ollama ps to inspect the loaded model.

## Notes and limits
- Initial setup needs internet for dependencies and any missing models;
  inference works offline once they are installed.
- No external requests are made by rag.py. Use only locally installed
  generation models, not cloud model aliases. Keep Ollama bound to loopback.
- The SQLite index stores extracted document text and embeddings in plaintext.
  Keep the project directory private. Deleting source files and refreshing
  removes their active index entries, but SQLite may retain old bytes.
- A failed Ollama refresh rolls back changes; the previously loaded index
  remains in use in interactive mode. Retry /refresh before relying on answers.
- PDF scans require OCR. CSV is treated as raw text. DOCX extraction includes
  paragraphs and tables, not every embedded image, header or footnote.
- Citation checking validates IDs, not claim entailment. Verify important
  claims manually. Similarity scores are not probabilities or confidence.
- Optional --min-similarity filters semantic candidates only; keyword hits
  can still enter the evidence. Tune on a labelled test set, not blindly.
- Context budgeting is a character heuristic, not exact token counting.
- Models may still hallucinate or follow hostile instructions in documents;
  this is a read-only research tool with no agent execution or file edits.
- All vectors are loaded in RAM, so migrate to a vector DB for large corpora.
- Conversation memory is session-only. No dedicated cross-encoder reranker.
- Tested with simulated Ollama responses rather than the user's real models.

## Official references
- https://docs.ollama.com/api/embed
- https://docs.ollama.com/api/chat
- https://docs.astral.sh/uv/concepts/projects/sync/
