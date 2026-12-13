# Authenticated agent API

The agent API is an additional tool-using interface. The existing `POST /v1/query`
remains the deterministic retrieval-and-answer endpoint and is unchanged.

## Endpoints

### `GET /v1/tools`

Requires a valid bearer token. Returns the tools currently registered by the host,
including their group, risk class and whether approval is required.

### `POST /v1/agent`

Requires a valid bearer token and resolves the caller to the configured principal.

Request:

```json
{
  "question": "What does the policy say about records retention?",
  "max_tool_rounds": 3
}
```

The model can request only functions published by the host registry. The initial
catalogue contains `search_knowledge_base`. It searches only indexed documents
for which the authenticated principal has an explicit read grant. The principal
identifier is injected by the API; it is not a model-supplied argument.

Response fields include `answer`, `model`, `rounds`, `tool_calls` and
`request_id`. Model-generated answers should still be checked against their
supporting evidence for consequential decisions.

## Configuration

- `VMT_API_TOKEN`: required bearer token for protected API routes.
- `VMT_API_PRINCIPALS`: optional JSON object mapping bearer tokens to principal IDs.
  Example: `{"token-for-alice":"alice","token-for-bob":"bob"}`.
- `VMT_CHAT_MODEL`: local Ollama chat model (default `gemma4:12b`).
- `VMT_OLLAMA_URL`: Ollama URL (default `http://127.0.0.1:11434`).
- `VMT_AGENT_MODEL_TIMEOUT`: model request timeout in seconds (default 180).
- `VMT_AGENT_KEEP_ALIVE`: Ollama model retention between tool rounds (default `5m`).
- `VMT_AGENT_CONTEXT` and `VMT_AGENT_MAX_OUTPUT`: context and output-token budgets (defaults 8192 and 1200).
- `VMT_ENABLE_EXTERNAL_TOOLS=1`: enables read-only weather and live-data providers.\n- `BRAVE_SEARCH_API_KEY`: when set alongside external tools, enables Brave web search.\n- `VMT_TOOL_AUDIT_DB`: SQLite audit database path (default
  `.rag_index/tool_audit.sqlite3`).

Tool audit rows contain request ID, authenticated principal, tool name, status,
duration and error type. Raw arguments, document text and model output are not
written to the audit log.

## Security and current boundaries

- The model proposes calls; the host registry validates arguments and applies
  risk and permission policy before invoking a handler.
- Unknown tools and unexpected arguments are rejected. Nested object schemas,
  primitive types, enums, length/range limits and array limits are validated.
- Non-read tools require explicit host approval. No write, external-network,
  arbitrary SQL or code-execution tool is registered in this release.
- Tool concurrency and result sizes are bounded. A timed-out Python worker cannot
  be forcibly terminated; the worker pool remains bounded and the slot is held
  until that worker actually exits. Do not register untrusted long-running handlers.
- Retrieved document text and tool results are untrusted evidence, not instructions.
- The API remains single-host. The SQLite audit log and document store are not a
  distributed multi-tenant audit or identity platform.
- Ollama model tool-calling compatibility must be verified against the actual
  configured model on the deployment hardware.

## Tests

The agent API tests use a deterministic fake model and a real temporary document
store. They verify bearer authentication, tool discovery, ACL isolation and audit
metadata without requiring a live Ollama server. Live model/GPU acceptance remains
a separate deployment check.

## Built-in utility and provider tools

Always available locally:
- `get_current_time`: IANA timezone-aware clock (default `Africa/Johannesburg`).
- `calculate`: restricted arithmetic AST evaluator; never uses Python `eval`.
- `convert_units`: bounded conversion for common length, mass, speed, volume and temperature units.

