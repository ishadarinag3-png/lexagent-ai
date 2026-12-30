"""Canonical cloud job state, independent of the asynchronous SQLite mirror.

Firestore REST conditional commits atomically compare every document involved.
A failed/ambiguous commit is never treated as authorization or retried blindly.
Interrupted in-flight work is quarantined, not automatically replayed.
"""
import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from uuid import uuid4

import httpx

from lexagent.agents import AGENT_BY_ID
from lexagent.agent_handoffs import receipts_for, project_handoff_output
from lexagent.model_router import VERIFIED_FREE_GEMINI_MODELS
from lexagent.security import detect_confidential_data, redact_secrets

LEASE = timedelta(minutes=3)
# Chief workflow has timeout-minutes: 12. Charge a full attempt, never refund.
ATTEMPT_MINUTES = 12
TERMINAL = {"completed", "completed_with_issues", "failed", "cancelled",
            "blocked_pii", "blocked_quota", "blocked_budget_unverified", "needs_review"}
MODES = {"running", "paused", "emergency_stop"}
AUDIT_TABLE = "execution_audit"


def require_durable_production():
    """Production (or explicit opt-in) must never silently use SQLite state."""
    return (os.getenv("LEXAGENT_ENVIRONMENT", "").strip().lower() in {"prod", "production"}
            or os.getenv("LEXAGENT_REQUIRE_DURABLE", "").strip().lower() in {"1", "true", "yes", "on"})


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


def _failed_tools(entry):
    """Names only, so the owner can see what failed without storing tool output."""
    calls = entry.get("tool_calls")
    return [{"tool": c["tool"], "ok": False} for c in (calls if isinstance(calls, list) else [])
            if isinstance(c, dict) and c.get("ok") is False
            and isinstance(c.get("tool"), str) and re.fullmatch(r"[A-Za-z0-9_-]{1,60}", c["tool"])][:5]


