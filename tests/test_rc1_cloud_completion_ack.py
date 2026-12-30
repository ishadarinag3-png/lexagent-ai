"""Real worker/HTTP/durable-state protocol; isolated storage and no model calls."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.cloud_worker import CloudBridgeClient, execute_cloud_run
from lexagent.config import Settings
from lexagent.durable_execution import DurableExecution
from lexagent.model_router import ModelRouter
from lexagent.security import hash_token
from tests.test_rc1_cloud_lease_clock import TimestampStore


class CloudCompletionAckTests(unittest.IsolatedAsyncioTestCase):
    async def exercise(self, failure=None, mode="queued", recover=False):
        with tempfile.TemporaryDirectory() as directory:
            token = "fixture-worker-token-1234567890"
            settings = Settings(data_dir=Path(directory), worker_token_hash=hash_token(token),
                                gemini_api_key="", free_tier_only=True)
            fs = TimestampStore()
            fs.now = datetime.now(timezone.utc)
            month, day = fs.now.strftime("%Y-%m"), fs.now.strftime("%Y-%m-%d")
            fs.put("execution_monthly", month, {"month": month, "enabled": True,
                "free_tier_verified": True, "cap": settings.monthly_actions_minute_cap,
                "reserved_minutes": 0, "actual_minutes": 0})
            fs.put("budget_authority", day, {"date": day, "enabled": True, "free_tier_verified": True,
                "verified_by": settings.owner_email, "provider": "fixture", "authority_version": 1,
                "verified_at": fs.now.isoformat(), "calls": 0, "tokens": 0, "actual_tokens": 0,
                "request_cap": settings.daily_request_cap, "token_cap": settings.daily_token_cap})
            # Daily budget has a separate field-level Firestore schema.
            path = fs.sync()._doc_path("budget_authority", day)
            values = json.loads(fs.docs[path]["fields"]["state"]["stringValue"])
            fs.docs[path]["fields"] = {
                k: ({"booleanValue": v} if type(v) is bool else
                    {"integerValue": str(v)} if type(v) is int else {"stringValue": v})
                for k, v in values.items()
            }
            store = DurableExecution(fs.sync(), settings, clock=lambda: fs.now)
            store.set_control("emergency_stop")
            store.set_control("running")
            agents = ["chief-supervisor", "database-engineer", "independent-auditor"]
            store.create("fixture-run", "Audit local integrity", agents, mode)
            app = create_app(settings)
            app.state.rt["firestore_sync"] = fs.sync()
            client = TestClient(app)
            terminal_attempts = []

            def adapter(req):
                payload = json.loads(req.content) if req.content else {}
                terminal = req.url.path.endswith("/progress") and payload.get("status") != "running_cloud"
                if terminal:
                    terminal_attempts.append(payload["status"])
                    if failure == "negative":
                        return httpx.Response(200, json={"ok": False})
                    if failure == "malformed":
                        return httpx.Response(200, json=[])
                r = client.request(req.method, req.url.raw_path.decode(), headers=dict(req.headers), content=req.content)
                if terminal and failure == "lost":
                    self.assertEqual(r.status_code, 200)
                    raise httpx.ReadTimeout("fixture lost final response", request=req)
                return httpx.Response(r.status_code, content=r.content, headers=dict(r.headers))

            with httpx.Client(transport=httpx.MockTransport(adapter)) as transport:
                bridge = CloudBridgeClient("https://fixture.run.app", token, http_client=transport)
                # Only the catalog response is replaced; no provider network is authorized.
                with patch.object(ModelRouter, "discover_gemini_models", return_value={
                    "ok": True, "free_eligible": [], "total_models_returned": 0
                }):
                    result = await execute_cloud_run(run_id="fixture-run", settings=settings,
                                                     bridge=bridge, pace_seconds=0)
            job = store.get("fixture-run")
            self.assertEqual(terminal_attempts, ["completed"], result)
            self.assertEqual(job["status"], "completed" if failure in (None, "lost") else "running_cloud")
            if mode == "queued":
                self.assertEqual(job["completed_keys"], agents)
                self.assertEqual(len(job["agent_handoffs"]["independent-auditor"]), 2)
            if failure is None:
                self.assertTrue(result["ok"], result)
            else:
                self.assertFalse(result["ok"], result)
                self.assertEqual(result["status"], "blocked_finalization_unverified")
            if recover:
                # No response was accepted before the terminal transaction.
                # Simulate lease expiry without changing any completed evidence.
                self.assertEqual(job["status"], "running_cloud")
                fs.put("execution_jobs", "fixture-run", {
                    **job, "expires": (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
                })
                failure = None
                with httpx.Client(transport=httpx.MockTransport(adapter)) as transport:
                    bridge = CloudBridgeClient("https://fixture.run.app", token, http_client=transport)
                    with patch("lexagent.cloud_worker.run_agent_step", side_effect=AssertionError("Step replayed")):
                        resumed = await execute_cloud_run(run_id="fixture-run", settings=settings,
                                                          bridge=bridge, pace_seconds=0)
                self.assertTrue(resumed["ok"], resumed)
                recovered = store.get("fixture-run")
                self.assertEqual(recovered["status"], "completed")
                self.assertEqual(recovered["fence"], job["fence"] + 1)
                self.assertEqual(recovered["agent_outputs"], job["agent_outputs"])
                self.assertEqual(recovered["agent_handoffs"], job["agent_handoffs"])
                self.assertEqual(terminal_attempts, ["completed", "completed"])
            return result

    async def test_expired_worker_can_finish_without_repeating_agents(self):
        await self.exercise("negative", recover=True)

    async def test_acknowledged_completion(self):
        await self.exercise()

    async def test_negative_ack_does_not_report_success(self):
        await self.exercise("negative")

    async def test_malformed_ack_does_not_report_success(self):
        await self.exercise("malformed")

    async def test_lost_ack_after_commit_is_not_retried(self):
        await self.exercise("lost")

    async def test_discovery_negative_ack(self):
        await self.exercise("negative", "discover_models")

    async def test_discovery_lost_ack(self):
        await self.exercise("lost", "discover_models")
