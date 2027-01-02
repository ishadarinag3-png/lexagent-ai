"""Durable SQLite (WAL) database, FTS5 search indexes, and tamper-evident hash-chained audit log."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from lexagent.security import redact_secrets

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS system_control (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    mode TEXT NOT NULL DEFAULT 'running' CHECK (mode IN ('running','paused','emergency_stop')),
    reason TEXT NOT NULL DEFAULT '',
    updated_by TEXT NOT NULL DEFAULT 'system',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    parent_id TEXT,
    goal TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    assigned_agent TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending','queued','running','awaiting_approval','completed','failed','blocked','paused','cancelled')
    ),
    priority INTEGER NOT NULL DEFAULT 5,
    depends_on_json TEXT NOT NULL DEFAULT '[]',
    idempotency_key TEXT UNIQUE,
    input_json TEXT NOT NULL DEFAULT '{}',
    checkpoint_json TEXT NOT NULL DEFAULT '{}',
    result_json TEXT NOT NULL DEFAULT '{}',
    error_message TEXT NOT NULL DEFAULT '',
    attempts INTEGER NOT NULL DEFAULT 0,
    max_retries INTEGER NOT NULL DEFAULT 2,
    timeout_seconds INTEGER NOT NULL DEFAULT 300,
    lease_owner TEXT,
    lease_expires_at TEXT,
    heartbeat_at TEXT,
    requires_approval INTEGER NOT NULL DEFAULT 0,
    approval_status TEXT NOT NULL DEFAULT 'none' CHECK (approval_status IN ('none','pending','approved','rejected')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, priority, created_at);
CREATE INDEX IF NOT EXISTS idx_tasks_agent ON tasks(assigned_agent, status);

CREATE TABLE IF NOT EXISTS agent_messages (
    id TEXT PRIMARY KEY,
    task_id TEXT,
    from_agent TEXT NOT NULL,
    to_agent TEXT NOT NULL,
    msg_type TEXT NOT NULL CHECK (
        msg_type IN ('delegate','report','review_request','review_result','escalation','conflict','handoff','status')
    ),
    payload_json TEXT NOT NULL DEFAULT '{}',
    provenance TEXT NOT NULL DEFAULT 'internal',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_a2a_task ON agent_messages(task_id, created_at);

CREATE TABLE IF NOT EXISTS execution_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    task_id TEXT,
    agent_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    summary TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS memory_entries (
    id TEXT PRIMARY KEY,
    namespace TEXT NOT NULL,
    mem_key TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    content TEXT NOT NULL,
    provenance TEXT NOT NULL,
    source_ref TEXT NOT NULL DEFAULT '',
    confidence REAL NOT NULL DEFAULT 0.8,
    verified_by TEXT NOT NULL DEFAULT '',
    stale INTEGER NOT NULL DEFAULT 0,
    supersedes_id TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_mem_ns_key ON memory_entries(namespace, mem_key, version DESC);

CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
    id UNINDEXED,
    namespace,
    mem_key,
    content,
    provenance
);

CREATE TABLE IF NOT EXISTS judgments (
    id TEXT PRIMARY KEY,
    canonical_key TEXT NOT NULL UNIQUE,
    content_hash TEXT UNIQUE,
    court_code TEXT NOT NULL,
    court_name TEXT NOT NULL,
    case_title TEXT NOT NULL,
    citation TEXT NOT NULL DEFAULT '',
    case_numbers_json TEXT NOT NULL DEFAULT '[]',
    bench TEXT NOT NULL DEFAULT '',
    decision_date TEXT NOT NULL DEFAULT '',
    statutes_json TEXT NOT NULL DEFAULT '[]',
    legal_subject TEXT NOT NULL DEFAULT 'criminal_general',
    summary TEXT NOT NULL DEFAULT '',
    extracted_text TEXT NOT NULL DEFAULT '',
    official_source_url TEXT NOT NULL DEFAULT '',
    pdf_url TEXT NOT NULL DEFAULT '',
    local_pdf_path TEXT NOT NULL DEFAULT '',
    lifecycle_status TEXT NOT NULL CHECK (
        lifecycle_status IN (
            'discovered','downloaded','pending_verification','verified','rejected','approved_for_publication','published'
        )
    ),
    is_sample INTEGER NOT NULL DEFAULT 0,
    precedent_notes TEXT NOT NULL DEFAULT '',
    verification_json TEXT NOT NULL DEFAULT '{}',
    created_by_agent TEXT NOT NULL DEFAULT 'sci-research',
    verified_by_agent TEXT NOT NULL DEFAULT '',
    approved_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS judgments_fts USING fts5(
    id UNINDEXED,
    case_title,
    citation,
    court_name,
    statutes_text,
    summary,
    extracted_text
);

CREATE TABLE IF NOT EXISTS schedules (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    workflow_type TEXT NOT NULL,
    cron_expr TEXT NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    interval_minutes INTEGER NOT NULL DEFAULT 1440,
    last_run_at TEXT,
    next_run_at TEXT NOT NULL,
    last_status TEXT NOT NULL DEFAULT 'never',
    last_summary TEXT NOT NULL DEFAULT '',
    config_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    task_id TEXT,
    action_type TEXT NOT NULL,
    title TEXT NOT NULL,
    rationale TEXT NOT NULL DEFAULT '',
    payload_json TEXT NOT NULL DEFAULT '{}',
    requested_by TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
    decided_by TEXT NOT NULL DEFAULT '',
    decision_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    decided_at TEXT
);

CREATE TABLE IF NOT EXISTS usage_ledger (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    task_id TEXT,
    tokens_in INTEGER NOT NULL DEFAULT 0,
    tokens_out INTEGER NOT NULL DEFAULT 0,
    estimated_cost_inr REAL NOT NULL DEFAULT 0.0,
    tier TEXT NOT NULL DEFAULT 'free',
    status TEXT NOT NULL DEFAULT 'ok',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS integration_checks (
    integration_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    permissions TEXT NOT NULL DEFAULT '',
    details_json TEXT NOT NULL DEFAULT '{}',
    checked_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dev_register (
    id TEXT PRIMARY KEY,
    category TEXT NOT NULL,
    item_key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    status TEXT NOT NULL,
    evidence TEXT NOT NULL DEFAULT '',
    owner_action_required TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS agent_state (
    agent_id TEXT PRIMARY KEY,
    enabled INTEGER NOT NULL DEFAULT 1,
    runs_completed INTEGER NOT NULL DEFAULT 0,
    runs_failed INTEGER NOT NULL DEFAULT 0,
    last_run_at TEXT,
    last_status TEXT NOT NULL DEFAULT 'idle',
    avg_latency_ms REAL NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    goal TEXT NOT NULL,
    initiated_by TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'api',
    status TEXT NOT NULL DEFAULT 'running',
    selected_agents_json TEXT NOT NULL DEFAULT '[]',
    summary TEXT NOT NULL DEFAULT '',
    report_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS owner_sessions (
    id TEXT PRIMARY KEY,
    token_hash TEXT NOT NULL UNIQUE,
    prev_token_hash TEXT NOT NULL DEFAULT '',
    prev_token_expires_at TEXT NOT NULL DEFAULT '',
    csrf_token TEXT NOT NULL,
    owner_email TEXT NOT NULL,
    device_label TEXT NOT NULL DEFAULT 'Unknown Device',
    remember_device INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','revoked')),
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    last_rotated_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT,
    revoked_reason TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_owner_sessions_status ON owner_sessions(status, expires_at);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id(prefix: str = "id") -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def audit_event_digest(row) -> str:
    """Compute the existing audit-chain entry digest."""
    payload = (
        f"{row['prev_hash']}|{row['event_id']}|{row['task_id'] or ''}|{row['agent_id']}|"
        f"{row['event_type']}|{row['summary']}|{row['details_json']}|{row['created_at']}"
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class Database:
    """Thread-safe SQLite WAL database wrapper."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.path), timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=15000;")
        return conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.executescript(SCHEMA_SQL)
                now = utc_now_iso()
                conn.execute(
                    "INSERT OR IGNORE INTO system_control (id, mode, reason, updated_by, updated_at) "
                    "VALUES (1, 'running', 'initialized', 'system', ?)",
                    (now,),
                )
            finally:
                conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute("BEGIN IMMEDIATE")
                yield conn
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            finally:
                conn.close()

    @contextmanager
    def read_snapshot(self) -> Iterator[sqlite3.Connection]:
        """Read a consistent WAL snapshot without acquiring the writer lock."""
        conn = self._connect()
        try:
            conn.execute("PRAGMA query_only=ON")
            conn.execute("BEGIN")
            yield conn
        finally:
            conn.close()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> None:
        with self._lock:
            conn = self._connect()
            try:
                conn.execute(sql, params)
            finally:
                conn.close()

    def query_all(self, sql: str, params: tuple[Any, ...] = ()) -> List[Dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                rows = conn.execute(sql, params).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> Optional[Dict[str, Any]]:
        with self._lock:
            conn = self._connect()
            try:
                row = conn.execute(sql, params).fetchone()
                return dict(row) if row else None
            finally:
                conn.close()

    def append_event(
        self,
        agent_id: str,
        event_type: str,
        summary: str,
        details: Optional[Dict[str, Any]] = None,
        task_id: Optional[str] = None,
    ) -> str:
        """Append a tamper-evident hash-chained execution event."""
        with self.transaction() as conn:
            return self.append_event_in_transaction(conn, agent_id, event_type, summary, details, task_id)

    def append_event_in_transaction(
        self, conn: sqlite3.Connection, agent_id: str, event_type: str,
        summary: str, details: Optional[Dict[str, Any]] = None,
        task_id: Optional[str] = None,
    ) -> str:
        """Append to the audit chain in the caller's existing write transaction."""
        if not conn.in_transaction:
            raise RuntimeError("Audit event requires an active transaction.")
        event_id = new_id("evt")
        now = utc_now_iso()
        clean_summary = redact_secrets(summary)[:1000]
        details_str = redact_secrets(json.dumps(details or {}, ensure_ascii=False, sort_keys=True))[:16_000]
        prev = conn.execute(
            "SELECT entry_hash FROM execution_events ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        prev_hash = prev["entry_hash"] if prev else "GENESIS"
        payload = f"{prev_hash}|{event_id}|{task_id or ''}|{agent_id}|{event_type}|{clean_summary}|{details_str}|{now}"
        entry_hash = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        conn.execute(
            "INSERT INTO execution_events "
            "(event_id, task_id, agent_id, event_type, summary, details_json, prev_hash, entry_hash, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (event_id, task_id, agent_id, event_type, clean_summary, details_str, prev_hash, entry_hash, now),
        )
        return event_id

    def verify_event_chain(self) -> Dict[str, Any]:
        rows = self.query_all("SELECT * FROM execution_events ORDER BY seq ASC")
        expected_prev = "GENESIS"
        for row in rows:
            if row["prev_hash"] != expected_prev:
                return {"ok": False, "checked": len(rows), "broken_at_seq": row["seq"], "reason": "prev_hash_mismatch"}
            calc = audit_event_digest(row)
            if calc != row["entry_hash"]:
                return {"ok": False, "checked": len(rows), "broken_at_seq": row["seq"], "reason": "entry_hash_mismatch"}
            expected_prev = row["entry_hash"]
        return {"ok": True, "checked": len(rows), "head_hash": expected_prev}

    def integrity_check(self) -> Dict[str, Any]:
        res = self.query_one("PRAGMA integrity_check")
        ok = bool(res and list(res.values())[0] == "ok")
        chain = self.verify_event_chain()
        return {"sqlite_ok": ok, "audit_chain": chain}

    def upsert_register(
        self,
        item_key: str,
        category: str,
        title: str,
        status: str,
        evidence: str = "",
        owner_action_required: str = "",
    ) -> None:
        now = utc_now_iso()
        rid = f"reg_{hashlib.sha256(item_key.encode()).hexdigest()[:12]}"
        self.execute(
            "INSERT INTO dev_register (id, category, item_key, title, status, evidence, owner_action_required, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(item_key) DO UPDATE SET "
            "category=excluded.category, title=excluded.title, status=excluded.status, "
            "evidence=excluded.evidence, owner_action_required=excluded.owner_action_required, updated_at=excluded.updated_at",
            (rid, category, item_key, title, status, redact_secrets(evidence), owner_action_required, now),
        )

    def get_control_mode(self) -> Dict[str, Any]:
        row = self.query_one("SELECT * FROM system_control WHERE id = 1")
        return row or {"mode": "running", "reason": "", "updated_by": "system", "updated_at": utc_now_iso()}

    def set_control_mode(self, mode: str, updated_by: str, reason: str = "") -> Dict[str, Any]:
        if mode not in {"running", "paused", "emergency_stop"}:
            raise ValueError(f"Invalid control mode: {mode}")
        now = utc_now_iso()
        self.execute(
            "UPDATE system_control SET mode = ?, reason = ?, updated_by = ?, updated_at = ? WHERE id = 1",
            (mode, redact_secrets(reason)[:300], updated_by, now),
        )
        self.append_event("chief-supervisor", f"control_{mode}", f"System mode set to {mode}: {reason}", {"by": updated_by})
        return self.get_control_mode()
