"""Lightweight Cloud Firestore REST persistence adapter (works on Starter Tier Cloud Run with zero gRPC bloat).

Keeps SQLite WAL + FTS5 as the fast local query engine while hydrating on startup and
mirroring durable records EXCEPT owner_sessions (session/CSRF material never leaves the server DB) (memory, tasks, A2A messages, judgments, approvals,
schedules, audit events, register, runs, usage ledger, control mode) to a dedicated
named Firestore database in the LexAgent AI Starter Tier project — strictly isolated
from CLPA's billed project (`intelligent-cosine-kghtt`).
"""

from __future__ import annotations

import json
import hashlib
import os
import re
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

from lexagent.config import Settings
from lexagent.security import redact_secrets

_COLLECTION_PREFIX_RE = re.compile(r"^lex_(?:[a-z0-9_]{1,20}_)?$")


def validate_collection_prefix(prefix: str) -> str:
    """Validate Firestore collection prefix so staging cannot touch production `lex_` or foreign collections."""
    clean = (prefix or "lex_").strip()
    if not _COLLECTION_PREFIX_RE.fullmatch(clean):
        raise ValueError(
            f"Invalid LEXAGENT_STATE_COLLECTION_PREFIX '{clean}': must be 'lex_' or 'lex_<tag>_' (lowercase alphanumeric/underscore)."
        )
    return clean


SYNC_TABLES: Tuple[Tuple[str, str], ...] = (
    ("system_control", "id"),
    ("tasks", "id"),
    ("agent_messages", "id"),
    ("execution_events", "event_id"),
    ("memory_entries", "id"),
    ("judgments", "id"),
    ("schedules", "id"),
    ("approvals", "id"),
    ("integration_checks", "integration_id"),
    ("dev_register", "id"),
    ("agent_state", "agent_id"),
    ("runs", "id"),
    ("usage_ledger", "id"),
)


def _to_fs_value(val: Any) -> Dict[str, Any]:
    if val is None:
        return {"nullValue": None}
    if isinstance(val, bool):
        return {"booleanValue": val}
    if isinstance(val, int):
        return {"integerValue": str(val)}
    if isinstance(val, float):
        return {"doubleValue": val}
    # Never silently chop JSON, multilingual judgment text or a hash-chained
    # audit record. The document size is checked before a write is attempted.
    return {"stringValue": redact_secrets(str(val))}


def _from_fs_value(field: Dict[str, Any]) -> Any:
    if "nullValue" in field:
        return None
    if "booleanValue" in field:
        return bool(field["booleanValue"])
    if "integerValue" in field:
        return int(field["integerValue"])
    if "doubleValue" in field:
        return float(field["doubleValue"])
    if "stringValue" in field:
        return str(field["stringValue"])
    if "timestampValue" in field:
        return str(field["timestampValue"])
    return json.dumps(field)


def _sanitize_doc_id(raw: Any) -> str:
    s = str(raw).strip()
    cleaned = "".join(c if c.isalnum() or c in "_-" else "_" for c in s)[:120]
    return cleaned or "doc_default"


