"""Vercel Python entrypoint that adds backend/ and ai/ to sys.path."""

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
for _path in (_ROOT / "backend", _ROOT / "ai"):
    _str_path = str(_path)
    if _str_path not in sys.path:
        sys.path.insert(0, _str_path)

from app.main import app  # noqa: E402, F401
