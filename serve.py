"""Zero-shell-quoting Cloud Run / WSGI-free ASGI entrypoint respecting $PORT."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_VENDOR = Path(__file__).resolve().parent / "vendor"
if _VENDOR.is_dir() and str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))

import uvicorn  # noqa: E402


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    host = os.environ.get("LEXAGENT_BIND_HOST", "0.0.0.0")
    uvicorn.run("lexagent.api:app", host=host, port=port)
