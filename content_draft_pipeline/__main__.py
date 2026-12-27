"""Позволяет запускать CLI через ``python -m content_draft_pipeline``."""

from content_draft_pipeline.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
