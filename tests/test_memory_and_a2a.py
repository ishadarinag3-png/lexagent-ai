from __future__ import annotations

from lexagent.db import Database
from lexagent.memory import MemoryStore
from lexagent.queue import TaskQueue


def test_memory_versioning_provenance_and_staleness(tmp_db: Database):
    mem = MemoryStore(tmp_db)
    v1 = mem.write("shared/architecture", "db_engine", "SQLite v1 draft", provenance="software-architect", source_ref="init")
    assert v1["version"] == 1
    assert v1["stale"] == 0

    v2 = mem.write("shared/architecture", "db_engine", "SQLite WAL + FTS5 verified", provenance="database-engineer", source_ref="phase3", verified_by="independent-auditor")
    assert v2["version"] == 2
    assert v2["supersedes_id"] == v1["id"]

    # Default search excludes stale v1!
    hits = mem.search("SQLite", namespace_prefix="shared/")
    assert len(hits) == 1
    assert hits[0]["id"] == v2["id"]

    # History preserves provenance chain.
    hist = mem.history("shared/architecture", "db_engine")
    assert [h["version"] for h in hist] == [2, 1]
    assert hist[1]["stale"] == 1


def test_audit_hash_chain_detects_tampering(tmp_db: Database):
    tmp_db.append_event("chief-supervisor", "a", "First event")
    tmp_db.append_event("cybersecurity", "b", "Second event")
    assert tmp_db.verify_event_chain()["ok"] is True

    # Tamper with event 1 directly in SQLite.
    tmp_db.execute("UPDATE execution_events SET summary = 'TAMPERED' WHERE seq = 1")
    chk = tmp_db.verify_event_chain()
    assert chk["ok"] is False
    assert chk["reason"] == "entry_hash_mismatch"


def test_a2a_message_bus_and_approval_lifecycle(tmp_db: Database):
    q = TaskQueue(tmp_db)
    t = q.enqueue(goal="deploy", title="Deploy to prod", assigned_agent="devops-deployment", requires_approval=True)
    assert t["status"] == "awaiting_approval"
    assert q.ready_tasks() == []

    apr = q.request_approval(action_type="production_deploy", title="Approve Prod Deploy", requested_by="devops-deployment", task_id=t["id"])
    assert apr["status"] == "pending"

    decided = q.decide_approval(apr["id"], "approved", decided_by="babbushergill73@gmail.com", note="Verified")
    assert decided["status"] == "approved"
    assert q.get(t["id"])["status"] == "queued"
