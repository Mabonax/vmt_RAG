"""Optional FastAPI adapter for the local VMT Intelligence engine."""
from __future__ import annotations

import hmac
import json
import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

from vmt_intelligence.engines.rag import RAGEngine, SYSTEM, citation_ids, context_for


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    top: int = Field(default=5, ge=1, le=20)
    max_output: int = Field(default=1200, ge=64, le=4096)


class RetrieveRequest(BaseModel):
    query: str = Field(min_length=1, max_length=4000)
    top: int = Field(default=5, ge=1, le=20)


@lru_cache(maxsize=1)
def _default_engine() -> RAGEngine:
    engine = RAGEngine(
        Path(os.getenv("VMT_DOCUMENTS", "documents")),
        Path(os.getenv("VMT_INDEX", ".rag_index/index.sqlite3")),
    )
    engine.refresh()
    engine.load()
    return engine


def create_app(engine: RAGEngine | None = None, *, model: str | None = None,
               api_token: str | None = None) -> FastAPI:
    """Create an API around an injected engine; default operation is local-first."""
    app = FastAPI(title="VMT Intelligence API", version="0.1.0",
                  description="Local document retrieval and evidence-grounded question answering.")
    service = engine
    token = api_token if api_token is not None else os.getenv("VMT_API_TOKEN")
    answer_model = model or os.getenv("VMT_CHAT_MODEL", "gemma4:12b")

    def authorize(authorization: Annotated[str | None, Header()] = None) -> None:
        if token:
            supplied = authorization.removeprefix("Bearer ").strip() if authorization else ""
            if not hmac.compare_digest(supplied, token):
                raise HTTPException(status_code=401, detail="Valid bearer token required.")

    def get_engine() -> RAGEngine:
        nonlocal service
        if service is None:
            service = _default_engine()
        return service

    @app.get("/health")
    def health():
        return {"status": "ok", "service": "vmt-intelligence"}

    @app.get("/v1/capabilities", dependencies=[Depends(authorize)])
    def capabilities():
        return {
            "text_rag": True, "hybrid_retrieval": True,
            "vision_engine": True, "ocr_engine": True, "speech_engine": True,
            "voice_engine": True, "video_engine": True, "knowledge_graph": True,
            "agent_tools": True, "optional_integrations": [
                "docling", "sentence-transformers", "langgraph", "mcp",
                "ragas", "deepeval",
            ],
        }

    @app.post("/v1/retrieve", dependencies=[Depends(authorize)])
    def retrieve(payload: RetrieveRequest):
        current = get_engine()
        rows = current.retrieve(payload.query, top=payload.top)
        return {"query": payload.query, "results": [
            {"source": chunk.source, "page": chunk.page, "chunk": chunk.number,
             "score": float(score), "text": chunk.text}
            for chunk, score in rows
        ]}

    @app.post("/v1/query", dependencies=[Depends(authorize)])
    def query(payload: QueryRequest):
        current = get_engine()
        rows = current.retrieve(payload.question, top=payload.top)
        evidence, sources = context_for(
            rows, min(16000, max(1800, (current.client.context - 2048) * 2))
        )
        if not sources:
            return {"answer": "I could not find supporting evidence in the indexed documents.",
                    "sources": [], "model": answer_model, "abstained": True}
        prompt = json.dumps({"question": payload.question, "evidence": evidence},
                            ensure_ascii=False)
        answer = current.client.chat(answer_model, SYSTEM, prompt,
                                     stream=False, max_output=payload.max_output)
        if not answer.strip():
            raise HTTPException(status_code=502, detail="Local model returned an empty answer.")
        cited = citation_ids(answer)
        return {
            "answer": answer, "model": answer_model, "abstained": False,
            "sources": [
                {"id": i, "source": chunk.source, "page": chunk.page,
                 "chunk": chunk.number, "score": float(score), "cited": i in cited}
                for i, (chunk, score) in enumerate(sources, 1)
            ],
            "citation_ids_valid": cited.issubset(set(range(1, len(sources) + 1))),
        }

    @app.post("/v1/documents/refresh", dependencies=[Depends(authorize)])
    def refresh():
        current = get_engine()
        counts = current.refresh()
        current.load()
        return {"status": "refreshed", "counts": counts}

    return app


app = create_app()