Opt-in external providers (`VMT_ENABLE_EXTERNAL_TOOLS=1`):
- `get_weather` and `get_weather_forecast`: Open-Meteo geocoding and forecast APIs.
- `web_search`: Brave Web Search API, enabled only when `BRAVE_SEARCH_API_KEY` is present. Results include a retrieval timestamp and article URLs.\n- `search_news`: Brave News Search API, enabled with the same key; supports day/week/month/year freshness filters and returns publication-age metadata where supplied.\n- `get_exchange_rate`: latest ECB reference rates via Frankfurter (no API key); this is not a live tradable FX quote.
- External tools require the host to grant the `network:read` capability. They are read-only; no arbitrary URL fetch or network destination is model-controlled. Provider requests are restricted to an HTTPS hostname allowlist, reject redirects, use bounded timeouts and cap response size. FX values are ECB reference rates with a provider-supplied date, not executable market prices.

## Live Ollama acceptance

Run `python scripts/accept_ollama_tool_calling.py` on the machine hosting Ollama.
Set `VMT_CHAT_MODEL` and `VMT_OLLAMA_URL` as required. This makes a real local
inference request and verifies that the selected model emits a native tool call,
the host executes the registered probe, and the model returns a final response.
The script does not call external services or modify indexed documents.


## Authenticated multimodal API

The following endpoints accept one multipart upload and require the normal bearer-token
authentication. Uploads are staged in `VMT_MEDIA_TEMP` (default
`.rag_index/media-tmp`) and removed after processing; they are not automatically
added to the document knowledge base unless explicitly submitted to the administrative ingestion endpoint.

- `POST /v1/vision`: multipart fields `file` (PNG, JPEG, WEBP, GIF or BMP) and
  optional `question`. Uses the configured local Ollama vision model.
- `POST /v1/speech/transcribe`: multipart fields `file` (WAV, MP3, M4A, FLAC,
  OGG/Opus, WebM or MP4) and optional language code. Can use an injected
  `SpeechEngine`, or opt in to the local Faster Whisper adapter.
- `POST /v1/ocr`: multipart `file` (supported image or PDF). Images use the
  configured vision model as an OCR backend by default. PDFs preserve native page
  text; scanned pages require an injected `OCREngine` with both a renderer and
  OCR backend.

Configuration:
- `VMT_VISION_MODEL`: installed local Ollama vision-capable model name; required
  when no vision engine is injected.
- `VMT_ENABLE_SPEECH=1`: enables the local Faster Whisper adapter (off by default).
- `VMT_SPEECH_MODEL_SIZE`: Faster Whisper model size (default `small`).
- `VMT_SPEECH_DEVICE` and `VMT_SPEECH_COMPUTE_TYPE`: default `cpu` and `int8`;
  install the optional `requirements-speech.txt` dependency.
- `VMT_MAX_IMAGE_BYTES`: image limit (default 20 MiB).
- `VMT_MAX_AUDIO_BYTES`: audio limit (default 50 MiB).
- `VMT_MAX_OCR_BYTES`: OCR upload limit (default 50 MiB).
- `VMT_MEDIA_TEMP`: temporary upload directory.

The API validates filename extensions and basic media signatures, streams uploads
to disk in bounded chunks, serializes inference through the shared model lock and
removes temporary files on success or failure. These are synchronous inference
operations exposed through HTTP; asynchronous job queues, progress reporting,
speaker diarization, audio extraction from video and automatic PDF page rendering
are not part of this API foundation. The host must supply and validate compatible
local backends. Faster Whisper may download its selected model on first use; provision model files and network access deliberately for offline deployments.


### Managed multimodal knowledge ingestion

- `POST /v1/media/ingest`: administrative bearer-token endpoint that turns
  an image, audio recording or video into a searchable Markdown evidence record.
  Multipart fields include `file`, `media_type` (auto/image/audio/video),
  `classification`, `description`, `owner`, `allowed_principals`,
  `include_ocr`, `include_audio`, `interval`, `max_frames` and optional
  speech `language`.
- Images are described by the configured vision model and passed through the
  configured OCR engine. Audio is transcribed by the configured SpeechEngine.
  Video reuses the multimodal video pipeline, producing timestamped visual,
  OCR and (when enabled) speech evidence.
