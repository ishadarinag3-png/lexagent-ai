"""Canonical, privacy-minimized V5 proposals and single-use approvals.

Only fixed read-only engineering plans can enter real deterministic audit mode.
No provider call, workflow dispatch, repository write or deployment occurs here.
"""
from datetime import timedelta
from hashlib import sha256
import json
import secrets
import httpx

from lexagent.durable_execution import DurableExecution, ExecutionDenied, ATTEMPT_MINUTES
from lexagent.security import detect_confidential_data, redact_secrets, scan_untrusted_text
from lexagent.service_tasks import ServiceTaskError, PENDING_CAP, PROPOSAL_TTL_DAYS
from lexagent.repair_candidate import REPAIR_GOAL, REPAIR_ID

TABLE = "service_proposals"
INDEX = "service_pending"
AUDIT_AGENTS = ["chief-supervisor", "software-architect", "qa-testing", "cybersecurity", "independent-auditor"]
AUDIT_GOAL = "Inspect the approved V5 repository structure, test inventory and static security; report findings without changes."
AUDIT_PLAN = {"selected_agents": AUDIT_AGENTS, "tasks": [
    {"key": "arch", "agent": "software-architect", "title": "Inspect repository architecture", "kind": "map_repo"},
    {"key": "qa", "agent": "qa-testing", "title": "Inspect test inventory (not test execution)", "kind": "qa_check"},
    {"key": "sec", "agent": "cybersecurity", "title": "Run local static security checks", "kind": "security_scan"},
    {"key": "audit", "agent": "independent-auditor", "title": "Check audit integrity", "kind": "independent_audit"},
]}


REPAIR_AGENTS = ["chief-supervisor", "debugging-repair", "independent-auditor"]
REPAIR_PLAN = {"selected_agents": REPAIR_AGENTS, "tasks": [
    {"key": "repair", "agent": "debugging-repair", "title": "Prepare pinned origin-guard candidate and run fixed regression", "kind": REPAIR_ID},
    {"key": "audit", "agent": "independent-auditor", "title": "Check audit integrity", "kind": "independent_audit"},
]}


def digest(value):
    return sha256(value.encode()).hexdigest()


