"""Offline REST simulation with real-shaped timestamps, no service or provider use."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import json
from pathlib import Path
import tempfile
import unittest

import httpx
from lexagent.agents import AGENTS
from lexagent.config import Settings
from lexagent.durable_execution import DurableExecution, ExecutionDenied, LEASE, _fields
from lexagent.firestore_sync import FirestoreSync


class TimestampStore:
    def __init__(self, date_header=False):
        self.now = datetime(2026, 12, 29, 12, tzinfo=timezone.utc)
        self.docs = {}
        self.version = 0
        self.date_header = date_header
        self.before_commit = None

    def sync(self):
        return FirestoreSync("fixture", "fixture", token_provider=lambda: "fixture",
                             http_client=httpx.Client(transport=httpx.MockTransport(self.handle)))

    def stamp(self):
        self.version += 1
        return (self.now + timedelta(microseconds=self.version)).isoformat()

    def put(self, table, key, state):
        name = self.sync()._doc_path(table, key)
        self.docs[name] = {"name": name, "fields": _fields(state), "updateTime": self.stamp()}

    def handle(self, req):
        headers = {"Date": format_datetime(self.now, usegmt=True)} if self.date_header else {}
        if req.method == "GET":
            name = req.url.path.removeprefix("/v1/")
            if name not in self.docs:
                return httpx.Response(404, headers=headers)
            return httpx.Response(200, json=deepcopy(self.docs[name]), headers=headers)
        writes = json.loads(req.content)["writes"]
        if self.before_commit:
            hook, self.before_commit = self.before_commit, None
            hook(writes)
        for w in writes:
            current = self.docs.get(w["update"]["name"])
            pre = w["currentDocument"]
            if ("updateTime" in pre and (not current or current["updateTime"] != pre["updateTime"])
                    or pre.get("exists") is False and current is not None):
                return httpx.Response(409, headers=headers)
        for w in writes:
            doc = deepcopy(w["update"])
            self.docs[doc["name"]] = {**doc, "updateTime": self.stamp()}
        return httpx.Response(200, json={"commitTime": self.stamp(),
                              "writeResults": [{} for _ in writes]}, headers=headers)


class CloudLeaseClockTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.settings = Settings(data_dir=Path(tmp.name))
        self.fs = TimestampStore()
        self.fs.put("execution_monthly", "2026-12", {"month": "2026-12", "enabled": True,
                    "free_tier_verified": True, "cap": self.settings.monthly_actions_minute_cap,
                    "reserved_minutes": 0})
        store = self.make()
        store.set_control("emergency_stop")
        store.set_control("running")

    def make(self):
        return DurableExecution(self.fs.sync(), self.settings, clock=lambda: self.fs.now)

    def job(self, agents=None, assigned_worker=""):
        return self.make().create("run-1", "Audit repository", agents or ["chief-supervisor"],
                                  "queued", assigned_worker=assigned_worker)

    def test_expired_inflight_is_quarantined_after_instance_restart(self):
        self.job()
        lease = self.make().claim("run-1", "worker-a")
        self.make().begin_step("run-1", "worker-a", lease["fence"], "chief-supervisor")
        self.fs.now += LEASE + timedelta(seconds=2)
        with self.assertRaisesRegex(ExecutionDenied, "reconciliation"):
            self.make().claim("run-1", "worker-b")
        self.assertEqual(self.make().get("run-1")["status"], "needs_review")

    def test_old_update_timestamp_cannot_resurrect_expired_lease(self):
        self.job()
        lease = self.make().claim("run-1", "worker-a")
        self.fs.now += LEASE + timedelta(seconds=2)
        with self.assertRaisesRegex(ExecutionDenied, "Stale"):
            self.make().heartbeat("run-1", "worker-a", lease["fence"])

    def test_response_date_advances_authority_not_document_update_time(self):
        self.fs.date_header = True
        store = self.make()
        self.fs.now += timedelta(minutes=5)
        store.control()
        self.assertGreaterEqual(store.now(), self.fs.now)
        # Older Date values (e.g. responses reordered by transport) must not
        # reset a more recent monotonic anchor.
        previous = store.now()
        self.fs.now -= timedelta(minutes=2)
        store.control()
        self.assertGreaterEqual(store.now(), previous)

    def test_all_21_complete_across_new_worker_with_fenced_resume(self):
        agents = [a.id for a in AGENTS]
        self.job(agents)
        lease = self.make().claim("run-1", "worker-a")
        def complete(store, who, fence, agent):
            return store.progress("run-1", who, fence, {"completed_key": agent,
                "agent_output": {"agent_id": agent, "ok": True,
                    "inference_type": "deterministic_only", "tokens_in": 0, "tokens_out": 0,
                    "evidence": {"repo_map": {"ok": True, "files_sampled": 4}}}})
        for agent in agents[:10]:
            self.make().begin_step("run-1", "worker-a", lease["fence"], agent)
            complete(self.make(), "worker-a", lease["fence"], agent)
        self.fs.now += LEASE + timedelta(seconds=2)
        new = self.make().claim("run-1", "worker-b")
        self.assertGreater(new["fence"], lease["fence"])
        with self.assertRaises(ExecutionDenied):
            self.make().begin_step("run-1", "worker-a", lease["fence"], agents[10])
        for agent in agents[10:]:
            out = self.make().begin_step("run-1", "worker-b", new["fence"], agent)
            if agent == "independent-auditor":
                self.assertEqual(len(out["handoffs"]), 20)
            complete(self.make(), "worker-b", new["fence"], agent)
        self.make().progress("run-1", "worker-b", new["fence"], {"status": "completed"})
        job = self.make().get("run-1")
        self.assertEqual(job["completed_keys"], agents)
        self.assertEqual(job["status"], "completed")

    def test_repository_audit_tool_evidence_survives_worker_restart(self):
        # Actual local git and repository-map tool, not a fake tool response.
        import asyncio
        import subprocess
        from lexagent.cloud_worker import run_agent_step, verify_audit_checkout, V5
        from lexagent.dev_tools import DevWorkspace
        repo = self.settings.data_dir / "v5-fixture"
        repo.mkdir()
        (repo / "package.json").write_text('{"name":"fixture","version":"0.0.1"}')
        (repo / "app.ts").write_text("export const fixture = true;\n")
        def git(*args):
            return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)
        git("init")
        git("remote", "add", "origin", "https://github.com/" + V5 + ".git")
        git("add", ".")
        git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-m", "fixture")
        settings = Settings(data_dir=self.settings.data_dir, target_repo=V5, target_repo_path=repo)
        runtime = {"settings": settings, "dev": DevWorkspace(settings)}
        revision = verify_audit_checkout(runtime)
        self.assertEqual(revision, git("rev-parse", "HEAD").stdout.strip())
        agents = ["software-architect", "frontend-dev", "independent-auditor"]
        self.job(agents)
        lease = self.make().claim("run-1", "worker-a")
        receipts = self.make().begin_step("run-1", "worker-a", lease["fence"], agents[0])["handoffs"]
        result = asyncio.run(run_agent_step(runtime, agents[0], "Audit repository", run_id="run-1",
                                           extra_context={"handoffs": receipts}, use_llm=False))
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["evidence"]["repo_map"]["files_sampled"], 2)
        self.make().progress("run-1", "worker-a", lease["fence"],
                             {"completed_key": agents[0], "agent_output": result})
        self.fs.now += LEASE + timedelta(seconds=2)
        new = self.make().claim("run-1", "worker-b")
        evidence = self.make().begin_step("run-1", "worker-b", new["fence"], agents[1])["handoffs"]
        self.assertEqual(evidence[0]["observations"]["repo_mapped"], True)
        self.assertEqual(evidence[0]["metrics"]["files_sampled"], 2)
        # Verify the V5 checkout guard also refuses modified local sources.
        (repo / "app.ts").write_text("changed")
        self.assertIsNone(verify_audit_checkout(runtime))

    def test_ambiguous_create_identical_payload_is_idempotent(self):
        def race(writes):
            candidate = next(w["update"] for w in writes if "/lex_execution_jobs/" in w["update"]["name"])
            self.fs.put("execution_jobs", "run-1", json.loads(candidate["fields"]["state"]["stringValue"]))
        self.fs.before_commit = race
        result = self.job(assigned_worker="worker-a")
        self.assertFalse(result["created"])
        self.assertEqual(result["assigned_worker"], "worker-a")

    def test_ambiguous_create_never_adopts_different_worker_or_roster(self):
        def race(writes):
            candidate = next(w["update"] for w in writes if "/lex_execution_jobs/" in w["update"]["name"])
            different = json.loads(candidate["fields"]["state"]["stringValue"])
            different.update(assigned_worker="other-worker", selected_agents=["independent-auditor"])
            self.fs.put("execution_jobs", "run-1", different)
        self.fs.before_commit = race
        with self.assertRaises(ExecutionDenied):
            self.job(assigned_worker="worker-a")


if __name__ == "__main__":
    unittest.main()