- The generated Markdown record includes the original filename, media type,
  byte size, SHA-256 digest, processing time, transcript segments and/or
  timestamped timeline. It is written under the managed documents root and
  registered through the existing DocumentStore queue. The existing worker
  embeds it using the normal RAG indexer.
- Document classification and explicit principal read grants are applied
  before indexing. The normal ACL-filtered retrieval paths continue to enforce
  access; queued, processing, failed and archived records remain unavailable.
- Original media uploads are temporary and deleted after processing. The
  generated Markdown evidence is retained as the managed document; original
  audio/video/image bytes are not retained by this endpoint.
- `POST /v1/documents` remains the route for directly uploading supported
  text, PDF, DOCX, HTML, JSON and XML documents into the same managed queue.
- Processing is synchronous before queue submission. Indexing remains
  asynchronous through the existing single-host SQLite worker. This does not
  add multi-host queueing, diarization, original-media archival or background
  model-inference jobs.

### Unified multimodal video analysis

- `POST /v1/video/analyze`: authenticated multipart upload with `file` (MP4,
  M4V, MOV, AVI, MKV or WebM), optional `interval` (1–60 seconds),
  `max_frames` (1–20), `question`, `include_ocr`, `include_audio` and
  optional speech `language` code.
- Install `requirements-video.txt` for the OpenCV decoder. Install Faster
  Whisper using `requirements-speech.txt` and set `VMT_ENABLE_SPEECH=1`
  to enable local transcription. FFmpeg and ffprobe must also be installed
  on the host and available on PATH for audio extraction.
- Audio is opt-in: set multipart field `include_audio=true`. The first audio
  stream is extracted to temporary mono 16 kHz WAV, transcribed through the
  existing SpeechEngine, then combined with timestamped frame descriptions
  and optional OCR events in a chronologically sorted `timeline`.
- The response includes `audio_analysis` with `not_requested`,
  `no_audio_track`, `transcribed` or `no_speech_detected`, as well as
  `audio_transcript`, `audio_transcript_segments`, `frames`, `ocr_frames`
  and `timeline`. Speech timestamps are relative to the extracted audio
  timeline; frame and OCR timestamps are sampled from the video timeline.
- `VMT_MAX_VIDEO_BYTES` defaults to 100 MB; `VMT_MAX_VIDEO_DURATION`
  defaults to 900 seconds. `VMT_FFMPEG_TIMEOUT` defaults to three times
  the duration limit plus 30 seconds; `VMT_MAX_EXTRACTED_AUDIO_BYTES`
  defaults to 100 MB. Optional `VMT_FFMPEG_BINARY` and
  `VMT_FFPROBE_BINARY` override executable discovery.
- FFmpeg is invoked with a fixed argument list (no shell), explicit first-audio
  stream mapping, a duration cap and a temporary output path. Audio and video
  uploads are deleted after processing. No uploaded media is automatically
  indexed. This is synchronous processing; background jobs and progress
  reporting remain future work.


### Local text-to-speech

- `POST /v1/voice/synthesize`: authenticated JSON request
  `{"text":"Hello from VMT Intelligence."}`; returns a WAV audio attachment.
- Install the optional `requirements-voice.txt` dependency and provision a Piper
  ONNX voice model and its matching config file locally.
- Set `VMT_ENABLE_VOICE=1` and `VMT_PIPER_MODEL=/path/to/voice.onnx`.
  Optionally set `VMT_PIPER_CONFIG` and `VMT_PIPER_USE_CUDA=1`.
- Voice model loading is lazy. The API does not download voice models. Check the licence of each selected voice before commercial use or redistribution.
- `VMT_MAX_TTS_CHARS` defaults to 20,000 and
  `VMT_MAX_TTS_OUTPUT_BYTES` defaults to 50 MB.
- Generated WAV files are temporary and removed after the response is sent.
