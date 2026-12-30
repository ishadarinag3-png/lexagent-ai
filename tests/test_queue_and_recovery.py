from __future__ import annotations

from datetime import datetime, timedelta, timezone
import pytest

from lexagent.chief import ChiefSupervisor
from lexagent.db import Database
from lexagent.dev_tools import DevWorkspace
from lexagent.integrations import IntegrationManager
from lexagent.legal_research import LegalResearchEngine
from lexagent.memory import MemoryStore
from lexagent.model_router import ModelRouter
from lexagent.queue import TaskQueue


@pytest.mark.asyncio
async def test_dag_parallel_idempotency_and_pause_resume(tmp_settings, tmp_db: Database):
    q = TaskQueue(tmp_db)
    t1 = q.enqueue(goal="g", title="Root A", assigned_agent="cybersecurity", idempotency_key="k-a")
    t1_dup = q.enqueue(goal="g", title="Root A dup", assigned_agent="cybersecurity", idempotency_key="k-a")
    assert t1["id"] == t1_dup["id"]
    t2 = q.enqueue(goal="g", title="Dependent B", assigned_agent="independent-auditor", depends_on=[t1["id"]])
    assert t2["status"] == "pending"

    # Ready returns only t1 initially.
    assert [r["id"] for r in q.ready_tasks()] == [t1["id"]]

    # Pause halts ready dispatch.
    tmp_db.set_control_mode("paused", "owner", "maintenance")
    assert q.ready_tasks() == []

    # Resume restores ready dispatch.
    tmp_db.set_control_mode("running", "owner", "resumed")
    assert [r["id"] for r in q.ready_tasks()] == [t1["id"]]

    assert q.claim_lease(t1["id"], "cybersecurity", lease_seconds=60)
    assert q.heartbeat(t1["id"], "cybersecurity", lease_seconds=60)
    q.complete(t1["id"], "cybersecurity", {"ok": True})

    # Now t2 is automatically promoted to queued.
    ready2 = q.ready_tasks()
    assert [r["id"] for r in ready2] == [t2["id"]]


@pytest.mark.asyncio
async def test_error_recovery_checkpoint_retry_and_reassignment(tmp_settings, tmp_db: Database):
    """Test D: controlled failure → checkpoint saved → bounded retry → recovery to completion."""
    q = TaskQueue(tmp_db)
    t = q.enqueue(goal="recovery test", title="Flaky step", assigned_agent="sci-research", input_data={"kind": "flaky"}, max_retries=2)

    # Simulate worker dying with expired lease.
    assert q.claim_lease(t["id"], "sci-research", lease_seconds=60)
    q.save_checkpoint(t["id"], {"page": 2, "cursor": "abc"})
    expired_at = (datetime.now(timezone.utc) - timedelta(seconds=10)).isoformat()
    tmp_db.execute("UPDATE tasks SET lease_expires_at = ? WHERE id = ?", (expired_at, t["id"]))
    recovered = q.recover_expired_leases()
    assert recovered == 1
    after_rec = q.get(t["id"])
    assert after_rec["status"] == "queued"
    assert after_rec["checkpoint"]["cursor"] == "abc"

    # Now simulate Chief executing the flaky task: fails once, retries from checkpoint, succeeds!
    calls = {"n": 0}
    mem = MemoryStore(tmp_db)
    router = ModelRouter(tmp_settings, tmp_db)
    dev = DevWorkspace(tmp_settings)
    legal = LegalResearchEngine(tmp_settings, tmp_db)
    integ = IntegrationManager(tmp_settings, tmp_db, dev)
    chief = ChiefSupervisor(tmp_settings, tmp_db, mem, q, router, dev, legal, integ)

    async def flaky_handler(task):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("Simulated upstream 503 failure")
        return {"ok": True, "resumed_from": task["checkpoint"].get("cursor", "")}

    chief.register_custom_handler("flaky", flaky_handler)
    # Re-create with fresh parent run id for drain_parent
    t2 = q.enqueue(goal="recovery", title="Flaky 2", assigned_agent="sci-research", parent_id="run_test_d", input_data={"kind": "flaky"}, max_retries=2)
    q.save_checkpoint(t2["id"], {"cursor": "cp-42"})
    calls["n"] = 0
    summary = await chief.drain_parent("run_test_d")
    assert summary["completed"] == 1
    assert summary["failed"] == 0
    assert calls["n"] == 2
    final = q.get(t2["id"])
    assert final["status"] == "completed"
    assert final["result"]["ok"] is True

    # Reassignment test
    t3 = q.enqueue(goal="handoff", title="Blocked step", assigned_agent="sci-research")
    q.reassign(t3["id"], "phhc-research", "SCI overloaded")
    assert q.get(t3["id"])["assigned_agent"] == "phhc-research"
    msgs = q.list_messages(task_id=t3["id"])
    assert any(m["msg_type"] == "handoff" and m["to_agent"] == "phhc-research" for m in msgs)
