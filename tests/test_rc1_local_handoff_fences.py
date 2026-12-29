"""SQLite Chief result fencing and report atomicity; no network."""
from datetime import datetime, timedelta, timezone
import json
import sqlite3

import pytest
from lexagent.queue import TaskQueue


def task(queue, who="software-architect"):
    return queue.enqueue(goal="fixture", title="source", assigned_agent=who,
                         parent_id="run-fence", max_retries=2)


def claim(queue, t):
    return queue.claim_supervised(t["id"], t["assigned_agent"])


def expire(db, t):
    db.execute("UPDATE tasks SET lease_expires_at=? WHERE id=?",
               ((datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat(), t["id"]))


def test_old_same_agent_cannot_report_after_reclaim(tmp_db):
    q = TaskQueue(tmp_db); t = task(q)
    old = claim(q, t)
    assert q.prepare_supervised(t["id"], t["assigned_agent"], old)
    expire(tmp_db, t)
    assert q.recover_expired_leases() == 1
    fresh = claim(q, t)
    assert fresh["attempt"] > old["attempt"]
    assert not q.prepare_supervised(t["id"], t["assigned_agent"], old)
    assert q.finish_supervised(t["id"], t["assigned_agent"], old, {"ok": True}) is None
    assert q.finish_supervised(t["id"], t["assigned_agent"], old, {"ok": False}, error="stale") is None
    assert q.list_messages(t["id"]) == []
    assert q.finish_supervised(t["id"], t["assigned_agent"], fresh, {"ok": True, "private": "DO NOT FORWARD"}) == "completed"
    assert "DO NOT FORWARD" not in json.dumps(q.list_messages(t["id"]))
    assert len(q.list_messages(t["id"])) == 1


def test_stop_resume_fences_current_attempt(tmp_db):
    q = TaskQueue(tmp_db); t = task(q); fence = claim(q, t)
    tmp_db.set_control_mode("emergency_stop", "owner")
    tmp_db.set_control_mode("running", "owner")
    assert not q.prepare_supervised(t["id"], t["assigned_agent"], fence)
    assert q.finish_supervised(t["id"], t["assigned_agent"], fence, {"ok": True}) is None
    assert q.list_messages(t["id"]) == []


def test_expired_claim_cannot_finish_even_without_reclaim(tmp_db):
    q = TaskQueue(tmp_db); t = task(q); fence = claim(q, t)
    expire(tmp_db, t)
    assert q.finish_supervised(t["id"], t["assigned_agent"], fence, {"ok": True}) is None
    assert q.get(t["id"])["status"] == "running"
    assert not q.list_messages(t["id"])


def test_atomic_report_failure_rolls_back_outcome(tmp_db):
    q = TaskQueue(tmp_db); t = task(q); fence = claim(q, t)
    tmp_db.execute("CREATE TRIGGER fixture_fail_report BEFORE INSERT ON agent_messages BEGIN SELECT RAISE(ABORT, 'fixture failure'); END")
    with pytest.raises(sqlite3.IntegrityError):
        q.finish_supervised(t["id"], t["assigned_agent"], fence, {"ok": True})
    assert q.get(t["id"])["status"] == "running"
    assert q.list_messages(t["id"]) == []


def test_owner_disable_denies_prior_claim(tmp_db):
    q = TaskQueue(tmp_db); t = task(q); fence = claim(q, t)
    tmp_db.execute("INSERT INTO agent_state(agent_id,enabled) VALUES (?,0) ON CONFLICT(agent_id) DO UPDATE SET enabled=0", (t["assigned_agent"],))
    assert q.finish_supervised(t["id"], t["assigned_agent"], fence, {"ok": True}) is None
    assert q.list_messages(t["id"]) == []
