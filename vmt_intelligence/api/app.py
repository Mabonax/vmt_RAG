"""Hardened local-first HTTP API for VMT Intelligence.

Protected endpoints require VMT_API_TOKEN. /health is intentionally public.
Keep the listener on loopback or put it behind an authenticated TLS gateway.
"""
from __future__ import annotations

from collections import deque
from contextlib import asynccontextmanager
import hmac
import json
import os
from pathlib import Path
from threading import RLock
from time import monotonic
from typing import Annotated
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator

from vmt_intelligence.engines.rag import RAGEngine, SYSTEM, citation_ids, context_for
from vmt_intelligence.models.model_router import ModelRouter
from vmt_intelligence.models.ollama_client import OllamaError


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    top: int = Field(default=5, ge=1, le=20)
    max_output: int = Field(default=1200, ge=64, le=4096)

    @field_validator("question")
    @classmethod
    def question_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Question must not be blank.")
        return value


class RetrieveRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    top: int = Field(default=5, ge=1, le=20)

    @field_validator("query")
    @classmethod
    def query_not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Query must not be blank.")
        return value


class RefreshRequest(BaseModel):
    force: bool = False


def create_app(engine: RAGEngine | None = None, *, model: str | None = None,
               api_token: str | None = None, admin_token: str | None = None,
               allow_unauthenticated: bool = False,
               rate_limit: int | None = None) -> FastAPI:
    """Create an API. Unauthenticated access is opt-in for isolated tests only."""
    app = FastAPI(
        title="VMT Intelligence API", version="0.2.0",
        description="Local document retrieval and evidence-grounded question answering.",
        docs_url="/docs" if os.getenv("VMT_API_DOCS", "0") == "1" else None,
        redoc_url=None,
    )
    service = engine
    token = api_token if api_token is not None else os.getenv("VMT_API_TOKEN")
    privileged_token = admin_token if admin_token is not None else os.getenv("VMT_API_ADMIN_TOKEN", token)
    answer_model = model or os.getenv("VMT_CHAT_MODEL", "gemma4:12b")
    service_lock = RLock()
    rate_lock = RLock()
    request_windows: dict[str, deque] = {}
    requests_per_minute = rate_limit if rate_limit is not None else int(os.getenv("VMT_API_RATE_LIMIT", "60"))
    if requests_per_minute < 1:
        raise ValueError("API rate limit must be positive.")

    def check_token(supplied: str | None, expected: str | None, label: str) -> None:
        if allow_unauthenticated:
            return
        if not expected:
            raise HTTPException(status_code=503, detail=f"{label} is not configured on this server.")
        scheme, separator, credentials = (supplied or "").partition(" ")
        candidate = credentials.strip() if separator and scheme.casefold() == "bearer" else ""
        if not candidate or " " in candidate or not hmac.compare_digest(candidate, expected):
            raise HTTPException(status_code=401, detail="Valid bearer token required.")

    def consume_rate_limit(request: Request) -> None:
        now = monotonic()
        key = request.client.host if request.client else "unknown"
        with rate_lock:
            window = request_windows.setdefault(key, deque())
            while window and now - window[0] >= 60:
                window.popleft()
            if len(window) >= requests_per_minute:
                raise HTTPException(status_code=429, detail="API request rate limit exceeded.")
            window.append(now)
            if len(request_windows) > 1024:
                oldest = next(iter(request_windows))
                if oldest != key:
                    request_windows.pop(oldest, None)

    def authorize(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
        check_token(authorization, token, "API authentication")
        consume_rate_limit(request)

    def authorize_admin(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
        check_token(authorization, privileged_token, "Administrative API authentication")
        consume_rate_limit(request)

    def get_engine() -> RAGEngine:
        nonlocal service
        if service is None:
            with service_lock:
                if service is None:
                    service = RAGEngine(
                        Path(os.getenv("VMT_DOCUMENTS", "documents")),
                        Path(os.getenv("VMT_INDEX", ".rag_index/index.sqlite3")),
                    )
                    service.refresh()
                    service.load()
        return service

    @app.middleware("http")
    async def request_metadata(request: Request, call_next):
        request_id = request.headers.get("x-request-id", "").strip()
        if not request_id or len(request_id) > 80 or any(ord(c) < 33 for c in request_id):
            request_id = uuid4().hex
        try:
            response = await call_next(request)
        except Exception:
            response = JSONResponse(status_code=500, content={
                "detail": "Internal server error.", "request_id": request_id
            })
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(OllamaError)
    async def ollama_error_handler(_request: Request, _exc: OllamaError):
        return JSONResponse(status_code=503, content={
            "detail": "The configured local model service is unavailable or returned an invalid response."
        })

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "vmt-intelligence", "version": "0.2.0"}

    @app.get("/ready", dependencies=[Depends(authorize)])
    def ready():
        current = get_engine()
        try:
            with service_lock:
                models = current.client.models()
                embedding_model = getattr(current.client, "embedding_model", "nomic-embed-text:latest")
                if embedding_model not in models:
                    raise HTTPException(status_code=503, detail="Required embedding model is not installed.")
                try:
                    resolved_answer_model = ModelRouter(installed=set(models)).resolve("chat", answer_model)
                except LookupError:
                    raise HTTPException(status_code=503, detail="Configured answer model is not installed.")
                if current.search is None:
                    current.load()
                return {
                    "status": "ready",
                    "indexed_passages": len(current.search.chunks),
                    "embedding_model": embedding_model,
                    "answer_model": resolved_answer_model,
                }
        except OllamaError:
            raise HTTPException(status_code=503, detail="Local model service is unavailable.")

    @app.get("/v1/capabilities", dependencies=[Depends(authorize)])
    def capabilities():
        return {
            "core": ["text_rag", "hybrid_retrieval", "sqlite_index", "citation_id_validation"],
            "adapters": ["vision", "ocr", "speech", "voice", "video", "knowledge_graph", "agent_tools"],
            "optional_integrations": ["docling", "sentence-transformers", "langgraph", "mcp", "ragas", "deepeval"],
            "runtime_backends_require_configuration": True,
        }

    @app.post("/v1/retrieve", dependencies=[Depends(authorize)])
    def retrieve(payload: RetrieveRequest):
        current = get_engine()
        with service_lock:
            rows = current.retrieve(payload.query, top=payload.top)
        return {"query": payload.query, "results": [
            {"source": chunk.source, "page": chunk.page, "chunk": chunk.number,
             "score": float(score), "text": chunk.text}
            for chunk, score in rows
        ]}

    @app.post("/v1/query", dependencies=[Depends(authorize)])
    def query(payload: QueryRequest):
        current = get_engine()
        try:
            with service_lock:
                models = current.client.models()
                resolved_model = ModelRouter(installed=set(models)).resolve("chat", answer_model)
                rows = current.retrieve(payload.question, top=payload.top)
                evidence, sources = context_for(
                    rows, min(16000, max(1800, (current.client.context - 2048) * 2))
                )
                if not sources:
                    return {"answer": "I could not find supporting evidence in the indexed documents.",
                            "sources": [], "model": resolved_model, "abstained": True,
                            "citation_ids_valid": True}
                prompt = json.dumps({"question": payload.question, "evidence": evidence},
                                    ensure_ascii=False)
                answer = current.client.chat(resolved_model, SYSTEM, prompt,
                                             stream=False, max_output=payload.max_output)
        except LookupError:
            raise HTTPException(status_code=503, detail="Configured local answer model is not installed.")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        if not answer or not answer.strip():
            raise HTTPException(status_code=502, detail="Local model returned an empty answer.")
        cited = citation_ids(answer)
        return {
            "answer": answer, "model": resolved_model, "abstained": False,
            "sources": [
                {"id": i, "source": chunk.source, "page": chunk.page,
                 "chunk": chunk.number, "score": float(score), "cited": i in cited}
                for i, (chunk, score) in enumerate(sources, 1)
            ],
            "citation_ids_valid": cited.issubset(set(range(1, len(sources) + 1))),
        }

    @app.post("/v1/documents/refresh", dependencies=[Depends(authorize_admin)])
    def refresh(payload: RefreshRequest):
        current = get_engine()
        with service_lock:
            counts = current.refresh(force=payload.force)
            current.load()
        return {"status": "refreshed", "counts": counts}

    return app


app = create_app()
