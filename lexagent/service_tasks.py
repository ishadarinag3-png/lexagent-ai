"""Owner-controlled service task submission (Phase 3, mocked execution).

Narrow scopes: task:submit creates pending proposals; task:approve decides.
Read/worker tokens gain nothing here. Execution is deterministic mock only
unless the owner explicitly enables real dispatch (default off); even then
this module performs no external/credit-consuming calls.
State lives in SQLite (service_tasks) so restarts preserve proposals,
approvals and idempotency. NOTE: service_tasks is deliberately NOT in
Firestore SYNC_TABLES (instructions may be sensitive); Cloud Run container
replacement without a durable DB volume loses it — see docs/PHASE3-INTEGRATION.md.
"""
from __future__ import annotations

import hashlib
import secrets
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, Optional

from lexagent.db import Database, new_id, utc_now_iso
from lexagent.security import redact_secrets, scan_untrusted_text

SCHEMA = """
CREATE TABLE IF NOT EXISTS service_tasks (
    id TEXT PRIMARY KEY,
    idempotency_key TEXT UNIQUE NOT NULL,
    instruction TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending_owner_approval',
    plan_json TEXT NOT NULL DEFAULT '{}',
    estimated_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_cost_inr REAL NOT NULL DEFAULT 0,
    reserved_tokens INTEGER NOT NULL DEFAULT 0,
    actual_tokens INTEGER NOT NULL DEFAULT 0,
    actual_cost_inr REAL NOT NULL DEFAULT 0,
    report_json TEXT NOT NULL DEFAULT '{}',
    submitted_by TEXT NOT NULL DEFAULT 'service:task_submit',
    decided_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT
);
"""

TERMINAL = {"completed", "rejected", "cancelled", "failed"}


class ServiceTaskError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


PENDING_CAP = 20
PROPOSAL_TTL_DAYS = 7


def ensure_schema(db: Database) -> None:
    db.execute(SCHEMA.strip().rstrip(";"))
    cols = {r["name"] for r in db.query_all("PRAGMA table_info(service_tasks)")}
    if "content_hash" not in cols:
        try:
            db.execute("ALTER TABLE service_tasks ADD COLUMN content_hash TEXT NOT NULL DEFAULT ''")
        except Exception:
            pass  # concurrent ensure_schema: another thread added it


