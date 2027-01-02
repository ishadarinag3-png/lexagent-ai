"""Parallel Sprint A01 tests: agent activation blockers, cloud readiness & iPhone Control Centre.

All tests are strictly deterministic/mocked (₹0, zero live API calls, sockets blocked by conftest).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lexagent.agents import AGENT_BY_ID
from lexagent.api import create_app
from lexagent.chief import ACTION_APPROVAL_MAP, ChiefSupervisor, resolve_task_approval
from lexagent.cli import build_runtime
from lexagent.cloud_worker import execute_cloud_run, run_agent_step
from lexagent.config import Settings
from lexagent.db import Database
from lexagent.model_router import (
    MODEL_POLICY_TABLE,
    ModelRouter,
    NonRetryableProviderError,
    QuotaExhaustedError,
)
from lexagent.queue import TaskQueue


def test_registry_to_dag_approval_mapping_and_policy_report():
    # Every registry-gated mutating kind maps to requires_approval=True
    for kind in ACTION_APPROVAL_MAP:
        req, reason = resolve_task_approval("devops-deployment", kind)
        assert req is True
        assert reason

    # Read-only discovery/audit tasks remain non-gated
    for kind in ("map_repo", "security_scan", "db_integrity", "discover_sci", "cost_audit", "independent_audit"):
        req, _ = resolve_task_approval("chief-supervisor", kind)
        assert req is False

    # Unknown agent requesting gated action fails closed
    req_u, reason_u = resolve_task_approval("nonexistent-agent", "production_deploy")
    assert req_u is True
    assert "Unknown agent" in reason_u

    rep = ChiefSupervisor.approval_policy_report()
    assert set(ACTION_APPROVAL_MAP.keys()).issubset(rep["mapped_kinds"].keys())
    assert "publish_judgment" in rep["agents"]["judgment-verifier"]
    assert "production_deploy" in rep["agents"]["devops-deployment"]


def test_enqueue_requires_approval_creates_row_and_enforces_exactly_once(tmp_path: Path):
    db = Database(tmp_path / "q.db")
    q = TaskQueue(db)

    t = q.enqueue(
        goal="Publish verified judgment",
        title="Publish SC Judgment",
        assigned_agent="judgment-verifier",
        input_data={"kind": "publish_judgment", "judgment_id": "jdg_1"},
        requires_approval=True,
        approval_reason="Owner must approve public judgment publication.",
    )
    assert t["status"] == "awaiting_approval"
    assert t["approval_status"] == "pending"

    approvals = q.list_approvals(status="pending")
    assert len(approvals) == 1
    assert approvals[0]["task_id"] == t["id"]
    assert approvals[0]["action_type"] == "publish_judgment"
    assert q.ready_tasks() == []
    assert q.claim_lease(t["id"], "judgment-verifier") is False

    # Duplicate idempotency_key returns existing task without creating a duplicate approval
    dup = q.enqueue(
        goal="Publish verified judgment",
        title="Publish SC Judgment",
        assigned_agent="judgment-verifier",
        idempotency_key="idem-pub-1",
        input_data={"kind": "publish_judgment"},
        requires_approval=True,
    )
    dup2 = q.enqueue(
        goal="Publish verified judgment",
        title="Publish SC Judgment",
        assigned_agent="judgment-verifier",
        idempotency_key="idem-pub-1",
        input_data={"kind": "publish_judgment"},
        requires_approval=True,
    )
    assert dup["id"] == dup2["id"]
    assert len(q.list_approvals(status="pending")) == 2  # t + dup (not dup2)

    # Approve exactly once; replay MUST raise ValueError
    decided = q.decide_approval(approvals[0]["id"], "approved", "owner", "Verified.")
    assert decided is not None and decided["status"] == "approved"
    with pytest.raises(ValueError, match="replay rejected"):
        q.decide_approval(approvals[0]["id"], "rejected", "owner", "Try again.")
    assert q.get(t["id"])["status"] == "queued"
    assert any(rt["id"] == t["id"] for rt in q.ready_tasks())


def test_expired_lease_recovery_and_emergency_stop_blocks_execution(tmp_path: Path):
    db = Database(tmp_path / "rec.db")
    q = TaskQueue(db)
    t = q.enqueue(goal="Check DB", title="DB check", assigned_agent="database-engineer", max_retries=2)
    assert q.claim_lease(t["id"], "database-engineer", lease_seconds=60) is True
    # Simulate crashed worker with expired lease
    db.execute("UPDATE tasks SET lease_expires_at = '2020-01-01T00:00:00+00:00' WHERE id = ?", (t["id"],))
    recovered = q.recover_expired_leases()
    assert recovered == 1
    assert q.get(t["id"])["status"] == "queued"

    # Emergency stop blocks ready_tasks and claim_lease atomically
    db.set_control_mode("emergency_stop", "owner", "Incident drill")
    assert q.ready_tasks() == []
    assert q.claim_lease(t["id"], "database-engineer") is False


@pytest.mark.asyncio
async def test_model_router_auth_fail_fast_persistent_cooldown_and_helium_policy(tmp_path: Path):
    db = Database(tmp_path / "mr.db")
    s_mock = Settings(data_dir=tmp_path, execution_mode="mock", free_tier_only=True, gemini_api_key="AIza_fake_unit_test_0000")

    # 1. Helium explicitly unverified/blocked in policy table & discovery
    by_model = {m["model"]: m["tier"] for m in MODEL_POLICY_TABLE}
    assert by_model["gemini-4-helium"] == "unverified_blocked_under_zero_budget"

    class _Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "models": [
                    {"name": "models/gemini-4-helium", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
                ]
            }

    class _Client:
        def get(self, _url, headers=None):
            return _Resp()

    disc = ModelRouter(s_mock, db).discover_gemini_models(http_client=_Client())  # type: ignore[arg-type]
    assert disc["free_eligible"] == ["gemini-3.5-flash-lite"]
    dmap = {m["id"]: m["free_tier_eligibility"] for m in disc["models"]}
    assert dmap["gemini-4-helium"] == "unverified_blocked_under_zero_budget"

    # 2. HTTP 401 NonRetryableProviderError does NOT retry the same provider
    call_counts: dict[str, int] = {}

    async def auth_fail_transport(spec, _sys, _usr, _max):
        call_counts[spec.id] = call_counts.get(spec.id, 0) + 1
        raise NonRetryableProviderError("auth failed", status_code=401, error_code="auth_failed")

    r_auth = ModelRouter(s_mock, db, custom_transport=auth_fail_transport)
    res_auth = await r_auth.complete(
        capability="complex", system_prompt="sys", user_prompt="hello", agent_id="chief-supervisor", retries_per_provider=2
    )
    assert res_auth.ok is False
    assert res_auth.error_code == "auth_failed"
    assert all(cnt == 1 for cnt in call_counts.values())

    # 3. HTTP 429 persists cooldown across fresh ModelRouter instantiation
    async def rate_limit_transport(spec, _sys, _usr, _max):
        raise QuotaExhaustedError("429 simulated", retry_after_seconds=120.0)

    r_rl = ModelRouter(s_mock, db, custom_transport=rate_limit_transport)
    await r_rl.complete(capability="fast", system_prompt="sys", user_prompt="hello", agent_id="website-monitor")
    r_fresh = ModelRouter(s_mock, db)
    cds = r_fresh.get_cooldowns()
    assert cds.get("gemini-flash-lite", 0) > 0
    st_map = {p["id"]: p["status"] for p in r_fresh.list_status()["providers"]}
    assert st_map["gemini-flash-lite"] == "rate_limited_cooldown"


@pytest.mark.asyncio
async def test_model_router_forbids_test_hooks_outside_mock_and_enforces_budget(tmp_path: Path):
    db = Database(tmp_path / "guard.db")
    s_live = Settings(data_dir=tmp_path, execution_mode="live", free_tier_only=True, gemini_api_key="AIza_fake_unit_test_0000")

    async def sneaky_transport(spec, _sys, _usr, _max):
        return {"text": "should never execute", "tokens_in": 1, "tokens_out": 1}

    router = ModelRouter(s_live, db, custom_transport=sneaky_transport)
    assert router.test_hooks_active() is True
    res = await router.complete(capability="fast", system_prompt="sys", user_prompt="hi", agent_id="chief-supervisor")
    assert res.ok is False
    assert res.error_code == "test_hook_forbidden"

    disc = router.discover_gemini_models(http_client=object())  # type: ignore[arg-type]
    assert disc["ok"] is False
    assert "forbidden" in disc["error"]

    # Budget exhaustion stops execution cleanly under mock mode
    s_cap = Settings(data_dir=tmp_path, execution_mode="mock", free_tier_only=True, daily_request_cap=1, daily_token_cap=50000, gemini_api_key="AIza_fake_unit_test_0000")
    r_cap = ModelRouter(s_cap, db, custom_transport=sneaky_transport)
    ok1 = await r_cap.complete(capability="fast", system_prompt="sys", user_prompt="first", agent_id="chief-supervisor", max_tokens=20)
    assert ok1.ok is True
    blk2 = await r_cap.complete(capability="fast", system_prompt="sys", user_prompt="second", agent_id="chief-supervisor", max_tokens=20)
    assert blk2.ok is False
    assert blk2.inference_type == "blocked_quota"
    assert blk2.error_code == "daily_cap_exceeded"


@pytest.mark.asyncio
async def test_cloud_worker_blocks_expired_token_and_preserves_receipt_fields(tmp_settings, monkeypatch):
    monkeypatch.setenv("LEXAGENT_APP_URL", "https://lexagent-ai-example.run.app")
    monkeypatch.setenv("LEXAGENT_WORKER_TOKEN", "fake-worker-token-value")
    past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    monkeypatch.setenv("LEXAGENT_WORKER_TOKEN_EXPIRES_AT", past)
    res_exp = await execute_cloud_run(mode="queued", settings=tmp_settings)
    assert res_exp["ok"] is False
    assert res_exp["status"] == "blocked_worker_token_expired"

    monkeypatch.delenv("LEXAGENT_WORKER_TOKEN", raising=False)
    monkeypatch.delenv("LEXAGENT_WORKER_TOKEN_EXPIRES_AT", raising=False)
    res_miss = await execute_cloud_run(mode="queued", settings=tmp_settings)
    assert res_miss["ok"] is False
    assert res_miss["status"] == "blocked_worker_token_missing"

    # Provenance propagation on run_agent_step
    from lexagent import model_router as mr

    s = Settings(**{**tmp_settings.__dict__, "gemini_api_key": "AIza_fake_unit_test_0000"})
    rt = build_runtime(s)

    async def fake_http(self, spec, _sys, _usr, _max):
        return {"text": "grounded check", "tokens_in": 11, "tokens_out": 7, "response_id": "resp-abc-123", "model_version": "gemini-4-hydrogen-001"}

    monkeypatch.setattr(mr.ModelRouter, "_default_http_call", fake_http)
    out = await run_agent_step(rt, "chief-supervisor", "Check provenance", run_id="run_prov_1", use_llm=True)
    assert out["ok"] is True
    assert out["response_id"] == "resp-abc-123"
    assert out["model_version"] == "gemini-4-hydrogen-001"


@pytest.mark.asyncio
async def test_specialist_failure_triggers_auditor_criticism(tmp_path: Path):
    s = Settings(data_dir=tmp_path, allow_preview=False)
    rt = build_runtime(s)

    async def fail_tool(_task):
        return {"ok": False, "retryable": False, "error": "Synthetic tool failure for auditor test."}

    rt["chief"].register_custom_handler("map_repo", fail_tool)
    res = await rt["chief"].execute_instruction("Map target repository architecture")
    assert res["status"] == "completed_with_issues"
    audit_task = next(t for t in res["tasks"] if t["agent"] == "independent-auditor")
    assert audit_task["result"]["verdict"] == "issues_flagged"
    assert audit_task["result"]["failed_siblings"]


def test_control_centre_readiness_endpoint_auth_honesty_and_redaction(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    secret_tok = "owner-secret-token-never-expose-987654"
    secret_gem = "AIzaSySecretKeyNeverExpose0000000000"
    monkeypatch.setenv("LEXAGENT_DATA_DIR", str(tmp_path / "cc_data"))
    monkeypatch.setenv("LEXAGENT_OWNER_TOKEN", secret_tok)
    monkeypatch.setenv("LEXAGENT_ALLOW_PREVIEW", "false")
    monkeypatch.setenv("LEXAGENT_FREE_TIER_ONLY", "true")
    monkeypatch.setenv("GEMINI_API_KEY", secret_gem)
    monkeypatch.delenv("LEXAGENT_WORKER_TOKEN", raising=False)
    app = create_app()
    client = TestClient(app)

    assert client.get("/api/control-centre/readiness").status_code == 401
    resp = client.get("/api/control-centre/readiness", headers={"Authorization": f"Bearer {secret_tok}"})
    assert resp.status_code == 200
    raw = resp.text
    assert secret_tok not in raw
    assert secret_gem not in raw

    body = resp.json()
    assert len(body["agents"]) == 21
    assert body["execution_honesty"]["live_llm_verified_agents_count"] == 0
    assert body["execution_honesty"]["deterministic_only_agents_count"] == 21
    assert body["execution_honesty"]["publication_allowed"] is False
    assert body["cloud_readiness"]["test_hooks_active"] is False
    assert body["cloud_readiness"]["gemini_key_present"] is True
    assert body["cloud_readiness"]["worker_token_env_present"] is False
    assert body["audit"]["sqlite_ok"] is True
    assert any(m["model"] == "gemini-4-helium" for m in body["models"]["model_policy"])
