"""Canonical cloud job state, independent of the asynchronous SQLite mirror.

Firestore REST conditional commits atomically compare every document involved.
A failed/ambiguous commit is never treated as authorization or retried blindly.
Interrupted in-flight work is quarantined, not automatically replayed.
"""
import json
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import httpx

from lexagent.agents import AGENT_BY_ID
from lexagent.model_router import VERIFIED_FREE_GEMINI_MODELS
from lexagent.security import detect_confidential_data, redact_secrets

LEASE = timedelta(minutes=3)
# Chief workflow has timeout-minutes: 12. Charge a full attempt, never refund.
ATTEMPT_MINUTES = 12
TERMINAL = {"completed", "completed_with_issues", "failed", "cancelled",
            "blocked_pii", "blocked_quota", "blocked_budget_unverified", "needs_review"}
MODES = {"running", "paused", "emergency_stop"}


class ExecutionDenied(Exception):
    pass


def _now():
    return datetime.now(timezone.utc)


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,120}", value):
        raise ExecutionDenied("Invalid identifier.")
    return value


def _fields(state):
    raw = json.dumps(state, ensure_ascii=True, allow_nan=False)
    if len(raw.encode()) > 120_000:
        raise ExecutionDenied("Execution record exceeds bound.")
    return {"state": {"stringValue": raw}}