class DurableExecution:
    def __init__(self, sync, settings, clock=_now):
        self.fs, self.settings, self.clock = sync, settings, clock
        self._server_anchor = None  # (response Date, monotonic); updateTime is only a CAS version

    def _read(self, table, key, *, optional=False):
        _id(key)
        try:
            r = self.fs._client.get(
                f"{self.fs.base_url}/{self.fs.collection_name(table)}/{key}",
                headers=self.fs._headers())
            if r.status_code == 404 and optional:
                self._observe_response_time(r)
                return None, None
            r.raise_for_status()
            self._observe_response_time(r)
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
            self._observe_response_time(r)
        except (httpx.HTTPError, ValueError, TypeError, RuntimeError) as exc:
            raise ExecutionDenied("Shared commit denied or uncertain; do not retry blindly.") from exc

    def _observe_response_time(self, response):
        """Advance the monotonic anchor from a current HTTPS response Date.

        A document's updateTime may be arbitrarily old (including on a cold
        start), so must never be interpreted as the time of this read.
        Date has second precision; older/reordered responses cannot reset it.
        A missing/invalid Date leaves the existing anchor unchanged.
        """
        try:
            parsed = parsedate_to_datetime(response.headers.get("Date", ""))
            if parsed.tzinfo is None:
                return
            parsed = parsed.astimezone(timezone.utc)
        except (ValueError, TypeError, OverflowError):
            return
        mono = time.monotonic()
        if self._server_anchor is not None:
            anchor, previous_mono = self._server_anchor
            parsed = max(parsed, anchor + timedelta(seconds=max(0.0, mono - previous_mono)))
        self._server_anchor = (parsed, mono)

    def now(self):
        """Use a monotonic response-time anchor or the lease authority host's UTC clock.

        The fallback is the API server's clock, not an untrusted worker time.
        Firestore updateTime is used exclusively as a conditional-write version.
        """
        if self._server_anchor is not None:
            anchor, mono = self._server_anchor
            return anchor + timedelta(seconds=max(0.0, time.monotonic() - mono))
        return self.clock()

    def _audit(self, event, entity, actor="", **meta):
        """Append-only audit write: create-only precondition, never updated/deleted."""
        safe = {k: v for k, v in meta.items() if isinstance(v, (str, int, float, bool)) or v is None}
        state = {"event": event, "entity": str(entity)[:160], "actor": str(actor)[:120],
                 "at": self.now().isoformat(), "meta": safe}
        state["hash"] = hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()
        return self._write(AUDIT_TABLE, uuid4().hex, state, None)

    def audit_events(self, entity=None):
        rows = [json.loads(r["state"]) for r in self.fs.list_rows(AUDIT_TABLE)]
        rows = [r for r in rows if entity is None or r.get("entity") == entity]
        return sorted(rows, key=lambda r: r["at"])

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
        self._commit([self._write("execution_control", "global", state, stamp),
                      self._audit("control_" + mode, "global", epoch=state["epoch"])])
        return state

    def _running(self):
        control, stamp = self.control()
        if control["mode"] != "running" or self.settings.free_tier_only is not True:
            raise ExecutionDenied("Shared execution stopped or free-tier disabled.")
        return control, self._write("execution_control", "global", control, stamp)

    def _monthly(self):
        month = self.now().strftime("%Y-%m")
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
        actual = month.get("actual_minutes", 0)
        return {"month_utc": month["month"], "estimated_billed_minutes": month["reserved_minutes"],
                "actual_minutes": actual, "reserved_vs_actual_variance": month["reserved_minutes"] - actual,
                "safe_monthly_minute_cap": month["cap"],
                "github_free_private_minutes": 2000,
                "minutes_remaining_before_stop": month["cap"] - month["reserved_minutes"],
                "allowed_to_dispatch": active or month["reserved_minutes"] + ATTEMPT_MINUTES <= month["cap"],
                "accounting": "conservative_reserved_minutes_not_provider_billing"}

    def provision_authority(self, actions_minutes_used):
        """Create missing budget documents from the owner's attestation. Never edits existing ones."""
        cap = self.settings.monthly_actions_minute_cap
        if (self.settings.free_tier_only is not True
                or type(actions_minutes_used) is not int
                or type(cap) is not int
                or not 0 <= actions_minutes_used <= cap <= 2000):
            raise ExecutionDenied("Free-tier authority cannot be granted for these values.")
        month = self.now().strftime("%Y-%m")
        month_missing = self._read("execution_monthly", month, optional=True)[0] is None
        day = self.now().strftime("%Y-%m-%d")
        url = f"{self.fs.base_url}/{self.fs.collection_name('budget_authority')}/{day}"
        try:
            resp = self.fs._client.get(url, headers=self.fs._headers())
        except (httpx.HTTPError, RuntimeError) as exc:
            raise ExecutionDenied("Today's budget record could not be read.") from exc
        if resp.status_code not in (200, 404):
            raise ExecutionDenied("Today's budget record could not be read.")
        self._observe_response_time(resp)
        now = self.now()
        month, day = now.strftime("%Y-%m"), now.strftime("%Y-%m-%d")
        created = []
        writes = []
        if month_missing:
            state = {"month": month, "enabled": True, "free_tier_verified": True, "cap": cap,
                     "reserved_minutes": actions_minutes_used, "actual_minutes": actions_minutes_used}
            writes.append(self._write("execution_monthly", month, state, None))
            writes.append(self._audit("owner_attested_month", month, minutes_used=actions_minutes_used))
            created.append("month")
        if resp.status_code == 404:
            text = lambda value: {"stringValue": value}
            number = lambda value: {"integerValue": str(value)}
            fields = {"date": text(day), "enabled": {"booleanValue": True},
                      "free_tier_verified": {"booleanValue": True}, "verified_by": text(self.settings.owner_email),
                      "provider": text("google-gemini-free-tier"), "authority_version": number(1),
                      "verified_at": text(now.isoformat()), "calls": number(0), "tokens": number(0),
                      "request_cap": number(self.settings.daily_request_cap),
                      "token_cap": number(self.settings.daily_token_cap)}
            writes.append({"update": {"name": self.fs._doc_path("budget_authority", day), "fields": fields},
                           "currentDocument": {"exists": False}})
            writes.append(self._audit("owner_attested_day", day))
            created.append("day")
        if writes:
            self._commit(writes)
        return {"created": created, "month": month, "day": day}

    def reserve_dispatch(self, run_id):
        """Charge an outbound workflow launch before sending it, once per queue fence.

        Claim accounting remains separate: a launch can consume Actions minutes even
        if a different worker claims the job, or if GitHub accepts a request whose
        response is lost. No refund or automatic retry is safe in those cases.
        """
        control, guard = self._running()
        job, stamp = self._read("execution_jobs", run_id)
        if job["status"] != "queued_cloud" or job.get("dispatch_fence") == job["fence"]:
            raise ExecutionDenied("Job is not eligible for another dispatch.")
        monthly, month_stamp = self._monthly()
        # Leave capacity for a separately charged worker attempt.
        if monthly["reserved_minutes"] + 2 * ATTEMPT_MINUTES > monthly["cap"]:
            raise ExecutionDenied("Insufficient verified Actions capacity for dispatch and claim.")
        monthly["reserved_minutes"] += ATTEMPT_MINUTES
        job["dispatch_fence"] = job["fence"]
        receipt = {"run_id": run_id, "fence": job["fence"], "month": monthly["month"],
                   "minutes": ATTEMPT_MINUTES, "reserved_minutes": ATTEMPT_MINUTES,
                   "actual_minutes": None, "status": "dispatch_reserved"}
        self._commit([guard, self._write("execution_jobs", run_id, job, stamp),
                      self._write("execution_monthly", monthly["month"], monthly, month_stamp),
                      self._write("execution_attempts", uuid4().hex, receipt, None),
                      self._audit("dispatch_reserved", run_id, epoch=control["epoch"],
                                  fence=job["fence"], reserved_minutes=ATTEMPT_MINUTES)])
        return True

    def create(self, run_id, goal, agents, mode, assigned_worker=""):
        _, guard = self._running()
        if not self.budget()["allowed_to_dispatch"]:
            raise ExecutionDenied("Monthly cap exhausted.")
        if (not isinstance(goal, str) or len(goal) > 2000 or detect_confidential_data(goal)["blocked"]
                or not agents or len(agents) != len(set(agents))
                or any(a not in AGENT_BY_ID for a in agents)
                or mode not in {"queued", "test_all_21", "discover_models"}):
            raise ExecutionDenied("Invalid or confidential work.")
        if assigned_worker:
            _id(assigned_worker)
        def matches_request(existing):
            return (existing is not None and existing.get("goal") == redact_secrets(goal)
                    and existing.get("selected_agents") == agents and existing.get("run_mode") == mode
                    and existing.get("assigned_worker", "") == assigned_worker)

        existing = self.get(run_id)
        if existing is not None:
            if matches_request(existing):
                return {**existing, "created": False}
            raise ExecutionDenied("Idempotency payload conflict.")
        now = self.now().isoformat()
        job = {"id": _id(run_id), "goal": redact_secrets(goal), "selected_agents": agents,
               "assigned_worker": assigned_worker,
               "run_mode": mode, "status": "queued_cloud", "fence": 0, "epoch": 0,
               "worker_id": "", "expires": "", "inflight": None, "completed_keys": [],
               "agent_outputs": [], "created_at": now, "updated_at": now, "completed_at": None}
        try:
            self._commit([guard, self._write("execution_jobs", run_id, job, None),
                          self._audit("job_created", run_id, assigned_worker=assigned_worker)])
        except ExecutionDenied:
            existing = self.get(run_id)  # ambiguous commit: reconcile, never duplicate
            if matches_request(existing):
                return {**existing, "created": False}
            raise
        return {**job, "created": True}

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
            return datetime.fromisoformat(job["expires"]) <= self.now()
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
        if job.get("assigned_worker") and job["assigned_worker"] != worker:
            raise ExecutionDenied("Worker credential is not bound to this job.")
        if job["status"] == "running_cloud":
            if job["epoch"] == control["epoch"] and not self._expired(job):
                raise ExecutionDenied("Active lease.")
            if job["inflight"] is not None:
                job.update(status="needs_review", fence=job["fence"] + 1,
                           updated_at=self.now().isoformat())
                self._commit([guard, self._write("execution_jobs", run_id, job, stamp),
                              self._audit("job_quarantined_interrupted", run_id, worker, fence=job["fence"])])
                raise ExecutionDenied("Interrupted work requires owner reconciliation.")
        elif job["status"] != "queued_cloud":
            raise ExecutionDenied("Run is not claimable.")
        monthly, month_stamp = self._monthly()
        if monthly["reserved_minutes"] + ATTEMPT_MINUTES > monthly["cap"]:
            raise ExecutionDenied("Monthly cap exhausted.")
        monthly["reserved_minutes"] += ATTEMPT_MINUTES
        job.update(status="running_cloud", worker_id=worker, fence=job["fence"] + 1,
                   epoch=control["epoch"], expires=(self.now()+LEASE).isoformat(),
                   reserved_month=monthly["month"], claimed_at=self.now().isoformat(),
                   updated_at=self.now().isoformat())
        receipt = {"run_id": run_id, "fence": job["fence"], "month": monthly["month"],
                   "minutes": ATTEMPT_MINUTES, "reserved_minutes": ATTEMPT_MINUTES,
                   "actual_minutes": None, "status": "reserved", "worker_id": worker}
        self._commit([guard, self._write("execution_jobs", run_id, job, stamp),
                      self._write("execution_monthly", monthly["month"], monthly, month_stamp),
                      self._write("execution_attempts", uuid4().hex, receipt, None),
                      self._audit("job_claimed", run_id, worker, fence=job["fence"],
                                  reserved_minutes=ATTEMPT_MINUTES)])
        return {**job, "ok": True, "run_id": run_id, "control_mode": "running"}

    def _leased(self, run_id, worker, fence):
        control, guard = self._running()
        job, stamp = self._read("execution_jobs", run_id)
        self._validate_repository_job_mode(job)
        if (type(fence) is not int or job["fence"] != fence or job["worker_id"] != worker
                or job["status"] != "running_cloud" or job["epoch"] != control["epoch"]
                or self._expired(job) or job.get("reserved_month") != self.now().strftime("%Y-%m")):
            raise ExecutionDenied("Stale or invalid lease.")
        return job, stamp, control, guard

    def begin_step(self, run_id, worker, fence, agent):
        job, stamp, _, guard = self._leased(run_id, worker, fence)
        allowed = ["metadata-discovery"] if job["run_mode"] == "discover_models" else job["selected_agents"]
        if agent not in allowed or job["inflight"] is not None or agent in job["completed_keys"]:
            raise ExecutionDenied("Step is not authorized or already started.")
        # For supervised cloud runs, only the next server-selected agent may begin.
        # Fixed deterministic audit/repair protocols retain their existing authorization.
        if job["run_mode"] in {"queued", "test_all_21"}:
            completed = job["completed_keys"]
            if completed != allowed[:len(completed)] or agent != allowed[len(completed)]:
                raise ExecutionDenied("Step is out of authorized order.")
        try:
            if job["id"] != run_id:
                raise ValueError("Run mismatch.")
            receipts = [] if agent == "metadata-discovery" else receipts_for(job, agent)
            handoffs = job.setdefault("agent_handoffs", {})
            if not isinstance(handoffs, dict) or agent in handoffs:
                raise ValueError("Duplicate handoff destination.")
            handoffs[agent] = receipts
        except (ValueError, TypeError, KeyError, IndexError) as exc:
            raise ExecutionDenied("Canonical handoff evidence unavailable.") from exc
        job.update(inflight=agent, expires=(self.now()+LEASE).isoformat(),
                   updated_at=self.now().isoformat())
        self._commit([guard, self._write("execution_jobs", run_id, job, stamp),
                      self._audit("step_begun", run_id, worker, fence=fence, agent=agent,
                                  handoff_count=len(receipts))])
        return {"ok": True, "handoffs": receipts}

    def heartbeat(self, run_id, worker, fence):
        job, stamp, _, guard = self._leased(run_id, worker, fence)
        job.update(expires=(self.now()+LEASE).isoformat(), updated_at=self.now().isoformat())
        self._commit([guard, self._write("execution_jobs", run_id, job, stamp),
                      self._audit("lease_heartbeat", run_id, worker, fence=fence)])
        return {"ok": True, "lease_expires_at": job["expires"], "fence": fence}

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
                # Canonical projection also used by the worker to check complete
                # receipt delivery. No raw prompts, output, evidence or logs stored.
                try:
                    safe = {**project_handoff_output(key, entry), "response": "", "error": "",
                            "tool_calls": _failed_tools(entry), "model": "none", "provider": "none"}
                except (TypeError, ValueError, KeyError) as exc:
                    raise ExecutionDenied("Invalid step evidence.") from exc
                kind = entry.get("inference_type")
                if (entry.get("model") in VERIFIED_FREE_GEMINI_MODELS
                        and str(entry.get("provider")).startswith("gemini")):
                    safe.update(model=entry["model"], provider="gemini")
                latency = entry.get("latency_ms", 0)
                safe["latency_ms"] = latency if type(latency) in (int, float) and 0 <= latency <= 3_600_000 else 0
                evidence = entry.get("evidence") or {}
                if job["run_mode"] in {"website_audit", "website_repair"}:
                    revision = entry.get("revision")
                    if (not isinstance(revision, str) or not re.fullmatch(r"[a-f0-9]{40}", revision)
                            or kind != "deterministic_only" or safe["tokens_in"] or safe["tokens_out"]
                            or entry.get("model") != "none" or entry.get("provider") != "none"
                            or (job.get("revision") and job["revision"] != revision)):
                        raise ExecutionDenied("Invalid deterministic audit evidence.")
                    job["revision"] = revision
                    safe["revision"] = revision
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
            job["completed_at"] = self.now().isoformat()
        job.update(status=status, updated_at=self.now().isoformat(), expires=(self.now()+LEASE).isoformat())
        writes = [guard, self._write("execution_jobs", run_id, job, stamp),
                  self._audit("job_progress", run_id, worker, fence=fence, status=status,
                              completed_key=key or "")]
        if status in TERMINAL:
            # Reserved-vs-actual: reservation is never refunded against the cap;
            # actual elapsed minutes are reconciled alongside it.
            try:
                started = datetime.fromisoformat(job.get("claimed_at") or job["created_at"])
                actual = min(ATTEMPT_MINUTES, max(0, int((self.now() - started).total_seconds() // 60)))
            except (ValueError, TypeError):
                actual = ATTEMPT_MINUTES
            job["actual_minutes"] = actual
            job["reserved_minutes"] = ATTEMPT_MINUTES
            month_key = job.get("reserved_month") or self.now().strftime("%Y-%m")
            monthly, month_stamp = self._read("execution_monthly", month_key)
            monthly["actual_minutes"] = monthly.get("actual_minutes", 0) + actual
            writes[1] = self._write("execution_jobs", run_id, job, stamp)
            writes.append(self._write("execution_monthly", month_key, monthly, month_stamp))
            writes.append(self._audit("job_terminal_reconciled", run_id, worker, fence=fence,
                                      status=status, reserved_minutes=ATTEMPT_MINUTES,
                                      actual_minutes=actual))
        self._commit(writes)
        return {"ok": True, "control_mode": "running", "cancel_requested": False}

    def cancel(self, run_id):
        job, stamp = self._read("execution_jobs", run_id)
        if job["status"] in TERMINAL:
            raise ExecutionDenied("Terminal run cannot be changed.")
        # In-flight effects may have occurred; do not silently permit a retry.
        job.update(status="needs_review" if job["inflight"] else "cancelled",
                   fence=job["fence"] + 1, updated_at=self.now().isoformat(),
                   completed_at=self.now().isoformat())
        self._commit([self._write("execution_jobs", run_id, job, stamp),
                      self._audit("job_cancelled", run_id, fence=job["fence"], status=job["status"])])
        return job

    def resume(self, run_id):
        control, guard = self._running()
        job, stamp = self._read("execution_jobs", run_id)
        if job["status"] != "running_cloud" or job["inflight"] is not None or (
                job["epoch"] == control["epoch"] and not self._expired(job)):
            raise ExecutionDenied("Only safely interrupted work can resume.")
        job.update(status="queued_cloud", fence=job["fence"] + 1, updated_at=self.now().isoformat())
        self._commit([guard, self._write("execution_jobs", run_id, job, stamp),
                      self._audit("job_resumed", run_id, fence=job["fence"])])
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
