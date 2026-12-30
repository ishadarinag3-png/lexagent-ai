"""Offline Chief/queue A2A acceptance. No provider, network, remote or production writes."""
import asyncio
import json
from hashlib import sha256
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from lexagent.agents import AGENTS
from lexagent.chief import ChiefSupervisor
from lexagent.db import Database
from lexagent.queue import TaskQueue


class AgentHandoffTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Database(Path(self.tmp.name) / "fixture.sqlite")
        self.queue = TaskQueue(self.db)

    def task(self, agent, kind, parent="run_fixture", deps=()):
        return self.queue.enqueue(goal="offline fixture", title=kind,
                                  assigned_agent=agent, parent_id=parent,
                                  depends_on=deps, input_data={"kind": kind},
                                  max_retries=0)

    def finish(self, task, result=None):
        self.assertTrue(self.queue.claim_lease(task["id"], task["assigned_agent"]))
        self.queue.complete(task["id"], task["assigned_agent"], result or {"ok": True})

    def test_cross_run_dependency_never_reaches_specialist(self):
        upstream = self.task("software-architect", "source", parent="unrelated_run")
        self.finish(upstream)
        consumer = self.task("qa-testing", "consumer", deps=[upstream["id"]])
        self.assertEqual(self.queue.ready_tasks(parent_id="run_fixture"), [])
        self.assertEqual(self.queue.get(consumer["id"])["status"], "blocked")
        self.assertEqual(self.queue.list_messages(consumer["id"]), [])

    def test_claim_cannot_bypass_not_ready_or_wrong_worker(self):
        src = self.task("software-architect", "source")
        dst = self.task("qa-testing", "consumer", deps=[src["id"]])
        self.assertIsNone(self.queue.claim_lease_with_handoffs(dst["id"], "qa-testing"))
        self.finish(src)
        self.queue.ready_tasks(parent_id="run_fixture")
        self.assertIsNone(self.queue.claim_lease_with_handoffs(dst["id"], "frontend-dev"))
        self.assertEqual(self.queue.list_messages(dst["id"]), [])

    def test_emergency_stop_prevents_new_handoff(self):
        src = self.task("software-architect", "source")
        self.finish(src)
        dst = self.task("qa-testing", "consumer", deps=[src["id"]])
        self.queue.ready_tasks(parent_id="run_fixture")
        self.db.set_control_mode("emergency_stop", "owner")
        self.assertIsNone(self.queue.claim_lease_with_handoffs(dst["id"], "qa-testing"))
        self.assertEqual(self.queue.list_messages(dst["id"]), [])

    def test_retry_handoff_is_idempotent_and_metadata_only(self):
        src = self.task("software-architect", "source")
        self.finish(src, {"ok": True, "raw": "private case instruction; no forwarding"})
        dst = self.task("qa-testing", "consumer", deps=[src["id"]])
        self.queue.ready_tasks(parent_id="run_fixture")
        first = self.queue.claim_lease_with_handoffs(dst["id"], "qa-testing")
        self.assertEqual(len(first), 1)
        raw = self.db.query_one("SELECT result_json FROM tasks WHERE id=?", (src["id"],))["result_json"]
        self.assertEqual(first[0]["result_sha256"], sha256(raw.encode()).hexdigest())
        self.assertNotIn("private case instruction", json.dumps(first))
        # Simulate interrupted local worker with same SQLite volume.
        self.db.execute("UPDATE tasks SET status='queued', attempts=0, lease_owner=NULL WHERE id=?", (dst["id"],))
        reopened = TaskQueue(Database(self.db.path))
        second = reopened.claim_lease_with_handoffs(dst["id"], "qa-testing")
        self.assertEqual(first, second)
        handoffs = [m for m in reopened.list_messages(dst["id"]) if m["msg_type"] == "handoff"]
        self.assertEqual(len(handoffs), 1)
        self.assertEqual(handoffs[0]["from_agent"], "software-architect")
        self.assertEqual(handoffs[0]["to_agent"], "qa-testing")
        self.assertNotIn("private case instruction", json.dumps(handoffs))

    def test_chief_21_agent_registry_offline_cooperation(self):
        from lexagent.config import Settings
        from lexagent.memory import MemoryStore
        chief = ChiefSupervisor(Settings(), self.db, MemoryStore(self.db), self.queue,
                                None, None, None, None)
        workers = [a.id for a in AGENTS if a.id != "chief-supervisor"]
        self.assertEqual(len(workers), 20)
        upstream = None
        observed = []
        async def fixture_handler(task):
            evidence = task.get("dependency_evidence")
            self.assertIsInstance(evidence, list)
            if observed:
                self.assertEqual(len(evidence), 1)
                self.assertEqual(evidence[0]["source_agent"], observed[-1])
                self.assertTrue(evidence[0]["result_ok"])
            else:
                self.assertEqual(evidence, [])
            observed.append(task["assigned_agent"])
            return {"ok": True}
        chief.register_custom_handler("fixture", fixture_handler)
        for worker in workers:
            task = self.task(worker, "fixture", deps=[upstream] if upstream else [])
            upstream = task["id"]
        with patch("socket.socket.connect", side_effect=AssertionError("network forbidden")):
            summary = asyncio.run(chief.drain_parent("run_fixture", max_waves=25))
        self.assertEqual(summary["completed"], 20)
        self.assertEqual(observed, workers)
        self.assertEqual(len([m for m in self.queue.list_messages(limit=100) if m["msg_type"] == "handoff"]), 19)
        self.assertTrue(self.db.verify_event_chain()["ok"])

    def test_auditor_receives_negative_evidence_ordinary_agent_does_not(self):
        src = self.task("software-architect", "source")
        self.assertTrue(self.queue.claim_lease(src["id"], "software-architect"))
        self.queue.fail_or_retry(src["id"], "software-architect", "fixture failure", retryable=False)
        ordinary = self.task("qa-testing", "consumer", deps=[src["id"]])
        audit = self.task("independent-auditor", "independent_audit", deps=[src["id"]])
        self.assertEqual([t["id"] for t in self.queue.ready_tasks(parent_id="run_fixture")], [audit["id"]])
        self.assertEqual(self.queue.get(ordinary["id"])["status"], "blocked")
        evidence = self.queue.claim_lease_with_handoffs(audit["id"], "independent-auditor")
        self.assertEqual(evidence[0]["status"], "failed")
        self.assertFalse(evidence[0]["result_ok"])

    def test_concurrent_claim_only_one_worker_receives_evidence(self):
        from concurrent.futures import ThreadPoolExecutor
        src = self.task("software-architect", "source")
        self.finish(src)
        dst = self.task("qa-testing", "consumer", deps=[src["id"]])
        self.queue.ready_tasks(parent_id="run_fixture")
        def claim(_):
            return TaskQueue(Database(self.db.path)).claim_lease_with_handoffs(dst["id"], "qa-testing")
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(claim, range(2)))
        self.assertEqual(sum(r is not None for r in results), 1)
        self.assertEqual(len(self.queue.list_messages(dst["id"])), 1)

    def test_message_write_failure_rolls_back_lease(self):
        import sqlite3
        src = self.task("software-architect", "source")
        self.finish(src)
        dst = self.task("qa-testing", "consumer", deps=[src["id"]])
        self.queue.ready_tasks(parent_id="run_fixture")
        self.db.execute("CREATE TRIGGER fixture_fail_message BEFORE INSERT ON agent_messages BEGIN SELECT RAISE(ABORT, 'fixture failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.queue.claim_lease_with_handoffs(dst["id"], "qa-testing")
        self.assertEqual(self.queue.get(dst["id"])["status"], "queued")
        self.assertEqual(self.queue.get(dst["id"])["attempts"], 0)
        self.assertEqual(self.queue.list_messages(dst["id"]), [])