AUTH_SCHEMA = """
CREATE TABLE IF NOT EXISTS approval_authorizations (
    id TEXT PRIMARY KEY,
    task_id TEXT NOT NULL,
    token_hash TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    used_at TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


def mint_approval_authorization(db: Database, task_id: str, actor: str,
                                ttl_seconds: int = 300) -> Dict[str, Any]:
    """Short-lived, single-use, task+content-bound approval authorization.
    Minting scope (task:approve) alone cannot approve; the nonce must be
    presented once within TTL. Raw nonce returned once, hash stored."""
    ensure_schema(db)
    db.execute(AUTH_SCHEMA.strip().rstrip(";"))
    _expire_stale(db)
    row = db.query_one("SELECT * FROM service_tasks WHERE id = ?", (task_id,))
    if not row:
        raise ServiceTaskError(404, "Task not found.")
    if row["status"] not in ("pending_owner_approval", "paused"):
        raise ServiceTaskError(409, "Task is not awaiting approval.")
    raw = "apv_" + secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    expires = now + timedelta(seconds=max(30, min(900, ttl_seconds)))
    db.execute(
        "INSERT INTO approval_authorizations (id, task_id, token_hash, content_hash,"
        " expires_at, created_by, created_at) VALUES (?,?,?,?,?,?,?)",
        (new_id("apvauth"), task_id, hashlib.sha256(raw.encode()).hexdigest(),
         row.get("content_hash") or hashlib.sha256(row["instruction"].encode()).hexdigest(),
         expires.isoformat(), actor, now.isoformat()))
    db.append_event("chief-supervisor", "approval_authorization_minted",
                    f"Approval authorization minted for {task_id} by {actor} (single-use, short-lived).",
                    {"task_id": task_id, "actor": actor, "outcome": "minted"})
    return {"approval_authorization": raw, "task_id": task_id,
            "content_hash": row.get("content_hash", ""), "expires_at": expires.isoformat()}


def _expire_stale(db: Database) -> None:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=PROPOSAL_TTL_DAYS)).isoformat()
    db.execute(
        "UPDATE service_tasks SET status='expired', reserved_tokens=0, updated_at=?"
        " WHERE status='pending_owner_approval' AND created_at < ?",
        (utc_now_iso(), cutoff))


def _view(row: Dict[str, Any], created: Optional[bool] = None,
          include_instruction: bool = True) -> Dict[str, Any]:
    plan = json.loads(row.get("plan_json") or "{}")
    report = json.loads(row.get("report_json") or "{}")
    out = {
        "id": row["id"],
        "status": row["status"],
        "instruction": row["instruction"] if include_instruction else None,
        "content_hash": row.get("content_hash") or hashlib.sha256(row["instruction"].encode()).hexdigest(),
        "plan": {
            "selected_agents": plan.get("selected_agents", []),
            "tasks": [
                {"key": t.get("key"), "agent": t.get("agent"), "title": t.get("title"),
                 "kind": t.get("kind"), "depends_on": t.get("depends_on", [])}
                for t in plan.get("tasks", [])
            ],
        },
        "estimated": {"tokens": row["estimated_tokens"], "cost_inr": row["estimated_cost_inr"]},
        "actual": {"tokens": row["actual_tokens"], "cost_inr": row["actual_cost_inr"],
                   "credits": 0},
        "report": report,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "completed_at": row.get("completed_at"),
    }
    if created is not None:
        out["created"] = created
    return out


def get_task(db: Database, task_id: str, include_instruction: bool = True) -> Dict[str, Any]:
    ensure_schema(db)
    _expire_stale(db)
    row = db.query_one("SELECT * FROM service_tasks WHERE id = ?", (task_id,))
    if not row:
        raise ServiceTaskError(404, "Task not found.")
    return _view(row, include_instruction=include_instruction)


def submit_task(db: Database, planner: Callable[[str], Dict[str, Any]],
                instruction: str, idempotency_key: str, submitted_by: str) -> Dict[str, Any]:
    ensure_schema(db)
    instruction = (instruction or "").strip()
    if len(instruction) < 3 or len(instruction) > 2000:
        raise ServiceTaskError(422, "Instruction must be 3-2000 characters.")
    if not idempotency_key or len(idempotency_key) > 128:
        raise ServiceTaskError(422, "idempotency_key is required (max 128 chars).")
    scan = scan_untrusted_text(instruction, source="service_task")
    if not scan.safe:
        raise ServiceTaskError(422, "Instruction rejected by prompt-injection screening.")
    if redact_secrets(instruction) != instruction:
        raise ServiceTaskError(422, "Instruction contains credential-shaped material; rejected.")
    _expire_stale(db)
    existing = db.query_one(
        "SELECT * FROM service_tasks WHERE idempotency_key = ?", (idempotency_key,))
    if existing:
        if existing["instruction"] != redact_secrets(instruction) or existing["submitted_by"] != submitted_by:
            raise ServiceTaskError(409, "Idempotency key already used with different payload/submitter.")
        return _view(existing, created=False)
    pending = db.query_one(
        "SELECT COUNT(*) AS n FROM service_tasks WHERE status='pending_owner_approval'")
    if pending and int(pending["n"]) >= PENDING_CAP:
        raise ServiceTaskError(429, "Pending proposal cap reached; decide existing tasks first.")
    plan = planner(instruction)
    agents = plan.get("selected_agents", [])
    estimated = 500 * max(1, len(plan.get("tasks", [])))
    now = utc_now_iso()
    task_id = new_id("svctask")
    try:
        db.execute(
            "INSERT INTO service_tasks (id, idempotency_key, instruction, status, plan_json,"
            " estimated_tokens, estimated_cost_inr, submitted_by, created_at, updated_at, content_hash)"
            " VALUES (?,?,?,'pending_owner_approval',?,?,0,?,?,?,?)",
            (task_id, idempotency_key, redact_secrets(instruction),
             json.dumps(plan, ensure_ascii=False), estimated, submitted_by, now, now,
             hashlib.sha256(redact_secrets(instruction).encode()).hexdigest()),
        )
    except Exception:
        # Concurrent duplicate submit: unique idempotency_key wins, return winner.
        existing = db.query_one(
            "SELECT * FROM service_tasks WHERE idempotency_key = ?", (idempotency_key,))
        if existing:
            if existing["instruction"] != redact_secrets(instruction) or existing["submitted_by"] != submitted_by:
                raise ServiceTaskError(409, "Idempotency key already used with different payload/submitter.")
            return _view(existing, created=False)
        raise
    db.append_event("chief-supervisor", "service_task_submitted",
                    f"Service task {task_id} pending owner approval ({len(agents)} agents).",
                    {"task_id": task_id})
    return get_task(db, task_id) | {"created": True}


def _transition(db: Database, task_id: str, allowed: set, new_status: str,
                decided_by: str) -> Dict[str, Any]:
    ensure_schema(db)
    now = utc_now_iso()
    placeholders = ",".join("?" for _ in allowed)
    with db.transaction() as conn:
        cur = conn.execute(
            f"UPDATE service_tasks SET status = ?, decided_by = ?, updated_at = ?,"
            f" reserved_tokens = 0"
            f" WHERE id = ? AND status IN ({placeholders})",
            (new_status, decided_by, now, task_id, *sorted(allowed)),
        )
        if cur.rowcount == 0:
            row = conn.execute("SELECT status FROM service_tasks WHERE id = ?",
                               (task_id,)).fetchone()
            if row is None:
                raise ServiceTaskError(404, "Task not found.")
            raise ServiceTaskError(
                409, f"Task in status '{row[0]}' cannot transition to '{new_status}' (replay/conflict).")
    db.append_event("chief-supervisor", f"service_task_{new_status}",
                    f"Service task {task_id} -> {new_status} by {decided_by}.",
                    {"task_id": task_id, "actor": decided_by, "outcome": new_status})
    return get_task(db, task_id)


def approve_task(db: Database, settings: Any, task_id: str, decided_by: str,
                 expected_content_hash: str = "",
                 approval_authorization: str = "") -> Dict[str, Any]:
    ensure_schema(db)
    _expire_stale(db)
    mode = db.get_control_mode()["mode"]
    if mode != "running":
        raise ServiceTaskError(409, f"Emergency-stop/control mode '{mode}' blocks approval/dispatch.")
    row = db.query_one("SELECT * FROM service_tasks WHERE id = ?", (task_id,))
    if not row:
        raise ServiceTaskError(404, "Task not found.")
    cap = int(getattr(settings, "daily_token_cap", 200_000) or 0)
    if cap and int(row["estimated_tokens"]) > cap:
        raise ServiceTaskError(409, "Estimated tokens exceed daily cap; approval fail-closed.")
    # Atomic approve + reserve; concurrent approves: only one wins.
    now = utc_now_iso()
    if expected_content_hash:
        actual_hash = row.get("content_hash") or hashlib.sha256(row["instruction"].encode()).hexdigest()
        if expected_content_hash != actual_hash:
            raise ServiceTaskError(409, "Approval content-hash mismatch; task changed since review.")
    is_owner_direct = "@" in decided_by  # owner session/bearer, fresh auth upstream
    if not is_owner_direct:
        if not approval_authorization:
            raise ServiceTaskError(403, "Single-use approval authorization required (mint first).")
    with db.transaction() as conn:
        if not is_owner_direct:
            conn.execute(AUTH_SCHEMA.strip().rstrip(";"))
            auth = conn.execute(
                "SELECT * FROM approval_authorizations WHERE task_id=? AND token_hash=?"
                " AND used_at IS NULL", (task_id,
                hashlib.sha256(approval_authorization.encode()).hexdigest())).fetchone()
            if auth is None or "@" not in str(auth["created_by"]):
                raise ServiceTaskError(403, "Approval authorization must be owner-minted; standing credential cannot self-approve.")
            if datetime.now(timezone.utc).isoformat() >= auth["expires_at"]:
                raise ServiceTaskError(403, "Approval authorization expired.")
            actual_hash = row.get("content_hash") or hashlib.sha256(row["instruction"].encode()).hexdigest()
            if auth["content_hash"] != actual_hash:
                raise ServiceTaskError(409, "Approval authorization content-hash mismatch.")
            cur = conn.execute(
                "UPDATE approval_authorizations SET used_at=? WHERE id=? AND used_at IS NULL",
                (utc_now_iso(), auth["id"]))
            if cur.rowcount == 0:
                raise ServiceTaskError(409, "Approval authorization already used (single-use).")
        # Emergency-stop TOCTOU recheck inside the approval transaction.
        mode_row = conn.execute("SELECT mode FROM system_control WHERE id = 1").fetchone()
        if mode_row and mode_row[0] != "running":
            raise ServiceTaskError(409, f"Emergency-stop/control mode '{mode_row[0]}' blocks approval.")
        today = datetime.now(timezone.utc).date().isoformat()
        reserved = conn.execute(
            "SELECT COALESCE(SUM(reserved_tokens),0) FROM service_tasks"
            " WHERE status IN ('approved','approved_pending_real_dispatch')"
            " OR (status='completed' AND substr(completed_at,1,10)=?)", (today,)).fetchone()[0]
        if cap and reserved + int(row["estimated_tokens"]) > cap:
            raise ServiceTaskError(409, "Budget reservation would exceed daily cap; fail-closed.")
        cur = conn.execute(
            "UPDATE service_tasks SET status='approved', reserved_tokens=estimated_tokens,"
            " decided_by=?, updated_at=? WHERE id=? AND status IN ('pending_owner_approval','paused')",
            (decided_by, now, task_id))
        if cur.rowcount == 0:
            raise ServiceTaskError(409, "Approval replay/conflict: task is not pending approval.")
    db.append_event("chief-supervisor", "service_task_approved",
                    f"Service task {task_id} approved by {decided_by} (mock execution).",
                    {"task_id": task_id, "actor": decided_by, "outcome": "approved",
                     "content_hash": row.get("content_hash", "")})
    execution_mode = (getattr(settings, "execution_mode", "mock") or "mock").lower()
    real_enabled = bool(getattr(settings, "real_dispatch_enabled", False))
    if execution_mode != "mock" and not real_enabled:
        db.execute("UPDATE service_tasks SET status='approved_pending_real_dispatch', updated_at=? WHERE id=?",
                   (utc_now_iso(), task_id))
        return get_task(db, task_id)
    if execution_mode != "mock" and real_enabled:
        # Real dispatch is a separate owner-approved deployment step; never
        # launch credit-consuming work from this module.
        db.execute("UPDATE service_tasks SET status='approved_pending_real_dispatch', updated_at=? WHERE id=?",
                   (utc_now_iso(), task_id))
        return get_task(db, task_id)
    return _run_mock(db, task_id)


def _run_mock(db: Database, task_id: str) -> Dict[str, Any]:
    if db.get_control_mode()["mode"] != "running":
        db.execute("UPDATE service_tasks SET status='paused', reserved_tokens=0, updated_at=?"
                   " WHERE id=? AND status='approved'", (utc_now_iso(), task_id))
        raise ServiceTaskError(409, "Emergency stop before execution; task paused, nothing executed.")
    row = db.query_one("SELECT * FROM service_tasks WHERE id = ?", (task_id,))
    plan = json.loads(row["plan_json"] or "{}")
    steps = [{"key": t.get("key"), "agent": t.get("agent"), "status": "mock_completed",
              "summary": f"Mocked {t.get('kind')} — no external execution, no credits consumed."}
             for t in plan.get("tasks", [])]
    report = {
        "executor": "mock",
        "steps": steps,
        "test_results": {"mocked": True, "passed": len(steps), "failed": 0},
        "summary": "Deterministic mock execution complete. No model, network, or paid service used.",
    }
    now = utc_now_iso()
    with db.transaction() as conn:
        cur = conn.execute(
            "UPDATE service_tasks SET status='completed', actual_tokens=0, actual_cost_inr=0,"
            " report_json=?, updated_at=?, completed_at=? WHERE id=? AND status='approved'",
            (json.dumps(report, ensure_ascii=False), now, now, task_id))
        if cur.rowcount == 0:
            raise ServiceTaskError(409, "Duplicate execution prevented: task no longer approved.")
    db.append_event("chief-supervisor", "service_task_mock_completed",
                    f"Service task {task_id} mock-completed ({len(steps)} steps, 0 credits).",
                    {"task_id": task_id})
    return get_task(db, task_id)


def reject_task(db, task_id, decided_by):
    return _transition(db, task_id, {"pending_owner_approval", "paused"}, "rejected", decided_by)


def pause_task(db, task_id, decided_by):
    return _transition(db, task_id,
                       {"pending_owner_approval", "approved", "approved_pending_real_dispatch"},
                       "paused", decided_by)


def cancel_task(db, task_id, decided_by):
    return _transition(db, task_id,
                       {"pending_owner_approval", "approved", "approved_pending_real_dispatch", "paused"},
                       "cancelled", decided_by)
