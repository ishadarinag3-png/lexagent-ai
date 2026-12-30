"""Explicitly driven offline state machine; no scheduled dispatch or automatic retries."""

import json
from dataclasses import dataclass

from lexagent.db import utc_now_iso
from lexagent.openhands import (
    ACTIVE,
    SIMULATED_LIMIT,
    authorized,
    enabled,
    initialize,
    record,
)
from lexagent.openhands_adapter import (
    BRANCH,
    COMMAND,
    V5,
    CloudError,
    OfflineCloud,
    amount,
    identifier,
)


@dataclass(frozen=True)
class IndependentTests:
    """Trusted runner evidence, never parsed from agent output or HTTP input."""

    repository: str
    revision: str
    command: str
    exit_code: int
    passed: int
    failed: int

    def verified(self, revision):
        return (
            self.repository == V5
            and self.revision == revision
            and self.command == COMMAND
            and self.exit_code == 0
            and self.passed > 0
            and self.failed == 0
        )


class OfflineWorker:
    def __init__(self, chief, cloud: OfflineCloud):
        if type(cloud) is not OfflineCloud or not enabled():
            raise PermissionError("Mocked offline execution only")
        self.db, self.settings, self.cloud = chief.db, chief.settings, cloud
        initialize(self.db)

    def recover(self):
        """Cold start only: stop old workers before recovering their pending receipts."""
        self.db.execute(
            "UPDATE openhands_jobs SET state='uncertain',version=version+1,updated_at=? WHERE state='submitting'",
            (utc_now_iso(),),
        )
        return [
            r["id"]
            for r in self.db.query_all("SELECT id,state FROM openhands_jobs")
            if r["state"] in ACTIVE
        ]

    def _save(self, job, state, **fields):
        changes = {"state": state, "updated_at": utc_now_iso(), **fields}
        with self.db.transaction() as conn:
            current = conn.execute(
                "SELECT * FROM openhands_jobs WHERE id=?", (job["id"],)
            ).fetchone()
            if current["version"] != job["version"] or current["state"] != job["state"]:
                return False
            if state in ("submitting", "awaiting_review") and (
                current["intent"]
                or not authorized(conn, current, self.settings)
                or current["revision"] != job["revision"]
            ):
                return False
            names = ",".join(f"{name}=?" for name in changes)
            conn.execute(
                f"UPDATE openhands_jobs SET {names},version=version+1 WHERE id=?",
                (*changes.values(), job["id"]),
            )
        self.db.append_event(
            "chief-supervisor", "openhands_offline", state, {"approval_id": job["id"]}
        )
        return True

    async def step(self, aid: str, tests: IndependentTests | None = None):
        job = record(self.db, aid)
        if not enabled() or job["state"] not in ACTIVE or job["state"] == "submitting":
            return job
        try:
            with self.db.transaction() as conn:
                allowed = authorized(conn, job, self.settings)
                decision = conn.execute(
                    "SELECT status FROM approvals WHERE id=?", (aid,)
                ).fetchone()
            if job["state"] == "awaiting_approval":
                if not decision or decision["status"] == "rejected":
                    self._save(job, "rejected")
                elif allowed:
                    await self._start(job)
            elif job["state"] == "starting":
                await self._startup(job)
            else:
                await self._monitor(job, allowed, tests)
        except (
            CloudError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            IndexError,
        ) as exc:
            reason = str(exc) if isinstance(exc, CloudError) else "invalid_response"
            if job["state"] == "submitting" and reason not in (
                "auth_denied",
                "insufficient_credits",
            ):
                state = "uncertain"
            elif job["start_id"]:
                state = "needs_attention"
            else:
                state = "blocked"
            self._save(job, state, reason=reason)
        return record(self.db, aid)

    async def _start(self, job):
        if await self.cloud.credits() < SIMULATED_LIMIT:
            raise CloudError("insufficient_credits")
        # Commit before POST. Only one contender can advance this version.
        if not self._save(job, "submitting"):
            return
        job.update(state="submitting", version=job["version"] + 1)
        receipt = await self.cloud.submit(job["repository"], job["revision"])
        self._save(job, "starting", start_id=receipt)

    async def _startup(self, job):
        task = await self.cloud.status(job["start_id"], startup=True)
        if task["status"] == "ERROR":
            self._save(job, "failed", reason="startup_error")
        elif task["status"] == "READY":
            self._save(
                job,
                "running",
                conversation_id=identifier(task["app_conversation_id"]),
                sandbox_id=identifier(task["sandbox_id"]),
            )

    async def _monitor(self, job, allowed, tests):
        cid = job["conversation_id"]
        info = await self.cloud.status(cid)
        if (
            info["selected_repository"] != V5
            or info["selected_branch"] != BRANCH
            or info["sandbox_id"] != job["sandbox_id"]
            or info["public"] is not False
        ):
            raise CloudError("scope_mismatch")
        sandbox, status = info["sandbox_status"], info.get("execution_status")
        fields = {}
        try:
            cost = amount(info["metrics"]["accumulated_cost"])
            if cost < amount(job["simulated_cost_usd"] or 0):
                raise CloudError("cost_regression")
            fields["simulated_cost_usd"] = str(cost)
            over = cost >= SIMULATED_LIMIT
        except (KeyError, TypeError, CloudError):
            over = True
        if sandbox in ("MISSING", "ERROR") or status in ("stuck", "error", "deleting"):
            self._save(job, "failed", reason="execution_failed", **fields)
        elif sandbox == "PAUSED":
            self._save(job, "paused", **fields)
        elif job["state"] == "pausing":
            return
        elif job["intent"] or not allowed or over:
            reason = job["intent"] or (
                "financial_stop" if over else "authorization_stop"
            )
            if self._save(job, "pausing", reason=reason, **fields):
                job.update(state="pausing", version=job["version"] + 1)
                await self.cloud.pause(job["sandbox_id"])
        elif sandbox == "RUNNING" and status == "finished":
            result = await self.cloud.inspect(cid, job["revision"])
            if not result["clean"]:
                state = "failed"
            elif tests is None:
                state = "verifying"
            else:
                result["independent_tests_passed"] = tests.verified(job["revision"])
                state = (
                    "awaiting_review"
                    if result["independent_tests_passed"]
                    else "failed"
                )
            self._save(job, state, result=json.dumps(result), **fields)
        elif status in ("waiting_for_confirmation", "paused"):
            self._save(job, "needs_attention", **fields)
        else:
            self._save(job, "running", **fields)
