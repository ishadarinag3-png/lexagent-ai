"""Regression: local handoff and lease transitions must commit with audit evidence."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import asyncio
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from lexagent.chief import ChiefSupervisor
from lexagent.config import Settings
from lexagent.db import Database
from lexagent.memory import MemoryStore
from lexagent.queue import TaskQueue


class AtomicExecutionAuditTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Database(Path(temp.name) / "fixture.sqlite")
        self.q = TaskQueue(self.db)

    def task(self, agent="software-architect", deps=(), retries=1):
        return self.q.enqueue(goal="fixture", title="fixture", assigned_agent=agent,
                              parent_id="run_fixture", depends_on=deps, max_retries=retries,
                              input_data={"kind": "fixture"})

    def fail_event(self, kind):
        self.db.execute("CREATE TRIGGER fail_event BEFORE INSERT ON execution_events "
                        f"WHEN NEW.event_type='{kind}' BEGIN SELECT RAISE(ABORT,'fixture audit failure'); END")

    def test_claim_and_handoff_rollback_when_audit_insert_fails(self):
        src = self.task()
        self.q.complete(src["id"], src["assigned_agent"], {"ok": True})
        dst = self.task("qa-testing", [src["id"]])
        self.q.ready_tasks(parent_id="run_fixture")
        self.fail_event("lease_claimed")
        with self.assertRaises(sqlite3.IntegrityError):
            self.q.claim_supervised(dst["id"], dst["assigned_agent"])
        self.assertEqual(self.q.get(dst["id"])["status"], "queued")
        self.assertEqual(self.q.get(dst["id"])["attempts"], 0)
        self.assertEqual(self.q.list_messages(dst["id"]), [])
        self.assertTrue(self.db.verify_event_chain()["ok"])

    def test_completion_and_report_roll_back_when_audit_insert_fails(self):
        src = self.task()
        fence = self.q.claim_supervised(src["id"], src["assigned_agent"])
        self.fail_event("task_completed")
        with self.assertRaises(sqlite3.IntegrityError):
            self.q.finish_supervised(src["id"], src["assigned_agent"], fence, {"ok": True})
        row = self.q.get(src["id"])
        self.assertEqual(row["status"], "running")
        self.assertEqual(row["result"], {})
        self.assertEqual(self.q.list_messages(src["id"]), [])
        self.db.execute("DROP TRIGGER fail_event")
        self.assertEqual(self.q.finish_supervised(src["id"], src["assigned_agent"], fence, {"ok": True}), "completed")
        raw = self.db.query_one("SELECT result_json FROM tasks WHERE id=?", (src["id"],))["result_json"]
        event = self.db.query_one("SELECT details_json FROM execution_events WHERE event_type='task_completed' AND task_id=?", (src["id"],))
        self.assertEqual(json.loads(event["details_json"])["result_sha256"], sha256(raw.encode()).hexdigest())
        self.assertTrue(self.db.verify_event_chain()["ok"])

    def test_retry_and_escalation_rollback_when_audit_insert_fails(self):
        t = self.task()
        fence = self.q.claim_supervised(t["id"], t["assigned_agent"])
        self.fail_event("task_retry_scheduled")
        with self.assertRaises(sqlite3.IntegrityError):
            self.q.finish_supervised(t["id"], t["assigned_agent"], fence, {"ok": False}, error="fixture")
        self.assertEqual(self.q.get(t["id"])["status"], "running")
        self.assertEqual(self.q.list_messages(t["id"]), [])

    def test_expiry_recovery_rolls_back_when_audit_insert_fails(self):
        t = self.task()
        self.q.claim_supervised(t["id"], t["assigned_agent"])
        self.db.execute("UPDATE tasks SET lease_expires_at=? WHERE id=?",
                        ((datetime.now(timezone.utc)-timedelta(seconds=2)).isoformat(), t["id"]))
        self.fail_event("task_lease_expired")
        with self.assertRaises(sqlite3.IntegrityError):
            self.q.recover_expired_leases()
        self.assertEqual(self.q.get(t["id"])["status"], "running")
        self.db.execute("DROP TRIGGER fail_event")
        self.assertEqual(self.q.recover_expired_leases(), 1)
        self.assertEqual(self.q.get(t["id"])["status"], "queued")

    def test_blocking_rolls_back_when_audit_insert_fails(self):
        t = self.task()
        self.fail_event("task_blocked")
        with self.assertRaises(sqlite3.IntegrityError):
            self.q.mark_blocked(t["id"], "fixture")
        self.assertEqual(self.q.get(t["id"])["status"], "queued")

    def test_chief_does_not_reclassify_commit_failure_as_tool_failure(self):
        t = self.task()
        chief = ChiefSupervisor(Settings(), self.db, MemoryStore(self.db), self.q,
                                None, None, None, None)
        calls = []
        async def work(task):
            calls.append(task["id"])
            return {"ok": True}
        chief.register_custom_handler("fixture", work)
        self.fail_event("task_completed")
        with self.assertRaises(sqlite3.IntegrityError):
            asyncio.run(chief._run_single_task(t))
        self.assertEqual(calls, [t["id"]])
        self.assertEqual(self.q.get(t["id"])["status"], "running")
        self.assertEqual(self.q.list_messages(t["id"]), [])
        self.assertIsNone(self.db.query_one("SELECT * FROM execution_events WHERE event_type='task_retry_scheduled'"))


if __name__ == "__main__":
    unittest.main()
