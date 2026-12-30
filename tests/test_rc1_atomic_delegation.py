"""Offline regression for Chief mission admission and complete delegation."""
import asyncio
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from lexagent.agents import AGENTS
from lexagent.chief import ChiefSupervisor
from lexagent.config import Settings
from lexagent.db import Database, utc_now_iso
from lexagent.memory import MemoryStore
from lexagent.queue import TaskQueue


class AtomicDelegationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Database(Path(tmp.name) / "fixture.db")
        self.queue = TaskQueue(self.db)
        self.chief = ChiefSupervisor(Settings(), self.db, MemoryStore(self.db),
                                     self.queue, None, None, None, None)

    def install_plan(self, plan, during_plan=None):
        async def select(*_):
            if during_plan:
                during_plan()
            return plan, "fixture", ""
        self.chief._select_plan = select

    def complete_plan(self):
        agents = [a.id for a in AGENTS]
        workers = [a for a in agents if a not in {"chief-supervisor", "independent-auditor"}]
        tasks = [{"key": a, "agent": a, "title": a, "kind": "fixture", "depends_on": []}
                 for a in workers]
        tasks.append({"key": "audit", "agent": "independent-auditor", "title": "Audit",
                      "kind": "independent_audit", "depends_on": workers})
        return {"selected_agents": agents, "tasks": tasks}

    def assert_empty(self):
        for table in ("runs", "tasks", "agent_messages", "execution_events"):
            self.assertEqual(self.db.query_one(f"SELECT count(*) AS n FROM {table}")["n"], 0, table)

    def test_interruption_while_delegating_rolls_back_whole_mission(self):
        self.install_plan(self.complete_plan())
        self.db.execute("CREATE TRIGGER fail_audit_delegate BEFORE INSERT ON agent_messages "
                        "WHEN NEW.to_agent='independent-auditor' BEGIN SELECT RAISE(ABORT,'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            asyncio.run(self.chief.execute_instruction("fixture"))
        self.assert_empty()

    def test_stop_resume_during_planning_denies_stale_admission(self):
        def stop_resume():
            self.db.set_control_mode("emergency_stop", "owner")
            self.db.set_control_mode("running", "owner")
        self.install_plan(self.complete_plan(), stop_resume)
        # If wrongly admitted, this handler would run (without network).
        visited = []
        async def handler(task):
            visited.append(task["id"])
            return {"ok": True}
        self.chief.register_custom_handler("fixture", handler)
        result = asyncio.run(self.chief.execute_instruction("fixture"))
        self.assertFalse(result["ok"])
        self.assertEqual(visited, [])
        self.assertEqual(self.db.query_all("SELECT * FROM runs"), [])

    def test_all_21_roles_and_auditor_receive_complete_atomic_plan(self):
        self.install_plan(self.complete_plan())
        seen = []
        async def handler(task):
            seen.append(task["assigned_agent"])
            # All delegates, including auditor, must already exist before work.
            self.assertEqual(len([m for m in self.queue.list_messages(limit=200)
                                 if m["msg_type"] == "delegate"]), 20)
            return {"ok": True}
        self.chief.register_custom_handler("fixture", handler)
        result = asyncio.run(self.chief.execute_instruction("fixture"))
        self.assertTrue(result["ok"], result)
        self.assertEqual(len(seen), 19)
        self.assertEqual(set(result["selected_agents"]), {a.id for a in AGENTS})
        self.assertEqual(result["completed"], 20)
        audit = next(t for t in result["tasks"] if t["agent"] == "independent-auditor")
        receipts = [m for m in self.queue.list_messages(audit["id"], limit=30) if m["msg_type"] == "handoff"]
        self.assertEqual(len(receipts), 19)
        self.assertEqual(audit["result"]["verdict"], "approved")
        self.assertTrue(self.db.verify_event_chain()["ok"])

    def test_legacy_partial_plan_cannot_resume_or_pass(self):
        now = utc_now_iso()
        self.db.execute("INSERT INTO runs (id,goal,initiated_by,status,selected_agents_json,created_at,updated_at)"
                        " VALUES (?,?,?,'running',?,?,?)",
                        ("run_partial", "fixture", "owner",
                         json.dumps(["chief-supervisor", "software-architect", "independent-auditor"]), now, now))
        t = self.queue.enqueue(goal="fixture", title="Partial", assigned_agent="software-architect",
                               parent_id="run_partial", input_data={"kind": "fixture"})
        visited = []
        async def handler(task):
            visited.append(task["id"])
            return {"ok": True}
        self.chief.register_custom_handler("fixture", handler)
        result = asyncio.run(self.chief.resume_run("run_partial"))
        self.assertEqual(result["status"], "plan_incomplete")
        self.assertFalse(result["ok"])
        self.assertFalse(visited)
        self.assertEqual(self.queue.get(t["id"])["status"], "queued")

    def test_full_plan_can_resume_after_checkpoint_failure(self):
        self.install_plan(self.complete_plan())
        def unavailable():
            raise OSError("fixture persistence outage")
        self.chief.checkpoint_sink = unavailable
        first = asyncio.run(self.chief.execute_instruction("fixture"))
        self.assertEqual(first["status"], "persistence_blocked")
        self.assertEqual(first["completed"], 0)
        fresh = ChiefSupervisor(Settings(), Database(self.db.path), MemoryStore(self.db),
                                TaskQueue(Database(self.db.path)), None, None, None, None)
        async def handler(_):
            return {"ok": True}
        fresh.register_custom_handler("fixture", handler)
        result = asyncio.run(fresh.resume_run(first["run_id"]))
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["completed"], 20)
        self.assertTrue(self.db.verify_event_chain()["ok"])

    def test_real_default_cost_plan_executes(self):
        from lexagent.cli import build_runtime
        from unittest.mock import patch
        with tempfile.TemporaryDirectory() as tmp:
            runtime = build_runtime(Settings(data_dir=Path(tmp)))
            with patch("socket.socket.connect", side_effect=AssertionError("network forbidden")):
                result = asyncio.run(runtime["chief"].execute_instruction("Review cost budget"))
            self.assertTrue(result["ok"], result)
            self.assertEqual(result["completed"], 2)
            self.assertEqual(set(result["selected_agents"]),
                             {"chief-supervisor", "resource-cost-manager", "independent-auditor"})
            self.assertTrue(runtime["db"].verify_event_chain()["ok"])

    def test_missing_dependency_is_not_silently_dropped(self):
        plan = self.complete_plan()
        plan["tasks"][0]["depends_on"] = ["missing"]
        self.install_plan(plan)
        with self.assertRaises(ValueError):
            asyncio.run(self.chief.execute_instruction("fixture"))
        self.assert_empty()


if __name__ == "__main__":
    unittest.main()
