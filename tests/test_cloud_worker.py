from __future__ import annotations

import json
import pytest
from fastapi.testclient import TestClient

from lexagent.agents import AGENTS
from lexagent.api import create_app
from lexagent.cloud_worker import execute_cloud_run
from lexagent.db import Database
from lexagent.model_router import ModelRouter, ProviderSpec
from lexagent.security import detect_confidential_data, hash_token


def test_confidential_data_guard_blocks_pii_and_allows_normal_prompts():
    assert detect_confidential_data("Audit SSRF safeguards in CLPA repo and probe SCI")["blocked"] is False
    assert detect_confidential_data("[CONFIDENTIAL] Client name: ABC")["blocked"] is True
    assert "aadhaar_number" in detect_confidential_data("Check ID 2345 6789 0123")["reasons"]
    assert "pan_card" in detect_confidential_data("PAN ABCDE1234F")["reasons"]
    assert "indian_mobile" in detect_confidential_data("Call +91 9876543210")["reasons"]
    assert "email_address" in detect_confidential_data("Email raj@myfirm.in")["reasons"]
    assert "embedded_secret" in detect_confidential_data("key AIzaSy" + "A" * 34)["reasons"]


def test_discover_gemini_models_enforces_strict_free_tier_allowlist(tmp_settings):
    db = Database(tmp_settings.db_path)
    s = tmp_settings.__class__(**{**tmp_settings.__dict__, "gemini_api_key": "fake_key_for_unit_test"})
    router = ModelRouter(s, db)

    class _FakeResp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "models": [
                    {"name": "models/gemini-4-hydrogen", "displayName": "Gemini 4 Hydrogen", "supportedGenerationMethods": ["generateContent"], "inputTokenLimit": 1000000},
                    {"name": "models/gemini-3.8-flash", "displayName": "Gemini 3.8 Flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-3.5-flash-lite", "displayName": "Gemini 3.5 Flash-Lite", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-4-neon", "displayName": "Gemini 4 Neon", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-mystery-preview", "displayName": "Mystery", "supportedGenerationMethods": ["generateContent"]},
                ]
            }

    class _FakeClient:
        def get(self, url, headers=None):
            assert headers and "x-goog-api-key" in headers
            return _FakeResp()

    disc = router.discover_gemini_models(http_client=_FakeClient())  # type: ignore[arg-type]
    assert disc["ok"] is True
    assert disc["free_eligible"] == ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
    by_id = {m["id"]: m["free_tier_eligibility"] for m in disc["models"]}
    assert by_id["gemini-4-neon"] == "paid_only_blocked"
    assert by_id["gemini-mystery-preview"] == "unverified_blocked_under_zero_budget"


@pytest.mark.asyncio
async def test_model_router_blocks_pii_and_daily_request_cap(tmp_settings):
    db = Database(tmp_settings.db_path)
    s = tmp_settings.__class__(**{**tmp_settings.__dict__, "gemini_api_key": "fake_key", "daily_request_cap": 1})
    calls = 0

    async def fake_transport(spec: ProviderSpec, sys_p: str, usr_p: str, max_t: int):
        nonlocal calls
        calls += 1
        return {"text": "ok", "tokens_in": 10, "tokens_out": 5}

    router = ModelRouter(s, db, custom_transport=fake_transport)
    pii_res = await router.complete(capability="complex", system_prompt="sys", user_prompt="Aadhaar 2345 6789 0123", agent_id="chief-supervisor")
    assert pii_res.ok is False and pii_res.inference_type == "blocked_pii"
    assert calls == 0

    ok_res = await router.complete(capability="complex", system_prompt="sys", user_prompt="Audit repo security", agent_id="chief-supervisor")
    assert ok_res.ok is True and ok_res.inference_type == "live_llm"
    assert calls == 1

    cap_res = await router.complete(capability="complex", system_prompt="sys", user_prompt="Second call", agent_id="chief-supervisor")
    assert cap_res.ok is False and cap_res.inference_type == "blocked_quota"
    assert cap_res.blocked_reason == "daily_request_cap"
    assert calls == 1


