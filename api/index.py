"""Vercel's entry point: the SATURN web API, served as one Python function."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from saturn.api.main import api as app  # noqa: E402

__all__ = ["app"]
