"""Zero-shell-quoting Cloud Run ASGI entrypoint respecting $PORT and bundling FTS5 SQLite fallback."""

from __future__ import annotations

import os
import sys
from pathlib import Path

_VENDOR = Path(__file__).resolve().parent / "vendor"
if _VENDOR.is_dir() and str(_VENDOR) not in sys.path:
    sys.path.insert(0, str(_VENDOR))

# Cloud Run's minimal python313 base image omits libsqlite3.so.0; fall back to vendored pysqlite3-binary (SQLite 3.51 + FTS5).
try:
    import sqlite3  # noqa: F401
except ImportError:
    sys.modules.pop("sqlite3", None)
    sys.modules.pop("sqlite3.dbapi2", None)
    import pysqlite3  # type: ignore[import-not-found]
    import pysqlite3.dbapi2 as _pysqlite3_dbapi2  # type: ignore[import-not-found]

    sys.modules["sqlite3"] = pysqlite3
    sys.modules["sqlite3.dbapi2"] = _pysqlite3_dbapi2

import uvicorn  # noqa: E402


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    host = os.environ.get("LEXAGENT_BIND_HOST", "0.0.0.0")
    uvicorn.run("lexagent.api:app", host=host, port=port)
