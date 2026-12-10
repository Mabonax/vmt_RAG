"""Backward-friendly project CLI entrypoint."""
from vmt_intelligence.api.main import main


if __name__ == "__main__":
    raise SystemExit(main())