class FirestoreSync:
    """Hydrates SQLite from Cloud Firestore on startup and pushes writes through via Firestore REST v1."""

    def __init__(
        self,
        project_id: str,
        database_id: str,
        *,
        token_provider: Optional[Callable[[], str]] = None,
        http_client: Optional[httpx.Client] = None,
        collection_prefix: str = "lex_",
    ):
        self.project_id = project_id.strip()
        self.database_id = database_id.strip()
        self._token_provider = token_provider or self._fetch_adc_token
        self._client = http_client or httpx.Client(timeout=15.0, verify=True)
        self._cached_token: str = ""
        self._cached_exp: float = 0.0
        self.base_url = (
            f"https://firestore.googleapis.com/v1/projects/{self.project_id}"
            f"/databases/{self.database_id}/documents"
        )
        self.prefix = validate_collection_prefix(collection_prefix)
        self._sync_lock = threading.RLock()
        self._last_pushed: Dict[str, str] = {}

    @classmethod
    def from_settings(cls, settings: Settings) -> Optional["FirestoreSync"]:
        proj = settings.state_firestore_project_id
        db_id = settings.state_firestore_database_id
        if not proj or not db_id:
            return None
        # Hard isolation guard: never write LexAgent runtime state to CLPA's billed production DB!
        if proj == settings.firebase_project_id and db_id == settings.firestore_database_id:
            raise RuntimeError(
                "[Isolation Guard] Refusing to store LexAgent runtime state inside CLPA's academy Firestore database."
            )
        prefix = validate_collection_prefix(os.getenv("LEXAGENT_STATE_COLLECTION_PREFIX", "lex_"))
        env_name = os.getenv("LEXAGENT_ENVIRONMENT", "").strip().lower()
        if env_name == "staging" and prefix == "lex_":
            raise RuntimeError(
                "[Isolation Guard] Refusing to run staging against production 'lex_' Firestore collections. "
                "Set LEXAGENT_STATE_COLLECTION_PREFIX (e.g. lex_stg_)."
            )
        return cls(project_id=proj, database_id=db_id, collection_prefix=prefix)

    def _fetch_adc_token(self) -> str:
        now = time.monotonic()
        if self._cached_token and now < self._cached_exp:
            return self._cached_token
        # 1. Explicit env token (short-lived test/CLI token)
        env_tok = os.getenv("LEXAGENT_FIRESTORE_ACCESS_TOKEN", "").strip()
        if env_tok:
            self._cached_token = env_tok
            self._cached_exp = now + 300.0
            return env_tok
        # 2. Cloud Run / GCE metadata server (automatic on Cloud Run with zero secrets!)
        try:
            r = self._client.get(
                "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                headers={"Metadata-Flavor": "Google"},
                timeout=3.0,
            )
            if r.status_code == 200:
                data = r.json()
                tok = str(data.get("access_token", ""))
                expires = int(data.get("expires_in", 300))
                if tok:
                    self._cached_token = tok
                    self._cached_exp = now + max(30, expires - 60)
                    return tok
        except Exception:
            pass
        return ""

    def _headers(self) -> Dict[str, str]:
        tok = self._token_provider()
        if not tok:
            raise RuntimeError("No Firestore ADC/metadata access token available.")
        return {
            "Authorization": f"Bearer {tok}",
            "Content-Type": "application/json",
            "x-goog-user-project": self.project_id,
        }

    def collection_name(self, table: str) -> str:
        return f"{self.prefix}{table}"

    def put_row(self, table: str, pk_col: str, row: Dict[str, Any]) -> bool:
        if table == "owner_sessions":
            return False  # never sync session/CSRF material
        doc_id = _sanitize_doc_id(row[pk_col])
        url = f"{self.base_url}/{self.collection_name(table)}/{doc_id}"
        fields = {k: _to_fs_value(v) for k, v in row.items()}
        self._check_document_size(fields)
        with self._sync_lock:
            resp = self._client.patch(url, headers=self._headers(), json={"fields": fields})
            resp.raise_for_status()
            self._last_pushed.pop(self._doc_path(table, doc_id), None)
        return True

    def list_rows(self, table: str, page_size: int = 200) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        page_token: Optional[str] = None
        for _ in range(25):  # bounded pagination
            params: Dict[str, Any] = {"pageSize": page_size}
            if page_token:
                params["pageToken"] = page_token
            url = f"{self.base_url}/{self.collection_name(table)}"
            resp = self._client.get(url, headers=self._headers(), params=params)
            if resp.status_code == 404:
                return []
            resp.raise_for_status()
            body = resp.json()
            for doc in body.get("documents", []):
                fields = doc.get("fields", {})
                rows.append({k: _from_fs_value(v) for k, v in fields.items()})
            page_token = body.get("nextPageToken")
            if not page_token:
                break
        if page_token:
            raise RuntimeError(f"Firestore collection {table} exceeded the bounded hydration page limit; refusing a partial restore.")
        return rows

    def _doc_path(self, table: str, doc_id: str) -> str:
        return f"projects/{self.project_id}/databases/{self.database_id}/documents/{self.collection_name(table)}/{doc_id}"

    def _commit_writes(self, writes: List[Dict[str, Any]], chunk_size: int = 400) -> int:
        if not writes:
            return 0
        url = f"{self.base_url}:commit"
        committed = 0
        # Bound both write count and encoded request size (UTF-8 / JSON escapes).
        batch: List[Dict[str, Any]] = []
        batch_bytes = 32
        for write in writes:
            size = len(json.dumps(write, ensure_ascii=True).encode("utf-8")) + 2
            if batch and (len(batch) >= chunk_size or batch_bytes + size > 7_000_000):
                resp = self._client.post(url, headers=self._headers(), json={"writes": batch})
                resp.raise_for_status()
                committed += len(batch)
                batch, batch_bytes = [], 32
            batch.append(write)
            batch_bytes += size
        if batch:
            resp = self._client.post(url, headers=self._headers(), json={"writes": batch})
            resp.raise_for_status()
            committed += len(batch)
        return committed

    @staticmethod
    def _check_document_size(fields: Dict[str, Any]) -> None:
        # Conservative budget leaves room for Firestore field names/metadata.
        if len(json.dumps(fields, ensure_ascii=False).encode("utf-8")) > 800_000:
            raise ValueError("Firestore record exceeds safe document size; explicit chunked storage is required. No data was silently truncated.")

    def push_table(self, db: Any, table: str, pk_col: str) -> int:
        if table == "owner_sessions":
            return 0  # never sync session/CSRF material
        rows = db.query_all(f"SELECT * FROM {table}")
        if not rows:
            return 0
        if not hasattr(self._client, "post"):
            for row in rows:
                self.put_row(table, pk_col, row)
            return len(rows)
        writes = [
            {
                "update": {
                    "name": self._doc_path(table, _sanitize_doc_id(row[pk_col])),
                    "fields": {k: _to_fs_value(v) for k, v in row.items()},
                }
            }
            for row in rows
        ]
        for write in writes:
            self._check_document_size(write["update"]["fields"])
        return self._commit_writes(writes)

    def push_all(self, db: Any) -> Dict[str, int]:
        # Serialize flushes from concurrent API requests to avoid stale writes
        # and only resend changed documents during this process lifetime.
        with self._sync_lock:
            return self._push_all_locked(db)

    def _push_all_locked(self, db: Any) -> Dict[str, int]:
        counts: Dict[str, int] = {}
        if not hasattr(self._client, "post"):
            for table, pk_col in SYNC_TABLES:
                counts[table] = self.push_table(db, table, pk_col)
            return counts
        all_writes: List[Dict[str, Any]] = []
        pending_hashes: Dict[str, str] = {}
        oversized: List[str] = []
        for table, pk_col in SYNC_TABLES:
            rows = db.query_all(f"SELECT * FROM {table}")
            counts[table] = 0
            for row in rows:
                name = self._doc_path(table, _sanitize_doc_id(row[pk_col]))
                fields = {k: _to_fs_value(v) for k, v in row.items()}
                try:
                    self._check_document_size(fields)
                except ValueError:
                    oversized.append(f"{table}/{_sanitize_doc_id(row[pk_col])}")
                    continue
                digest = hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
                if self._last_pushed.get(name) == digest:
                    continue
                all_writes.append(
                    {
                        "update": {
                            "name": name,
                            "fields": fields,
                        }
                    }
                )
                counts[table] += 1
                pending_hashes[name] = digest
        self._commit_writes(all_writes)
        self._last_pushed.update(pending_hashes)
        if oversized:
            raise ValueError(
                f"{len(oversized)} record(s) exceed the Firestore document limit and were not synced "
                f"(nothing was truncated): {', '.join(oversized[:5])}"
            )
        return counts

    def push_single_latest(self, db: Any, table: str, pk_col: str, pk_val: Any) -> bool:
        try:
            with self._sync_lock:
                row = db.query_one(f"SELECT * FROM {table} WHERE {pk_col} = ?", (pk_val,))
                if row:
                    return self.put_row(table, pk_col, row)
        except Exception:
            return False
        return False

    def hydrate_db(self, db: Any) -> Dict[str, int]:
        """Pull all persisted Firestore collections into local SQLite and rebuild FTS5 indexes."""
        counts: Dict[str, int] = {}
        with db.transaction() as conn:
            for table, pk_col in SYNC_TABLES:
                remote_rows = self.list_rows(table)
                counts[table] = len(remote_rows)
                if not remote_rows:
                    continue
                if table == "execution_events":
                    remote_rows.sort(key=lambda r: int(r.get("seq", 0)))
                existing_cols = {
                    r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()
                }
                for row in remote_rows:
                    cols = [k for k in row.keys() if k in existing_cols]
                    if not cols:
                        continue
                    placeholders = ",".join("?" for _ in cols)
                    col_sql = ",".join(cols)
                    vals = tuple(row[k] for k in cols)
                    conn.execute(
                        f"INSERT OR REPLACE INTO {table} ({col_sql}) VALUES ({placeholders})",
                        vals,
                    )
            # Rebuild FTS5 search indexes cleanly after hydration.
            conn.execute("DELETE FROM memory_fts")
            conn.execute(
                "INSERT INTO memory_fts (id, namespace, mem_key, content, provenance) "
                "SELECT id, namespace, mem_key, content, provenance FROM memory_entries"
            )
            conn.execute("DELETE FROM judgments_fts")
            conn.execute(
                "INSERT INTO judgments_fts (id, case_title, citation, court_name, statutes_text, summary, extracted_text) "
                "SELECT id, case_title, citation, court_name, statutes_json, summary, extracted_text FROM judgments"
            )
        return counts
