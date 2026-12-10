"""Compatibility entrypoint for the original RAG script."""
from vmt_intelligence.engines.rag import *  # noqa: F401,F403
from vmt_intelligence.engines.rag import main


if __name__ == "__main__":
    raise SystemExit(main())
