"""Owner-approved offline engineering reviews, separate from the ordinary agent queue."""

import json
import os
from decimal import Decimal
from hashlib import sha256
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from lexagent.db import Database, new_id, utc_now_iso
from lexagent.openhands_adapter import BRANCH, PROMPT, V5

ACTION = "openhands.offline.inspect_manifest"
SIMULATED_LIMIT = Decimal("0.25")
ACTIVE = (
    "awaiting_approval",
    "submitting",
    "starting",
    "running",
    "verifying",
    "pausing",
)


def enabled():
    return os.getenv("LEXAGENT_OPENHANDS_MODE") == "offline"


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    repository: Literal[V5]
    revision: str = Field(pattern=r"^[a-f0-9]{40}$")

    def binding(self):
        # Approval listings can be visible in preview; keep private revision details local.
        scope = [self.repository, BRANCH, self.revision, PROMPT, str(SIMULATED_LIMIT)]
        return json.dumps({"scope": sha256(json.dumps(scope).encode()).hexdigest()})


def initialize(db: Database):
    db.execute("""CREATE TABLE IF NOT EXISTS openhands_jobs (
        id TEXT PRIMARY KEY, repository TEXT NOT NULL, revision TEXT UNIQUE NOT NULL,
        state TEXT NOT NULL, start_id TEXT, conversation_id TEXT, sandbox_id TEXT,
        intent TEXT, reason TEXT, simulated_cost_usd TEXT, result TEXT,
        version INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL)""")


def propose(db: Database, proposal: Proposal):
    if not enabled():
        raise PermissionError("Offline integration disabled")
    initialize(db)
    now = utc_now_iso()
    # Insert atomically; the generic task runner must never execute this approval.
    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT id FROM openhands_jobs WHERE revision=?", (proposal.revision,)
        ).fetchone()
        if existing:
            return existing["id"]
        aid = new_id("apr")
        conn.execute(
            """INSERT INTO approvals
            (id,action_type,title,rationale,payload_json,requested_by,status,created_at)
            VALUES (?,?,?,?,?,'chief-supervisor','pending',?)""",
            (
                aid,
                ACTION,
                "Offline only: inspect V5 test script",
                "No live spending or writes. Review scope in the owner delegation record.",
                proposal.binding(),
                now,
            ),
        )
        conn.execute(
            """INSERT INTO openhands_jobs(id,repository,revision,state,updated_at)
                     VALUES (?,?,?,'awaiting_approval',?)""",
            (aid, proposal.repository, proposal.revision, now),
        )
    db.append_event(
        "chief-supervisor",
        "approval_requested",
        "Offline engineering review",
        {"approval_id": aid},
    )
    return aid


def record(db, aid):
    row = db.query_one("SELECT * FROM openhands_jobs WHERE id=?", (aid,))
    if not row:
        raise KeyError(aid)
    return row


def control(db, aid, intent):
    if intent not in ("pause", "cancel"):
        raise ValueError("Invalid control")
    with db.transaction() as conn:
        row = conn.execute(
            "SELECT state,intent FROM openhands_jobs WHERE id=?", (aid,)
        ).fetchone()
        if not row:
            raise KeyError(aid)
        if row["intent"] == "cancel" or row["state"] not in ACTIVE:
            return
        state = row["state"]
        if state == "awaiting_approval":
            state = "cancelled" if intent == "cancel" else "paused"
        # Preserve an in-flight POST's receipt; no worker update may clear intent.
        conn.execute(
            "UPDATE openhands_jobs SET intent=?, state=?, updated_at=? WHERE id=?",
            (intent, state, utc_now_iso(), aid),
        )
    db.append_event(
        "chief-supervisor", "openhands_control", intent, {"approval_id": aid}
    )


def authorized(conn, job, settings):
    approval = conn.execute(
        "SELECT * FROM approvals WHERE id=?", (job["id"],)
    ).fetchone()
    scope = Proposal(repository=job["repository"], revision=job["revision"])
    mode = conn.execute("SELECT mode FROM system_control WHERE id=1").fetchone()
    return (
        enabled()
        and settings.free_tier_only
        and mode
        and mode["mode"] == "running"
        and settings.owner_email
        and approval
        and approval["status"] == "approved"
        and approval["decided_by"] == settings.owner_email
        and approval["requested_by"] == "chief-supervisor"
        and approval["action_type"] == ACTION
        and approval["task_id"] is None
        and approval["payload_json"] == scope.binding()
    )


def install_routes(app, chief, require_owner):
    if not enabled():
        return
    initialize(chief.db)
    prefix = "/api/chief/openhands"

    @app.post(prefix, dependencies=[Depends(require_owner)])
    def request_review(body: Proposal):
        return {"approval_id": chief.propose_openhands(body), "mode": "offline"}

    @app.get(prefix + "/{aid}", dependencies=[Depends(require_owner)])
    def status(aid: str):
        try:
            return {
                "mode": "offline",
                "live_budget_usd": 0,
                "branch": BRANCH,
                "prompt": PROMPT,
                "job": record(chief.db, aid),
            }
        except KeyError:
            raise HTTPException(404, "Delegation not found") from None

    @app.post(prefix + "/{aid}/{intent}", dependencies=[Depends(require_owner)])
    def stop(aid: str, intent: Literal["pause", "cancel"]):
        try:
            control(chief.db, aid, intent)
            return status(aid)
        except KeyError:
            raise HTTPException(404, "Delegation not found") from None