class DurableServiceTasks(DurableExecution):
    def _row(self, task_id):
        row, stamp = self._read(TABLE, task_id, optional=True)
        if row is None:
            raise ServiceTaskError(404, "Task not found.")
        return row, stamp

    def _index(self):
        index, stamp = self._read(INDEX, "global", optional=True)
        index = index if index is not None else {"pending": {}}
        if not isinstance(index.get("pending"), dict):
            raise ExecutionDenied("Invalid proposal index.")
        now = self.now().isoformat()
        # Entries have fixed expiration; never extend by replay.
        index["pending"] = {k: v for k, v in index["pending"].items() if v > now}
        return index, stamp

    def _status(self, row):
        if row["status"] in {"pending_owner_approval", "paused"} and row["expires_at"] <= self.now().isoformat():
            return "expired"
        return row["status"]

    def _view(self, row, *, created=None):
        status = self._status(row)
        report = row.get("report", {})
        completed_at = row.get("completed_at")
        if row.get("run_id"):
            job = self.get(row["run_id"])
            if job is None:
                raise ExecutionDenied("Linked execution missing.")
            status = job["status"]
            completed_at = job["completed_at"]
            repair = row["mode"] == "deterministic_cloud_repair"
            report = {"executor": row["mode"], "summary": (
                "Pinned repair candidate prepared and regression verified; not published." if repair and status == "completed" else
                "Repair candidate queued or not completed; no publication." if repair else
                "Read-only repository inspection; no model or repository write." if status == "completed" else
                "Read-only audit queued or not completed; no success claimed."),
                      "steps": [{"key": o["agent_id"], "agent": o["agent_id"], "status": "completed" if o["ok"] else "failed",
                                 "summary": "Recorded deterministic tool outcome."} for o in job["agent_outputs"]],
                      "test_results": {"mocked": False, "passed": 0, "failed": 0},
                      "run_id": job["id"], "revision": job.get("revision"),
                      "metrics": [o.get("metrics", {}) for o in job["agent_outputs"]]}
            if repair:
                candidate = next((o.get("repair") for o in job["agent_outputs"] if o.get("repair")), None)
                if candidate:
                    report["repair"] = candidate
                    report["test_results"] = {"mocked": False, "passed": candidate["tests_passed"], "failed": candidate["tests_failed"]}
        result = {"id": row["id"], "status": status, "instruction": None,
                  "content_hash": row["content_hash"], "plan": row["plan"],
                  "estimated": {"tokens": row["estimated_tokens"], "cost_inr": 0},
                  "reserved": {"tokens": row.get("reserved_tokens", 0), "cost_inr": 0},
                  "actual": {"tokens": row.get("actual_tokens", 0), "cost_inr": 0, "credits": 0},
                  "report": report, "created_at": row["created_at"],
                  "updated_at": row["updated_at"], "completed_at": completed_at}
        if created is not None:
            result["created"] = created
        return result

    def submit(self, instruction, key, actor, planner):
        instruction = instruction.strip()
        if (not 3 <= len(instruction) <= 2000 or not 8 <= len(key) <= 128
                or not scan_untrusted_text(instruction, source="service_task").safe
                or redact_secrets(instruction) != instruction or detect_confidential_data(instruction)["blocked"]):
            raise ServiceTaskError(422, "Invalid or confidential instruction.")
        task_id = "svctask_" + digest(key)
        content_hash = digest(instruction)
        identity = "owner" if "@" in actor else actor
        existing, _ = self._read(TABLE, task_id, optional=True)
        if existing:
            if existing["content_hash"] != content_hash or existing["submitted_by"] != identity:
                raise ServiceTaskError(409, "Idempotency payload conflict.")
            return self._view(existing, created=False)
        index, stamp = self._index()
        if len(index["pending"]) >= PENDING_CAP:
            raise ServiceTaskError(429, "Pending proposal cap reached.")
        if self.settings.execution_mode not in {"mock", "audit", "repair"}:
            raise ServiceTaskError(409, "Unsupported execution mode.")
        mode = "mock" if self.settings.execution_mode == "mock" else "deterministic_cloud_audit"
        if mode == "mock":
            raw = planner(instruction)
            # The planner is a trusted rule-based function. Never retain its raw instruction/input.
            plan = {"selected_agents": raw["selected_agents"], "tasks": [
                {k: t[k] for k in ("key", "agent", "title", "kind") if k in t} for t in raw["tasks"]]}
        else:
            # No arbitrary instructions are executed by the cloud audit template.
            if instruction == REPAIR_GOAL and self.settings.execution_mode == "repair":
                mode = "deterministic_cloud_repair"
                plan = json.loads(json.dumps(REPAIR_PLAN))
            elif instruction == AUDIT_GOAL:
                plan = json.loads(json.dumps(AUDIT_PLAN))
            else:
                raise ServiceTaskError(422, "Only the displayed, fixed engineering templates are available.")
        now = self.now()
        row = {"id": task_id, "content_hash": content_hash, "submitted_by": identity,
               "plan": plan, "mode": mode, "status": "pending_owner_approval", "version": 1,
               "estimated_tokens": 500 * max(1, len(plan["tasks"])) if mode == "mock" else 0,
               "created_at": now.isoformat(), "updated_at": now.isoformat(),
               "expires_at": (now + timedelta(days=PROPOSAL_TTL_DAYS)).isoformat(), "completed_at": None}
        index["pending"][task_id] = row["expires_at"]
        try:
            self._commit([self._write(TABLE, task_id, row, None), self._write(INDEX, "global", index, stamp),
                          self._audit("proposal_submitted", task_id, identity,
                                      content_hash=content_hash, mode=mode)])
        except ExecutionDenied:
            existing, _ = self._read(TABLE, task_id, optional=True)  # ambiguous commit reconcile
            if existing and existing["content_hash"] == content_hash and existing["submitted_by"] == identity:
                return self._view(existing, created=False)
            raise
        return self._view(row, created=True)

    def fetch(self, task_id):
        row, _ = self._row(task_id)
        return self._view(row)

    def list_metadata(self, limit=20):
        # Scope read-only users to metadata; never return instructions or nonces.
        try:
            rows = [json.loads(r["state"]) for r in self.fs.list_rows(TABLE)]
            rows.sort(key=lambda r: r["created_at"], reverse=True)
            output = []
            for row in rows[:limit]:
                view = self._view(row)
                output.append({**{k: view[k] for k in ("id", "status", "created_at", "updated_at", "completed_at")},
                               "assigned_agent": "chief-supervisor"})
            return output
        except (httpx.HTTPError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            raise ExecutionDenied("Shared proposal listing unavailable.") from exc

    def mint(self, task_id, actor):
        row, stamp = self._row(task_id)
        control, guard = self._running()
        if self._status(row) not in {"pending_owner_approval", "paused"}:
            raise ServiceTaskError(409, "Task is not awaiting approval.")
        raw = "apv_" + secrets.token_urlsafe(32)
        expires = (self.now() + timedelta(minutes=5)).isoformat()
        row["nonce"] = {"hash": digest(raw), "expires_at": expires, "epoch": control["epoch"],
                        "version": row["version"], "actor": "owner" if "@" in actor else actor}
        self._commit([guard, self._write(TABLE, task_id, row, stamp),
                      self._audit("approval_minted", task_id, row["nonce"]["actor"],
                                  epoch=control["epoch"], version=row["version"])])
        return {"approval_authorization": raw, "task_id": task_id,
                "content_hash": row["content_hash"], "expires_at": expires}

    def approve(self, task_id, actor, expected_hash, authorization):
        row, stamp = self._row(task_id)
        control, guard = self._running()
        if self._status(row) not in {"pending_owner_approval", "paused"}:
            raise ServiceTaskError(409, "Approval replay/conflict.")
        nonce = row.get("nonce", {})
        if (not authorization or nonce.get("hash") != digest(authorization)
                or nonce.get("epoch") != control["epoch"] or nonce.get("version") != row["version"]
                or nonce.get("actor") != "owner" or actor != "service:task_approve"
                or nonce.get("expires_at", "") <= self.now().isoformat()):
            raise ServiceTaskError(403, "Fresh single-use authorization required.")
        if not expected_hash or expected_hash != row["content_hash"]:
            raise ServiceTaskError(409, "Approval content hash mismatch.")
        index, index_stamp = self._index()
        index["pending"].pop(task_id, None)
        row.pop("nonce", None)
        now = self.now().isoformat()
        row.update(version=row["version"] + 1, updated_at=now,
                   reserved_tokens=row["estimated_tokens"], actual_tokens=0)
        extra = []
        if row["mode"] == "mock":
            if (type(self.settings.daily_token_cap) is not int or self.settings.daily_token_cap <= 0
                    or row["estimated_tokens"] > self.settings.daily_token_cap):
                raise ServiceTaskError(409, "Estimate exceeds configured cap.")
            steps = [{"key": t["key"], "agent": t["agent"], "status": "mock_completed",
                      "summary": "Mock only; no tools or model executed."} for t in row["plan"]["tasks"]]
            row.update(status="completed", completed_at=now, report={"executor": "mock", "steps": steps,
                       "summary": "Deterministic mock only.", "test_results": {"mocked": True, "passed": len(steps), "failed": 0}})
        else:
            repair = row["mode"] == "deterministic_cloud_repair"
            if (not self.settings.real_dispatch_enabled or
                    self.settings.execution_mode not in ({"repair"} if repair else {"audit", "repair"})):
                raise ServiceTaskError(409, "Deterministic execution is disabled.")
            monthly, month_stamp = self._monthly()
            if monthly["reserved_minutes"] + ATTEMPT_MINUTES > monthly["cap"]:
                raise ServiceTaskError(409, "Monthly budget unavailable.")
            run_id = "cloud_" + digest(task_id)
            job = {"id": run_id, "goal": REPAIR_GOAL if repair else AUDIT_GOAL,
                   "selected_agents": REPAIR_AGENTS if repair else AUDIT_AGENTS,
                   "run_mode": "website_repair" if repair else "website_audit", "status": "queued_cloud", "fence": 0, "epoch": 0,
                   "worker_id": "", "expires": "", "inflight": None, "completed_keys": [],
                   "agent_outputs": [], "created_at": now, "updated_at": now, "completed_at": None}
            # Bind approval, single-use token consumption and job creation atomically.
            extra = [self._write("execution_jobs", run_id, job, None),
                     self._write("execution_monthly", monthly["month"], monthly, month_stamp)]
            row.update(status="queued_cloud", run_id=run_id)
        self._commit([guard, self._write(TABLE, task_id, row, stamp),
                      self._write(INDEX, "global", index, index_stamp), *extra,
                      self._audit("proposal_approved", task_id, "owner" if "@" in actor else actor,
                                  content_hash=row["content_hash"], epoch=control["epoch"],
                                  reserved_tokens=row["reserved_tokens"], actual_tokens=0)])
        return self._view(row)

    def action(self, task_id, action, actor=""):
        row, stamp = self._row(task_id)
        if row.get("run_id"):
            if action != "cancel":
                raise ServiceTaskError(409, "Linked cloud jobs can only be cancelled here.")
            self.cancel(row["run_id"])
            return self._view(row)
        status = self._status(row)
        if status not in {"pending_owner_approval", "paused"} or (status == "paused" and action == "pause"):
            raise ServiceTaskError(409, "Task is not eligible for this action.")
        new_status = {"pause": "paused", "cancel": "cancelled", "reject": "rejected"}[action]
        index, index_stamp = self._index()
        if new_status != "paused":
            index["pending"].pop(task_id, None)
        row.pop("nonce", None)
        now = self.now().isoformat()
        row.update(status=new_status, version=row["version"] + 1, updated_at=now,
                   completed_at=now if new_status != "paused" else None)
        self._commit([self._write(TABLE, task_id, row, stamp), self._write(INDEX, "global", index, index_stamp),
                      self._audit("proposal_" + new_status, task_id, actor, version=row["version"])])
        return self._view(row)
