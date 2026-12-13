"""Optional read-only MCP server exposing VMT document retrieval."""
from pathlib import Path
import os


def build_server():
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError("Install requirements-mcp.txt to enable the MCP server.") from exc

    from vmt_intelligence.engines.rag import RAGEngine

    engine = RAGEngine(
        Path(os.getenv("VMT_DOCUMENTS", "documents")),
        Path(os.getenv("VMT_INDEX", ".rag_index/index.sqlite3")),
    )
    engine.refresh()
    engine.load()
    server = FastMCP("VMT Intelligence")

    @server.tool()
    def search_knowledge_base(query: str, top: int = 5) -> list[dict]:
        """Search indexed VMT documents and return evidence with source/page metadata."""
        if not query.strip() or not 1 <= top <= 10:
            raise ValueError("Provide a query and top between 1 and 10.")
        return [
            {"source": chunk.source, "page": chunk.page, "chunk": chunk.number,
             "score": float(score), "text": chunk.text}
            for chunk, score in engine.retrieve(query, top=top)
        ]

    @server.tool()
    def list_indexed_sources() -> list[dict]:
        """List document names and indexed passage counts without exposing file paths."""
        counts = {}
        for chunk in engine.search.chunks:
            counts[chunk.source] = counts.get(chunk.source, 0) + 1
        return [{"source": name, "passages": count} for name, count in sorted(counts.items())]

    return server, engine


def main():
    server, engine = build_server()
    try:
        server.run(transport="stdio")
    finally:
        engine.close()


if __name__ == "__main__":
    main()