def test_cloud_queue_dispatch_claim_progress_cancel_resume_and_recovery(tmp_settings):
    worker_tok = "worker-token-" + "w" * 32
    s = tmp_settings.__class__(**{**tmp_settings.__dict__, "worker_token_hash": hash_token(worker_tok)})
    app = create_app(s)
    client = TestClient(app)
    hdr = {"Authorization": f"Bearer {tmp_settings.owner_token}"}
    whdr = {"Authorization": f"Bearer {worker_tok}"}

    # Unauthenticated blocked
    assert client.post("/api/chief/cloud/dispatch", json={"instruction": "hi test"}).status_code == 401

    # PII blocked before queueing
    pii = client.post("/api/chief/cloud/dispatch", headers=hdr, json={"instruction": "Review vakalatnama for PAN ABCDE1234F"})
    assert pii.status_code == 400
    assert pii.json()["status"] == "blocked_pii"

    # Valid dispatch saves ONLY run_id + mode in workflow inputs (no prompt leakage!)
    d = client.post("/api/chief/cloud/dispatch", headers=hdr, json={"instruction": "Audit security and check SCI source"})
    assert d.status_code == 200
    body = d.json()
    run_id = body["run_id"]
    assert body["status"] == "queued_cloud"
    assert set(body["dispatch_target"]["inputs"].keys()) == {"run_id", "mode"}

    # Queue next + claim
    nxt = client.get("/api/cloud/queue/next", headers=whdr).json()
    assert nxt["run"]["id"] == run_id
    claim = client.post(f"/api/cloud/runs/{run_id}/claim", headers=whdr, json={"worker_id": "gha-test-1"}).json()
    assert claim["ok"] is True

    # Progress update stores output, tokens, memory, and checkpoint
    prog = client.post(
        f"/api/cloud/runs/{run_id}/progress",
        headers=whdr,
        json={
            "status": "running_cloud",
            "agent_output": {
                "agent_id": "chief-supervisor",
                "inference_type": "live_llm",
                "ok": True,
                "model": "gemini-4-hydrogen",
                "tokens_in": 120,
                "tokens_out": 40,
                "latency_ms": 450.0,
                "tool_calls": [{"tool": "chief_context_snapshot", "ok": True}],
                "response": "Live executive plan.",
            },
            "completed_key": "chief-supervisor",
            "checkpoint": {"last_agent": "chief-supervisor"},
            "usage_record": {"provider": "gemini-hydrogen", "model": "gemini-4-hydrogen", "agent_id": "chief-supervisor", "tokens_in": 120, "tokens_out": 40},
            "log_entry": "chief-supervisor finished ok",
            "memory_writes": [{"namespace": "shared/cloud", "mem_key": "test_k", "content": "synced memory"}],
        },
    ).json()
    assert prog["ok"] is True and prog["cancel_requested"] is False

    # Cancel sets cancel_requested and returns it on next heartbeat
    can = client.post(f"/api/cloud/runs/{run_id}/cancel", headers=hdr).json()
    assert can["cancel_requested"] is True

    # Resume clears cancel_requested and preserves completed_keys checkpoint!
    res = client.post(f"/api/cloud/runs/{run_id}/resume", headers=hdr).json()
    assert res["status"] == "queued_cloud"
    assert "chief-supervisor" in res["completed_keys"]

    # Expired lease recovery picks up interrupted running_cloud run
    client.post(f"/api/cloud/runs/{run_id}/claim", headers=whdr, json={"worker_id": "gha-crashed"})
    rt_db = app.state.rt["db"]
    raw_rep = json.loads(rt_db.query_one("SELECT report_json FROM runs WHERE id = ?", (run_id,))["report_json"])
    raw_rep["lease_expires_at"] = "2020-01-01T00:00:00+00:00"
    rt_db.execute("UPDATE runs SET report_json = ? WHERE id = ?", (json.dumps(raw_rep), run_id))
    rec = client.get("/api/cloud/queue/next", headers=whdr).json()
    assert rec["run"]["id"] == run_id and rec.get("recovered_expired_lease") is True

    # Budget check exposed cleanly
    bud = client.get("/api/cloud/budget", headers=whdr).json()
    assert bud["actions"]["safe_monthly_minute_cap"] == 1500
    assert bud["gemini"]["total_tokens"] == 160


@pytest.mark.asyncio
async def test_cloud_worker_runs_all_21_agents_with_mock_transport(tmp_settings, monkeypatch):
    s = tmp_settings.__class__(**{**tmp_settings.__dict__, "gemini_api_key": "mock_key_for_21_agent_test"})
    from lexagent import cloud_worker
    from lexagent import model_router as mr

    async def fake_http(self, spec, sys_p, usr_p, max_t):
        return {"text": f"[{spec.model}] grounded response", "tokens_in": 20, "tokens_out": 10}

    # External sources and dynamic tool output are not deterministic model fixtures.
    async def fixture_context(rt, agent_id, goal):
        return {"tool_calls": [], "evidence": {"fixture": agent_id}}

    monkeypatch.setattr(cloud_worker, "_gather_specialist_context", fixture_context)
    monkeypatch.setattr(mr.ModelRouter, "_default_http_call", fake_http)
    monkeypatch.setattr(mr.ModelRouter, "discover_gemini_models", lambda self: {"ok": True, "free_eligible": ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite"], "total_models_returned": 3, "models": []})
    from unittest.mock import Mock
    from datetime import datetime, timezone
    bridge = Mock()
    now = datetime.now(timezone.utc)
    bridge.get_budget.return_value = {
        "actions": {"allowed_to_dispatch": True, "month_utc": now.strftime("%Y-%m")},
        "gemini": {"date_utc": now.strftime("%Y-%m-%d"), "total_tokens": 0, "calls": 0},
    }
    bridge.claim.return_value = {"ok": True, "run_mode": "test_all_21",
                                 "goal": "synthetic offline test", "selected_agents": [a.id for a in AGENTS]}
    bridge.progress.return_value = {"control_mode": "running", "cancel_requested": False}
    out = await cloud_worker.execute_cloud_run(run_id="synthetic-21", mode="test_all_21", settings=s, bridge=bridge, pace_seconds=0.0)
    assert out["status"] == "completed"
    assert len(out["agent_outputs"]) == len(AGENTS) == 21
    assert out["live_llm_ok"] == 21
    assert out["tokens_in"] == 420
    assert out["tokens_out"] == 210
    assert set(out["models_used"]).issubset({"gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite"})
