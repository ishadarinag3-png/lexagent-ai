"""Durable task queue with DAG deps, idempotency, worker leases, heartbeats, checkpoints, retries, approvals, and A2A bus."""

from __future__ import annotations

import json
from hashlib import sha256
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence

from lexagent.agents import AGENT_BY_ID
from lexagent.db import Database, new_id, utc_now_iso
from lexagent.security import redact_secrets


def _future_iso(seconds: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


def _parse_json(raw: Optional[str], default: Any) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return default


class TaskQueue:
    """SQLite-backed durable orchestration queue."""

    def __init__(self, db: Database):
        self.db = db

    def admit_supervised_run(
        self, *, run_id: str, instruction: str, initiated_by: str, source: str,
        plan: Dict[str, Any], planning_source: str, llm_note: str, control_stamp: str,
    ) -> bool:
        """Atomically admit a validated local Chief plan and all delegations.

        No runnable partial DAG is visible if any write fails. A stop/resume
        during planning invalidates the admission, even if mode is running again.
        """
        selected = plan["selected_agents"]
        tasks = plan["tasks"]
        if (not isinstance(selected, list) or not all(isinstance(a, str) and a in AGENT_BY_ID for a in selected)
                or len(selected) != len(set(selected)) or "chief-supervisor" not in selected
                or not isinstance(tasks, list) or not 1 <= len(tasks) < len(AGENT_BY_ID)):
            raise ValueError("Invalid Chief plan roster.")
        key_to_id: Dict[str, str] = {}
        assigned = set()
        for t in tasks:
            key, agent, deps = t["key"], t["agent"], t["depends_on"]
            if (not isinstance(key, str) or not key or key in key_to_id
                    or agent not in selected or agent == "chief-supervisor" or agent in assigned
                    or not isinstance(deps, list) or any(not isinstance(d, str) or d not in key_to_id for d in deps)
                    or len(deps) != len(set(deps)) or not isinstance(t.get("input", {}), dict)
                    or "kind" in t.get("input", {}) or not isinstance(t["kind"], str)
                    or type(t.get("requires_approval", False)) is not bool
                    or type(t.get("approval_reason", "")) is not str):
                raise ValueError("Invalid Chief plan task or dependency.")
            key_to_id[key] = new_id("tsk")
            assigned.add(agent)
        audit = tasks[-1]
        if (assigned != set(selected) - {"chief-supervisor"} or audit["agent"] != "independent-auditor"
                or audit["kind"] != "independent_audit" or set(audit["depends_on"]) != set(key_to_id) - {audit["key"]}):
            raise ValueError("Chief plan must end with complete independent audit fan-in.")
        with self.db.transaction() as conn:
            control = conn.execute("SELECT mode, updated_at FROM system_control WHERE id=1").fetchone()
            if not control or control["mode"] != "running" or control["updated_at"] != control_stamp:
                return False
            now = utc_now_iso()
            conn.execute(
                "INSERT INTO runs (id,goal,initiated_by,source,status,selected_agents_json,summary,report_json,created_at,updated_at) "
                "VALUES (?,?,?,?,'running',?,'',?,?,?)",
                (run_id, redact_secrets(instruction), initiated_by, source, json.dumps(selected),
                 json.dumps({"planning_source": planning_source, "llm_note": llm_note}), now, now))
            self.db.append_event_in_transaction(conn, "chief-supervisor", "run_started",
                f"Chief planned {len(tasks)} tasks for {len(selected)} agents",
                {"run_id": run_id, "selected_agents": selected})
            for t in tasks:
                task_id = key_to_id[t["key"]]
                deps = [key_to_id[key] for key in t["depends_on"]]
                agent, title = t["agent"], redact_secrets(t["title"])[:240]
                req_approval = bool(t.get("requires_approval", False))
                approval_reason = redact_secrets(t.get("approval_reason", ""))[:500]
                task_status = "awaiting_approval" if req_approval else ("pending" if deps else "queued")
                approval_status = "pending" if req_approval else "none"
                conn.execute(
                    "INSERT INTO tasks (id,parent_id,goal,title,assigned_agent,status,depends_on_json,idempotency_key,"
                    "input_json,timeout_seconds,requires_approval,approval_status,created_at,updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (task_id, run_id, redact_secrets(instruction), title, agent,
                     task_status, json.dumps(deps), f"{run_id}:{t['key']}",
                     redact_secrets(json.dumps({"kind": t["kind"], **t.get("input", {})}, ensure_ascii=False)),
                     AGENT_BY_ID[agent].budget.timeout_seconds, int(req_approval), approval_status, now, now))
                if req_approval:
                    aid = new_id("apr")
                    conn.execute(
                        "INSERT INTO approvals (id, task_id, action_type, title, rationale, payload_json, requested_by, status, created_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
                        (aid, task_id, t["kind"], title, approval_reason,
                         redact_secrets(json.dumps({"run_id": run_id, "task_key": t["key"], **t.get("input", {})}, ensure_ascii=False)),
                         agent, now))
                    self.db.append_event_in_transaction(conn, agent, "approval_requested",
                        f"Approval requested: {title}", {"approval_id": aid, "action_type": t["kind"]}, task_id)
                self.db.append_event_in_transaction(conn, agent, "task_enqueued", f"Task queued: {title}",
                    {"priority": 5, "depends_on": deps, "requires_approval": req_approval}, task_id)
                conn.execute(
                    "INSERT INTO agent_messages (id,task_id,from_agent,to_agent,msg_type,payload_json,provenance,created_at) "
                    "VALUES (?,?,?,?,'delegate',?,'internal',?)",
                    (new_id("msg"), task_id, "chief-supervisor", agent,
                     json.dumps({"title": title, "kind": t["kind"], "depends_on": deps}, ensure_ascii=False), now))
        return True

    def enqueue(
        self,
        *,
        goal: str,
        title: str,
        assigned_agent: str,
        description: str = "",
        parent_id: Optional[str] = None,
        depends_on: Optional[Sequence[str]] = None,
        idempotency_key: Optional[str] = None,
        input_data: Optional[Dict[str, Any]] = None,
        priority: int = 5,
        max_retries: int = 2,
        timeout_seconds: int = 300,
        requires_approval: bool = False,
        approval_action_type: str = "",
        approval_reason: str = "",
    ) -> Dict[str, Any]:
        task_id = new_id("tsk")
        now = utc_now_iso()
        deps = list(depends_on or [])
        status = "awaiting_approval" if requires_approval else ("pending" if deps else "queued")
        approval_status = "pending" if requires_approval else "none"
        clean_title = redact_secrets(title)[:240]
        clean_desc = redact_secrets(description)[:2000]
        safe_input = input_data or {}
        with self.db.transaction() as conn:
            if idempotency_key:
                existing = conn.execute("SELECT * FROM tasks WHERE idempotency_key = ?", (idempotency_key,)).fetchone()
                if existing:
                    return self._hydrate(dict(existing))
            conn.execute(
                "INSERT INTO tasks ("
                "id, parent_id, goal, title, description, assigned_agent, status, priority, depends_on_json, "
                "idempotency_key, input_json, checkpoint_json, result_json, error_message, attempts, max_retries, "
                "timeout_seconds, requires_approval, approval_status, created_at, updated_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '{}', '{}', '', 0, ?, ?, ?, ?, ?, ?)",
                (
                    task_id,
                    parent_id,
                    redact_secrets(goal),
                    clean_title,
                    clean_desc,
                    assigned_agent,
                    status,
                    priority,
                    json.dumps(deps),
                    idempotency_key,
                    redact_secrets(json.dumps(safe_input, ensure_ascii=False)),
                    max_retries,
                    timeout_seconds,
                    1 if requires_approval else 0,
                    approval_status,
                    now,
                    now,
                ),
            )
            if requires_approval:
                aid = new_id("apr")
                act_type = (approval_action_type or str(safe_input.get("kind") or "task_approval"))[:80]
                rationale = redact_secrets(approval_reason or str(safe_input.get("approval_reason") or clean_desc or clean_title))[:1000]
                conn.execute(
                    "INSERT INTO approvals (id, task_id, action_type, title, rationale, payload_json, requested_by, status, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
                    (
                        aid,
                        task_id,
                        act_type,
                        clean_title,
                        rationale,
                        redact_secrets(json.dumps(safe_input, ensure_ascii=False)),
                        assigned_agent,
                        now,
                    ),
                )
                self.db.append_event_in_transaction(
                    conn,
                    assigned_agent,
                    "approval_requested",
                    f"Approval requested: {title}",
                    {"approval_id": aid, "action_type": act_type},
                    task_id,
                )
            self.db.append_event_in_transaction(
                conn,
                assigned_agent,
                "task_enqueued",
                f"Task queued: {title}",
                {"priority": priority, "depends_on": deps, "requires_approval": requires_approval},
                task_id,
            )
        return self.get(task_id)  # type: ignore[return-value]

    def _hydrate(self, row: Dict[str, Any]) -> Dict[str, Any]:
        d = dict(row)
        d["depends_on"] = _parse_json(d.pop("depends_on_json", "[]"), [])
        d["input"] = _parse_json(d.pop("input_json", "{}"), {})
        d["checkpoint"] = _parse_json(d.pop("checkpoint_json", "{}"), {})
        d["result"] = _parse_json(d.pop("result_json", "{}"), {})
        d["requires_approval"] = bool(d.get("requires_approval"))
        return d

    def get(self, task_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM tasks WHERE id = ?", (task_id,))
        return self._hydrate(row) if row else None

    def list_tasks(
        self,
        *,
        status: Optional[str] = None,
        parent_id: Optional[str] = None,
        agent_id: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        sql = "SELECT * FROM tasks WHERE 1=1"
        params: List[Any] = []
        if status:
            sql += " AND status = ?"
            params.append(status)
        if parent_id:
            sql += " AND parent_id = ?"
            params.append(parent_id)
        if agent_id:
            sql += " AND assigned_agent = ?"
            params.append(agent_id)
        sql += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        return [self._hydrate(r) for r in self.db.query_all(sql, tuple(params))]

    def ready_tasks(self, parent_id: Optional[str] = None) -> List[Dict[str, Any]]:
        """Promote pending tasks whose DAG dependencies are all completed; return runnable tasks."""
        mode = self.db.get_control_mode()["mode"]
        if mode != "running":
            return []
        self.recover_expired_leases()
        sql = "SELECT * FROM tasks WHERE status IN ('pending','queued')"
        params: List[Any] = []
        if parent_id:
            sql += " AND parent_id = ?"
            params.append(parent_id)
        sql += " ORDER BY priority ASC, created_at ASC"
        rows = self.db.query_all(sql, tuple(params))
        runnable: List[Dict[str, Any]] = []
        for r in rows:
            t = self._hydrate(r)
            enabled = self.db.query_one("SELECT enabled FROM agent_state WHERE agent_id = ?", (t["assigned_agent"],))
            if enabled is not None and not enabled["enabled"]:
                self.mark_blocked(t["id"], "Assigned specialist is disabled by the owner.")
                continue
            if t["requires_approval"] and t["approval_status"] != "approved":
                continue
            deps = t["depends_on"]
            if not deps:
                runnable.append(t)
                continue
            placeholders = ",".join("?" for _ in deps)
            dep_rows = self.db.query_all(
                f"SELECT id, status, parent_id FROM tasks WHERE id IN ({placeholders})", tuple(deps)
            )
            if any(dr["parent_id"] != t["parent_id"] for dr in dep_rows):
                self.mark_blocked(t["id"], "Upstream dependency belongs to a different run.")
                continue
            status_map = {dr["id"]: dr["status"] for dr in dep_rows}
            # The read-only independent auditor must see negative evidence, too.
            # Never grant this dependency exception to ordinary specialists.
            is_audit = t["assigned_agent"] == "independent-auditor" and t["input"].get("kind") == "independent_audit"
            terminal = {"completed", "failed", "blocked", "cancelled"}
            if any(d not in status_map for d in deps):
                self.mark_blocked(t["id"], "Upstream dependency is missing.")
                continue
            if not is_audit and any(status_map[d] in {"failed", "blocked", "cancelled"} for d in deps):
                self.mark_blocked(t["id"], "Upstream dependency failed or was cancelled.")
                continue
            if all(status_map[d] in terminal if is_audit else status_map[d] == "completed" for d in deps):
                if t["status"] == "pending":
                    self.db.execute(
                        "UPDATE tasks SET status = 'queued', updated_at = ? WHERE id = ? AND status='pending'",
                        (utc_now_iso(), t["id"]),
                    )
                    t["status"] = "queued"
                runnable.append(t)
        return runnable

    def claim_lease(self, task_id: str, worker_id: str, lease_seconds: int = 120) -> bool:
        return self._claim(task_id, worker_id, lease_seconds, handoffs=False) is not None

    def claim_lease_with_handoffs(self, task_id: str, worker_id: str,
                                  lease_seconds: int = 120) -> Optional[List[Dict[str, Any]]]:
        """Chief-local atomic claim plus run-bound prerequisite evidence.

        The worker is the registered specialist selected by Chief, not a remote
        caller. An empty list is a successful root claim; None denies execution.
        Only metadata and a digest of persisted evidence cross agent boundaries.
        """
        return self._claim(task_id, worker_id, lease_seconds, handoffs=True)

    def claim_supervised(self, task_id: str, agent_id: str, lease_seconds: int = 120):
        """Chief-only claim: return evidence plus the exact committed attempt/control fence."""
        return self._claim(task_id, agent_id, lease_seconds, handoffs=True, fenced=True)

    def _claim(self, task_id: str, worker_id: str, lease_seconds: int,
               *, handoffs: bool, fenced: bool = False):
        evidence: List[Dict[str, Any]] = []
        with self.db.transaction() as conn:
            now = utc_now_iso()
            exp = _future_iso(lease_seconds)
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            mode = conn.execute("SELECT mode, updated_at FROM system_control WHERE id = 1").fetchone()
            if not row or row["status"] != "queued" or not mode or mode["mode"] != "running":
                return None
            enabled = conn.execute("SELECT enabled FROM agent_state WHERE agent_id = ?", (row["assigned_agent"],)).fetchone()
            if (enabled is not None and not enabled["enabled"]) or (row["requires_approval"] and row["approval_status"] != "approved"):
                return None
            if row["attempts"] > row["max_retries"]:
                return None
            if handoffs:
                if worker_id != row["assigned_agent"] or worker_id not in AGENT_BY_ID or not row["parent_id"]:
                    return None
                try:
                    deps = json.loads(row["depends_on_json"])
                    inp = json.loads(row["input_json"])
                except (TypeError, ValueError):
                    return None
                if (not isinstance(deps, list) or len(deps) > len(AGENT_BY_ID) - 1
                        or any(not isinstance(d, str) or not d or d == task_id for d in deps)
                        or len(set(deps)) != len(deps) or not isinstance(inp, dict)):
                    return None
                is_audit = worker_id == "independent-auditor" and inp.get("kind") == "independent_audit"
                # Revalidate from the canonical local queue inside the same
                # transaction as claim; never trust stale planner/ready output.
                for dep in deps:
                    source = conn.execute("SELECT id, parent_id, assigned_agent, status, result_json FROM tasks WHERE id = ?", (dep,)).fetchone()
                    if (source is None or source["parent_id"] != row["parent_id"]
                            or source["assigned_agent"] not in AGENT_BY_ID):
                        return None
                    if source["status"] not in ({"completed", "failed", "blocked", "cancelled"} if is_audit else {"completed"}):
                        return None
                    raw = source["result_json"]
                    try:
                        result = json.loads(raw)
                    except (TypeError, ValueError):
                        return None
                    ok = source["status"] == "completed" and isinstance(result, dict) and result.get("ok") is True
                    if not is_audit and not ok:
                        return None
                    evidence.append({
                        "run_id": row["parent_id"], "source_task_id": source["id"],
                        "source_agent": source["assigned_agent"], "target_task_id": task_id,
                        "target_agent": worker_id, "status": source["status"], "result_ok": ok,
                        "result_sha256": sha256(raw.encode("utf-8")).hexdigest(),
                    })
                # Stable identity prevents duplicate messages on retry/restart;
                # a changed prerequisite result creates a different receipt.
                for item in evidence:
                    payload = json.dumps(item, sort_keys=True, separators=(",", ":"))
                    msg_id = "msg_handoff_" + sha256(payload.encode("utf-8")).hexdigest()
                    conn.execute(
                        "INSERT OR IGNORE INTO agent_messages (id, task_id, from_agent, to_agent, msg_type, payload_json, provenance, created_at) "
                        "VALUES (?, ?, ?, ?, 'handoff', ?, 'dependency_evidence', ?)",
                        (msg_id, task_id, item["source_agent"], worker_id, payload, now),
                    )
            conn.execute(
                "UPDATE tasks SET status = 'running', lease_owner = ?, lease_expires_at = ?, heartbeat_at = ?, "
                "attempts = attempts + 1, updated_at = ? WHERE id = ?",
                (worker_id, exp, now, now, task_id),
            )
            self.db.append_event_in_transaction(conn, worker_id, "lease_claimed",
                f"Claimed lease for {task_id}", {"expires_at": exp, "handoff_count": len(evidence)}, task_id)
        if fenced:
            return {"evidence": evidence, "attempt": row["attempts"] + 1,
                    "claim_stamp": now, "control_stamp": mode["updated_at"],
                    "task": self._hydrate(dict(row))}
        return evidence

    @staticmethod
    def _supervised_row(conn, task_id, agent_id, fence, now):
        row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        control = conn.execute("SELECT mode, updated_at FROM system_control WHERE id=1").fetchone()
        enabled = conn.execute("SELECT enabled FROM agent_state WHERE agent_id=?", (agent_id,)).fetchone()
        if (not row or not control or control["mode"] != "running"
                or control["updated_at"] != fence["control_stamp"]
                or row["status"] != "running" or row["lease_owner"] != agent_id
                or row["assigned_agent"] != agent_id or row["attempts"] != fence["attempt"]
                or row["heartbeat_at"] != fence["claim_stamp"]
                or not row["lease_expires_at"] or row["lease_expires_at"] <= now
                or (enabled is not None and not enabled["enabled"])
                or (row["requires_approval"] and row["approval_status"] != "approved")):
            return None
        return row

    def prepare_supervised(self, task_id, agent_id, fence):
        """Persist the executing checkpoint only while this exact claim is valid."""
        with self.db.transaction() as conn:
            now = utc_now_iso()
            row = self._supervised_row(conn, task_id, agent_id, fence, now)
            if row is None:
                return False
            cp = {**_parse_json(row["checkpoint_json"], {}), "stage": "executing",
                  "agent": agent_id, "attempt": fence["attempt"]}
            conn.execute("UPDATE tasks SET checkpoint_json=?, updated_at=? WHERE id=?",
                         (redact_secrets(json.dumps(cp, ensure_ascii=False)), now, task_id))
        return True

    def finish_supervised(self, task_id, agent_id, fence, result, *, error="", retryable=True):
        """Commit outcome and sanitized Chief report atomically; stale results cannot become evidence."""
        ok = isinstance(result, dict) and result.get("ok") is True and not error
        result = result if isinstance(result, dict) else {"ok": False}
        raw = redact_secrets(json.dumps(result, ensure_ascii=False))
        clean_error = redact_secrets(error)[:1500]
        with self.db.transaction() as conn:
            now = utc_now_iso()
            row = self._supervised_row(conn, task_id, agent_id, fence, now)
            if row is None:
                return None
            status = "completed" if ok else (
                "queued" if retryable and row["attempts"] <= row["max_retries"] else "failed")
            cp = _parse_json(row["checkpoint_json"], {})
            if not ok:
                cp.update(stage="failed", last_error=clean_error)
            conn.execute("UPDATE tasks SET status=?, result_json=?, error_message=?, checkpoint_json=?, "
                         "lease_owner=NULL, lease_expires_at=NULL, updated_at=?, completed_at=? WHERE id=?",
                         (status, raw, clean_error, redact_secrets(json.dumps(cp, ensure_ascii=False)),
                          now, now if ok else None, task_id))
            payload = {"attempt": fence["attempt"], "ok": ok, "status": status,
                       "result_sha256": sha256(raw.encode()).hexdigest()}
            kind = "report" if ok else "escalation"
            if ok and agent_id == "independent-auditor" and result.get("verdict") in {"approved", "issues_flagged"}:
                payload["verdict"] = result["verdict"]
                kind = "review_result"
            msg_id = "msg_supervised_" + sha256(
                json.dumps([task_id, fence["attempt"], fence["claim_stamp"]]).encode()).hexdigest()
            conn.execute("INSERT INTO agent_messages "
                         "(id,task_id,from_agent,to_agent,msg_type,payload_json,provenance,created_at) "
                         "VALUES (?,?,?,?,?,?,?,?)",
                         (msg_id, task_id, agent_id, "chief-supervisor", kind,
                          json.dumps(payload), "supervised_result", now))
            event = "task_completed" if ok else ("task_retry_scheduled" if status == "queued" else "task_failed")
            self.db.append_event_in_transaction(conn, agent_id, event, f"Supervised task {status}",
                {"attempt": fence["attempt"], "result_sha256": payload["result_sha256"]}, task_id)
        return status

    def heartbeat(self, task_id: str, worker_id: str, lease_seconds: int = 120) -> bool:
        now = utc_now_iso()
        exp = _future_iso(lease_seconds)
        with self.db.transaction() as conn:
            cur = conn.execute(
                "UPDATE tasks SET heartbeat_at = ?, lease_expires_at = ?, updated_at = ? "
                "WHERE id = ? AND lease_owner = ? AND status = 'running'",
                (now, exp, now, task_id, worker_id),
            )
            return cur.rowcount == 1

    def save_checkpoint(self, task_id: str, checkpoint: Dict[str, Any]) -> None:
        now = utc_now_iso()
        self.db.execute(
            "UPDATE tasks SET checkpoint_json = ?, updated_at = ? WHERE id = ? AND status NOT IN ('completed','failed','cancelled')",
            (redact_secrets(json.dumps(checkpoint, ensure_ascii=False)), now, task_id),
        )
        self.db.append_event("chief-supervisor", "checkpoint_saved", f"Checkpoint saved for {task_id}", checkpoint, task_id=task_id)

    def complete(self, task_id: str, agent_id: str, result: Dict[str, Any]) -> None:
        now = utc_now_iso()
        self.db.execute(
            "UPDATE tasks SET status = 'completed', result_json = ?, error_message = '', lease_owner = NULL, "
            "lease_expires_at = NULL, updated_at = ?, completed_at = ? WHERE id = ? "
            "AND status IN ('running','queued','pending')",
            (redact_secrets(json.dumps(result, ensure_ascii=False)), now, now, task_id),
        )
        self.db.append_event(agent_id, "task_completed", f"Completed {task_id}", {"keys": list(result.keys())}, task_id=task_id)

    def fail_or_retry(self, task_id: str, agent_id: str, error: str, checkpoint: Optional[Dict[str, Any]] = None, *, result: Optional[Dict[str, Any]] = None, retryable: bool = True) -> str:
        """Bounded retry logic: requeue if attempts <= max_retries, else mark failed."""
        now = utc_now_iso()
        clean_err = redact_secrets(error)[:1500]
        row = self.db.query_one("SELECT attempts, max_retries, checkpoint_json FROM tasks WHERE id = ?", (task_id,))
        attempts = int(row["attempts"]) if row else 1
        max_retries = int(row["max_retries"]) if row else 0
        if retryable and attempts <= max_retries:
            new_status = "queued"
            evt_type = "task_retry_scheduled"
        else:
            new_status = "failed"
            evt_type = "task_failed"
        cp_clause = ", checkpoint_json = ?" if checkpoint is not None else ""
        params: List[Any] = [new_status, clean_err, now]
        if checkpoint is not None:
            merged = {**_parse_json(row["checkpoint_json"] if row else None, {}), **checkpoint}
            params.append(redact_secrets(json.dumps(merged, ensure_ascii=False)))
        if result is not None:
            cp_clause += ", result_json = ?"
            params.append(redact_secrets(json.dumps(result, ensure_ascii=False)))
        params.append(task_id)
        self.db.execute(
            f"UPDATE tasks SET status = ?, error_message = ?, lease_owner = NULL, lease_expires_at = NULL, updated_at = ?{cp_clause} WHERE id = ? AND status NOT IN ('completed','cancelled')",
            tuple(params),
        )
        self.db.append_event(agent_id, evt_type, clean_err, {"attempts": attempts, "max_retries": max_retries}, task_id=task_id)
        return new_status

    def mark_blocked(self, task_id: str, reason: str) -> None:
        with self.db.transaction() as conn:
            changed = conn.execute(
                "UPDATE tasks SET status='blocked', error_message=?, updated_at=? WHERE id=? AND status IN ('pending','queued')",
                (redact_secrets(reason)[:500], utc_now_iso(), task_id)).rowcount
            if changed:
                self.db.append_event_in_transaction(conn, "chief-supervisor", "task_blocked", reason, task_id=task_id)

    def reassign(self, task_id: str, new_agent: str, reason: str) -> None:
        self.db.execute(
            "UPDATE tasks SET assigned_agent = ?, status = 'queued', lease_owner = NULL, lease_expires_at = NULL, updated_at = ? WHERE id = ?",
            (new_agent, utc_now_iso(), task_id),
        )
        self.send_message("chief-supervisor", new_agent, "handoff", {"reason": reason}, task_id=task_id)
        self.db.append_event("chief-supervisor", "task_reassigned", f"Reassigned {task_id} -> {new_agent}: {reason}", task_id=task_id)

    def recover_expired_leases(self) -> int:
        recovered = []
        with self.db.transaction() as conn:
            now = utc_now_iso()
            expired = conn.execute(
                "SELECT id, assigned_agent, attempts, max_retries FROM tasks WHERE status='running' AND lease_expires_at <= ?",
                (now,)).fetchall()
            for row in expired:
                status = "queued" if row["attempts"] <= row["max_retries"] else "failed"
                conn.execute("UPDATE tasks SET status=?, error_message=?, lease_owner=NULL, "
                             "lease_expires_at=NULL, updated_at=? WHERE id=?",
                             (status, "Worker lease expired — recovered automatically", now, row["id"]))
                self.db.append_event_in_transaction(conn, row["assigned_agent"], "task_lease_expired",
                    f"Expired lease recovered: {status}", task_id=row["id"])
                recovered.append(row["id"])
        return len(recovered)

    def send_message(
        self,
        from_agent: str,
        to_agent: str,
        msg_type: str,
        payload: Dict[str, Any],
        *,
        task_id: Optional[str] = None,
        provenance: str = "internal",
    ) -> str:
        msg_id = new_id("msg")
        self.db.execute(
            "INSERT INTO agent_messages (id, task_id, from_agent, to_agent, msg_type, payload_json, provenance, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                msg_id,
                task_id,
                from_agent,
                to_agent,
                msg_type,
                redact_secrets(json.dumps(payload, ensure_ascii=False)),
                provenance,
                utc_now_iso(),
            ),
        )
        return msg_id

    def list_messages(self, task_id: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        if task_id:
            rows = self.db.query_all(
                "SELECT * FROM agent_messages WHERE task_id = ? ORDER BY created_at ASC LIMIT ?", (task_id, limit)
            )
        else:
            rows = self.db.query_all("SELECT * FROM agent_messages ORDER BY created_at DESC LIMIT ?", (limit,))
        for r in rows:
            r["payload"] = _parse_json(r.pop("payload_json", "{}"), {})
        return rows

    def request_approval(
        self,
        *,
        action_type: str,
        title: str,
        requested_by: str,
        rationale: str = "",
        payload: Optional[Dict[str, Any]] = None,
        task_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        aid = new_id("apr")
        now = utc_now_iso()
        self.db.execute(
            "INSERT INTO approvals (id, task_id, action_type, title, rationale, payload_json, requested_by, status, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)",
            (
                aid,
                task_id,
                action_type,
                redact_secrets(title)[:240],
                redact_secrets(rationale)[:1000],
                redact_secrets(json.dumps(payload or {}, ensure_ascii=False)),
                requested_by,
                now,
            ),
        )
        self.db.append_event(requested_by, "approval_requested", f"Approval requested: {title}", {"approval_id": aid, "action_type": action_type}, task_id=task_id)
        return self.db.query_one("SELECT * FROM approvals WHERE id = ?", (aid,)) or {"id": aid}

    def decide_approval(self, approval_id: str, decision: str, decided_by: str, note: str = "") -> Optional[Dict[str, Any]]:
        """Decide a pending approval exactly once; replays/re-decisions are rejected."""
        if decision not in {"approved", "rejected"}:
            raise ValueError("decision must be 'approved' or 'rejected'")
        row = self.db.query_one("SELECT * FROM approvals WHERE id = ?", (approval_id,))
        if not row:
            return None
        now = utc_now_iso()
        with self.db.transaction() as conn:
            cur = conn.execute(
                "UPDATE approvals SET status = ?, decided_by = ?, decision_note = ?, decided_at = ? "
                "WHERE id = ? AND status = 'pending'",
                (decision, decided_by, redact_secrets(note)[:500], now, approval_id),
            )
            if cur.rowcount != 1:
                raise ValueError("Approval has already been decided; replay rejected.")
            if row.get("task_id"):
                new_task_status = "queued" if decision == "approved" else "cancelled"
                conn.execute(
                    "UPDATE tasks SET approval_status = ?, status = ?, updated_at = ? "
                    "WHERE id = ? AND approval_status = 'pending'",
                    (decision, new_task_status, now, row["task_id"]),
                )
        self.db.append_event(
            "chief-supervisor",
            f"approval_{decision}",
            f"Approval {approval_id} {decision} by {decided_by}",
            {"note": note},
            task_id=row.get("task_id"),
        )
        return self.db.query_one("SELECT * FROM approvals WHERE id = ?", (approval_id,))

    def list_approvals(self, status: Optional[str] = None) -> List[Dict[str, Any]]:
        if status:
            rows = self.db.query_all("SELECT * FROM approvals WHERE status = ? ORDER BY created_at DESC", (status,))
        else:
            rows = self.db.query_all("SELECT * FROM approvals ORDER BY created_at DESC")
        for r in rows:
            r["payload"] = _parse_json(r.pop("payload_json", "{}"), {})
        return rows