class DurableExecution:
    def __init__(self, sync, settings, clock=_now):
        self.fs, self.settings, self.clock = sync, settings, clock

    def _read(self, table, key, *, optional=False):
        _id(key)
        try:
            r = self.fs._client.get(
                f"{self.fs.base_url}/{self.fs.collection_name(table)}/{key}",
                headers=self.fs._headers())
            if r.status_code == 404 and optional:
                return None, None
            r.raise_for_status()
            d = r.json()
            state = json.loads(d["fields"]["state"]["stringValue"])
            if not isinstance(state, dict) or not isinstance(d["updateTime"], str) or not d["updateTime"]:
                raise ValueError("bad state")
            return state, d["updateTime"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            raise ExecutionDenied("Shared execution authority unavailable.") from exc

    def _write(self, table, key, state, stamp):
        return {"update": {"name": self.fs._doc_path(table, _id(key)), "fields": _fields(state)},
                "currentDocument": {"updateTime": stamp} if stamp else {"exists": False}}

    def _commit(self, writes):
        try:
            r = self.fs._client.post(f"{self.fs.base_url}:commit",
                                     headers=self.fs._headers(), json={"writes": writes})
            r.raise_for_status()
            body = r.json()
            if not body.get("commitTime") or len(body.get("writeResults", [])) != len(writes):
                raise ValueError("unconfirmed commit")
        except (httpx.HTTPError, ValueError, TypeError, RuntimeError) as exc:
            raise ExecutionDenied("Shared commit denied or uncertain; do not retry blindly.") from exc

    def control(self):
        state, stamp = self._read("execution_control", "global")
        if state.get("mode") not in MODES or type(state.get("epoch")) is not int or state["epoch"] < 1:
            raise ExecutionDenied("Invalid shared control.")
        return state, stamp

    def set_control(self, mode):
        if mode not in MODES:
            raise ExecutionDenied("Invalid control mode.")
        old, stamp = self._read("execution_control", "global", optional=True)
        if old is not None and (type(old.get("epoch")) is not int or old["epoch"] < 1
                                or old.get("mode") not in MODES):
            raise ExecutionDenied("Invalid shared control.")
        # First bootstrap must be stopped; only subsequent explicit owner action resumes.
        if old is None and mode == "running":
            raise ExecutionDenied("Initialize shared control in stopped mode first.")
        state = {"mode": mode, "epoch": (old or {}).get("epoch", 0) + 1}
        self._commit([self._write("execution_control", "global", state, stamp)])
        return state

    def _running(self):
        control, stamp = self.control()
        if control["mode"] != "running" or self.settings.free_tier_only is not True:
            raise ExecutionDenied("Shared execution stopped or free-tier disabled.")
        return control, self._write("execution_control", "global", control, stamp)

    def _monthly(self):
        month = self.clock().strftime("%Y-%m")
        state, stamp = self._read("execution_monthly", month)
        cap = self.settings.monthly_actions_minute_cap
        used = state.get("reserved_minutes")
        if (state.get("month") != month or state.get("enabled") is not True
                or state.get("free_tier_verified") is not True
                or type(cap) is not int or cap <= 0 or cap > 2000
                or type(state.get("cap")) is not int or state["cap"] != cap
                or type(used) is not int or not 0 <= used <= cap):
            raise ExecutionDenied("Monthly budget not verified.")
        return state, stamp

    def budget(self, lease=None):
        self._running()
        month, _ = self._monthly()
        active = False
        if lease:
            job, _, _, _ = self._leased(*lease)
            active = job.get("reserved_month") == month["month"]
        return {"month_utc": month["month"], "estimated_billed_minutes": month["reserved_minutes"],
                "safe_monthly_minute_cap": month["cap"],
                "github_free_private_minutes": 2000,
                "minutes_remaining_before_stop": month["cap"] - month["reserved_minutes"],
                "allowed_to_dispatch": active or month["reserved_minutes"] + ATTEMPT_MINUTES <= month["cap"],
                "accounting": "conservative_reserved_minutes_not_provider_billing"}

    def create(self, run_id, goal, agents, mode):
        _, guard = self._running()
        if not self.budget()["allowed_to_dispatch"]:
            raise ExecutionDenied("Monthly cap exhausted.")
        if (not isinstance(goal, str) or len(goal) > 2000 or detect_confidential_data(goal)["blocked"]
                or not agents or len(agents) != len(set(agents))
                or any(a not in AGENT_BY_ID for a in agents)
                or mode not in {"queued", "test_all_21", "discover_models"}):
            raise ExecutionDenied("Invalid or confidential work.")
        now = self.clock().isoformat()
        job = {"id": _id(run_id), "goal": redact_secrets(goal), "selected_agents": agents,
               "run_mode": mode, "status": "queued_cloud", "fence": 0, "epoch": 0,
               "worker_id": "", "expires": "", "inflight": None, "completed_keys": [],
               "agent_outputs": [], "created_at": now, "updated_at": now, "completed_at": None}
        self._commit([guard, self._write("execution_jobs", run_id, job, None)])
        return job

    def get(self, run_id):
        return self._read("execution_jobs", run_id, optional=True)[0]

    def list(self):
        try:
            rows = self.fs.list_rows("execution_jobs")
            jobs = [json.loads(r["state"]) for r in rows]
            if any(not isinstance(j, dict) or not j.get("id") for j in jobs):
                raise ValueError("invalid job")
            return sorted(jobs, key=lambda j: j["created_at"])
        except (httpx.HTTPError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            raise ExecutionDenied("Shared execution listing unavailable.") from exc

    def _expired(self, job):
        try:
            return datetime.fromisoformat(job["expires"]) <= self.clock()
        except (ValueError, TypeError, KeyError):
            raise ExecutionDenied("Invalid lease expiry.")

    def next(self):
        control, _ = self.control()
        if control["mode"] != "running":
            return None
        for job in self.list():
            if job["status"] == "queued_cloud" or (job["status"] == "running_cloud"
                    and (job["epoch"] != control["epoch"] or self._expired(job))):
                return job
        return None

    def _validate_repository_job_mode(self, job):
        mode = job.get("run_mode")
        if mode == "website_repair" and (self.settings.real_dispatch_enabled is not True
                                         or self.settings.execution_mode != "repair"):
            raise ExecutionDenied("Repository repair mode is disabled.")
        if mode == "website_audit" and (self.settings.real_dispatch_enabled is not True
                                        or self.settings.execution_mode not in {"audit", "repair"}):
            raise ExecutionDenied("Repository audit mode is disabled.")

    def claim(self, run_id, worker):
        _id(worker)
        control, guard = self._running()
        job, stamp = self._read("execution_jobs", run_id)
        self._validate_repository_job_mode(job)
        if job["status"] == "running_cloud":
            if job["epoch"] == control["epoch"] and not self._expired(job):
                raise ExecutionDenied("Active lease.")
            if job["inflight"] is not None:
                job.update(status="needs_review", fence=job["fence"] + 1,
                           updated_at=self.clock().isoformat())
                self._commit([guard, self._write("execution_jobs", run_id, job, stamp)])
                raise ExecutionDenied("Interrupted work requires owner reconciliation.")
        elif job["status"] != "queued_cloud":
            raise ExecutionDenied("Run is not claimable.")
        monthly, month_stamp = self._monthly()
        if monthly["reserved_minutes"] + ATTEMPT_MINUTES > monthly["cap"]:
            raise ExecutionDenied("Monthly cap exhausted.")
        monthly["reserved_minutes"] += ATTEMPT_MINUTES
        job.update(status="running_cloud", worker_id=worker, fence=job["fence"] + 1,
                   epoch=control["epoch"], expires=(self.clock()+LEASE).isoformat(),
                   reserved_month=monthly["month"], updated_at=self.clock().isoformat())
        receipt = {"run_id": run_id, "fence": job["fence"], "month": monthly["month"],
                   "minutes": ATTEMPT_MINUTES}
        self._commit([guard, self._write("execution_jobs", run_id, job, stamp),
                      self._write("execution_monthly", monthly["month"], monthly, month_stamp),
                      self._write("execution_attempts", uuid4().hex, receipt, None)])
        return {**job, "ok": True, "run_id": run_id, "control_mode": "running"}

    def _leased(self, run_id, worker, fence):
        control, guard = self._running()
        job, stamp = self._read("execution_jobs", run_id)
        self._validate_repository_job_mode(job)
        if (type(fence) is not int or job["fence"] != fence or job["worker_id"] != worker
                or job["status"] != "running_cloud" or job["epoch"] != control["epoch"]
                or self._expired(job) or job.get("reserved_month") != self.clock().strftime("%Y-%m")):
            raise ExecutionDenied("Stale or invalid lease.")
        return job, stamp, control, guard

    def begin_step(self, run_id, worker, fence, agent):
        job, stamp, _, guard = self._leased(run_id, worker, fence)
        allowed = ["metadata-discovery"] if job["run_mode"] == "discover_models" else job["selected_agents"]
        if agent not in allowed or job["inflight"] is not None or agent in job["completed_keys"]:
            raise ExecutionDenied("Step is not authorized or already started.")
        job.update(inflight=agent, expires=(self.clock()+LEASE).isoformat(),
                   updated_at=self.clock().isoformat())
        self._commit([guard, self._write("execution_jobs", run_id, job, stamp)])
        return {"ok": True}

    def reservation_guards(self, run_id, worker, fence, tokens):
        job, stamp, _, guard = self._leased(run_id, worker, fence)
        if job["run_mode"] in {"website_audit", "website_repair"}:
            raise ExecutionDenied("Deterministic repository jobs have no provider authority.")
        if tokens > 0 and job["inflight"] is None:
            raise ExecutionDenied("No authorized in-flight step.")
        # Validate month again, including explicit disable, and bind its version.
        monthly, month_stamp = self._monthly()
        return [guard, self._write("execution_jobs", run_id, job, stamp),
                self._write("execution_monthly", monthly["month"], monthly, month_stamp)]

    def progress(self, run_id, worker, fence, payload):
        job, stamp, _, guard = self._leased(run_id, worker, fence)
        status = payload.get("status", "running_cloud")
        if not isinstance(status, str) or status not in TERMINAL | {"running_cloud"} or status == "needs_review":
            raise ExecutionDenied("Invalid status.")
        key = payload.get("completed_key")
        if key is not None:
            if key != job["inflight"] or key in job["completed_keys"]:
                raise ExecutionDenied("Unexpected or repeated completion.")
            entry = payload.get("agent_output", {})
            if key != "metadata-discovery":
                if not isinstance(entry, dict) or entry.get("agent_id") != key or type(entry.get("ok")) is not bool:
                    raise ExecutionDenied("Invalid step result.")
                # Store only allowlisted telemetry, never raw prompts, output, evidence or logs.
                safe = {"agent_id": key, "ok": entry["ok"], "response": "", "error": "",
                        "tool_calls": [], "model": "none", "provider": "none"}
                for field in ("tokens_in", "tokens_out"):
                    v = entry.get(field, 0)
                    if type(v) is not int or not 0 <= v <= 10_000_000:
                        raise ExecutionDenied("Invalid usage.")
                    safe[field] = v
                kind = entry.get("inference_type")
                safe["inference_type"] = kind if kind in {"live_llm", "deterministic_only", "blocked_pii", "blocked_quota", "error", "mock"} else "error"
                if entry.get("model") in VERIFIED_FREE_GEMINI_MODELS and entry.get("provider") == "gemini":
                    safe.update(model=entry["model"], provider="gemini")
                latency = entry.get("latency_ms", 0)
                safe["latency_ms"] = latency if type(latency) in (int, float) and 0 <= latency <= 3_600_000 else 0
                if job["run_mode"] in {"website_audit", "website_repair"}:
                    revision = entry.get("revision")
                    if (not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}", revision)
                            or kind != "deterministic_only" or safe["tokens_in"] or safe["tokens_out"]
                            or entry.get("model") != "none" or entry.get("provider") != "none"
                            or (job.get("revision") and job["revision"] != revision)):
                        raise ExecutionDenied("Invalid deterministic audit evidence.")
                    job["revision"] = revision
                    safe["revision"] = revision
                    # Numeric evidence only; no file names, source snippets or credentials.
                    evidence = entry.get("evidence") or {}
                    metrics = {}
                    if isinstance(evidence, dict):
                        for section, fields in {"repo_map": ("files_sampled",), "tests": ("unit_test_files",),
                                                "security_scan": ("files_scanned", "findings_count")}.items():
                            values = evidence.get(section, {})
                            if isinstance(values, dict):
                                for f in fields:
                                    v = values.get(f)
                                    if type(v) is int and 0 <= v <= 10000000:
                                        metrics[f] = v
                    safe["metrics"] = metrics
                    if job["run_mode"] == "website_repair" and key == "debugging-repair" and entry["ok"]:
                        from lexagent.repair_candidate import (REPAIR_ID, SOURCE_SHA256, CANDIDATE_SHA256, PATCH_SHA256,
                                                               CASES, EXPECTED_BASELINE_FAILURES)
                        proof = evidence.get("repair") if isinstance(evidence, dict) else None
                        if (not isinstance(proof, dict) or proof.get("recipe") != REPAIR_ID
                                or proof.get("source_sha256") != SOURCE_SHA256
                                or proof.get("candidate_sha256") != CANDIDATE_SHA256
                                or proof.get("patch_sha256") != PATCH_SHA256
                                or any(type(proof.get(k)) is not int for k in ("baseline_failed", "tests_passed", "tests_failed"))
                                or proof.get("baseline_failed") != len(EXPECTED_BASELINE_FAILURES)
                                or proof.get("tests_passed") != len(CASES) or proof.get("tests_failed") != 0):
                            raise ExecutionDenied("Missing or invalid reviewed repair evidence.")
                        safe["repair"] = {k: proof[k] for k in ("recipe", "source_sha256", "candidate_sha256",
                                                        "patch_sha256", "baseline_failed", "tests_passed", "tests_failed")}
                job["agent_outputs"].append(safe)
            job["completed_keys"].append(key)
            job["inflight"] = None
        if status in TERMINAL:
            if job["inflight"] is not None:
                raise ExecutionDenied("Cannot finish uncertain in-flight work.")
            required = {"metadata-discovery"} if job["run_mode"] == "discover_models" else set(job["selected_agents"])
            if status == "completed" and any(not o["ok"] for o in job["agent_outputs"]):
                raise ExecutionDenied("Failed steps cannot be marked completed.")
            if status.startswith("completed") and set(job["completed_keys"]) != required:
                raise ExecutionDenied("Incomplete run.")
            job["completed_at"] = self.clock().isoformat()
        job.update(status=status, updated_at=self.clock().isoformat(), expires=(self.clock()+LEASE).isoformat())
        self._commit([guard, self._write("execution_jobs", run_id, job, stamp)])
        return {"ok": True, "control_mode": "running", "cancel_requested": False}

    def cancel(self, run_id):
        job, stamp = self._read("execution_jobs", run_id)
        if job["status"] in TERMINAL:
            raise ExecutionDenied("Terminal run cannot be changed.")
        # In-flight effects may have occurred; do not silently permit a retry.
        job.update(status="needs_review" if job["inflight"] else "cancelled",
                   fence=job["fence"] + 1, updated_at=self.clock().isoformat(),
                   completed_at=self.clock().isoformat())
        self._commit([self._write("execution_jobs", run_id, job, stamp)])
        return job

    def resume(self, run_id):
        control, guard = self._running()
        job, stamp = self._read("execution_jobs", run_id)
        if job["status"] != "running_cloud" or job["inflight"] is not None or (
                job["epoch"] == control["epoch"] and not self._expired(job)):
            raise ExecutionDenied("Only safely interrupted work can resume.")
        job.update(status="queued_cloud", fence=job["fence"] + 1, updated_at=self.clock().isoformat())
        self._commit([guard, self._write("execution_jobs", run_id, job, stamp)])
        return job

    @staticmethod
    def view(job):
        report = {k: job[k] for k in ("run_mode", "completed_keys", "agent_outputs")}
        report.update(cancel_requested=job["status"] in {"cancelled", "needs_review"},
                      lease_expires_at=job["expires"], billed_minutes_estimate=ATTEMPT_MINUTES,
                      tokens_in=sum(o["tokens_in"] for o in job["agent_outputs"]),
                      tokens_out=sum(o["tokens_out"] for o in job["agent_outputs"]),
                      models_used=sorted({o["model"] for o in job["agent_outputs"] if o["model"] != "none"}))
        return {**{k: job[k] for k in ("id", "goal", "selected_agents", "status", "created_at",
                                      "updated_at", "completed_at")},
                "source": "github_actions_cloud", "initiated_by": "owner",
                "summary": f"{len(job['completed_keys'])} steps recorded; {job['status']}", "report": report}
