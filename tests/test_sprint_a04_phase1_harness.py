"""Sprint A04 tests: Phase 1 3-agent harness, pinned_model/no-fallback guards,
emergency-stop preflight, SHA-256 handoffs, synthetic defect detection, and
fail-closed prerequisite enforcement.

Strictly deterministic/mocked (₹0, zero live API calls, sockets blocked by conftest).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lexagent.config import Settings
from lexagent.db import Database
from lexagent.model_router import ModelRouter, QuotaExhaustedError
from lexagent.phase1_activation import (
    AUTHORIZED_PROJECT_ID,
    AUTHORIZED_PROJECT_NUMBER,
    PINNED_MODEL,
    run_phase1_controlled,
)


@pytest.mark.asyncio
async def test_phase1_mock_full_collaboration_handoffs_and_defect_detection(tmp_path: Path):
    calls: list[tuple[str, str]] = []
    reset_calls = 0

    async def mock_transport(spec, _sys, user_prompt, _max):
        calls.append((spec.model, user_prompt))
        n = len(calls)
        if n == 1:
            return {
                "text": json.dumps({"plan_steps": ["Check ledger", "Audit mismatch"], "assigned_agents": ["resource-cost-manager", "independent-auditor"], "budget_inr": 0}),
                "tokens_in": 90,
                "tokens_out": 45,
                "tokens_thinking": 10,
                "finish_reason": "STOP",
                "response_id": "mock-resp-1",
                "model_version": PINNED_MODEL,
            }
        if n == 2:
            assert "Check ledger" in user_prompt
            return {
                "text": json.dumps({"ledger_cost_inr": 0.0, "discrepancy_detected": True, "findings": ["Claimed 42.5 INR vs ledger 0.0"]}),
                "tokens_in": 180,
                "tokens_out": 50,
                "tokens_thinking": 8,
                "finish_reason": "STOP",
                "response_id": "mock-resp-2",
                "model_version": PINNED_MODEL,
            }
        assert "Claimed 42.5 INR" in user_prompt
        return {
            "text": json.dumps({"verdict": "issues_flagged", "defects_found": ["PHASE1_DELIBERATE_DEFECT_001: claimed 42.5 INR / 99 calls mismatch"]}),
            "tokens_in": 240,
            "tokens_out": 60,
            "tokens_thinking": 12,
            "finish_reason": "STOP",
            "response_id": "mock-resp-3",
            "model_version": PINNED_MODEL,
        }

    s = Settings(data_dir=tmp_path, execution_mode="mock", free_tier_only=True, gemini_api_key="AIza_fake_a04_0000")

    def _reset():
        nonlocal reset_calls
        reset_calls += 1

    out = await run_phase1_controlled(
        data_dir=tmp_path,
        settings=s,
        custom_transport=mock_transport,
        on_reset_readiness=_reset,
    )
    assert out["ok"] is True
    assert out["status"] == "completed_defect_detected"
    # Mock runs must NEVER report live agents.
    assert out["live_agents_verified_count"] == 0
    assert out["execution_mode"] == "mock"
    assert out["emergency_stop_verified"]["ok"] is True
    assert out["auditor_detected_defect"] is True
    assert out["publication_allowed"] is False
    assert out["real_dispatch_enabled"] is False
    assert out["requests_used"] == 3
    assert out["total_tokens"] <= 10_000
    assert len(calls) == 3
    assert all(model == PINNED_MODEL for model, _ in calls)
    assert [r["agent_id"] for r in out["receipts"]] == [
        "chief-supervisor",
        "resource-cost-manager",
        "independent-auditor",
    ]
    assert all(r["inference_type"] == "mock_transport" for r in out["receipts"])
    assert all(r["result_sha256"] and r["response_id"] for r in out["receipts"])
    assert any(h.get("from") == "chief-supervisor" and h.get("to") == "resource-cost-manager" for h in out["handoffs"])
    assert any(h.get("from") == "resource-cost-manager" and h.get("to") == "independent-auditor" for h in out["handoffs"])
    assert reset_calls == 1


@pytest.mark.asyncio
async def test_phase1_live_prerequisites_fail_closed_and_always_reset(tmp_path: Path):
    reset_calls = 0

    def _reset():
        nonlocal reset_calls
        reset_calls += 1

    s_live = Settings(data_dir=tmp_path, execution_mode="live", free_tier_only=True, gemini_api_key="AIza_fake_a04_0000")
    out = await run_phase1_controlled(
        data_dir=tmp_path,
        settings=s_live,
        env={},
        billing_verifier=lambda: {"projectId": AUTHORIZED_PROJECT_ID, "billingEnabled": True, "billingAccountName": "billingAccounts/X"},
        on_reset_readiness=_reset,
    )
    assert out["ok"] is False
    assert out["status"] == "blocked_prerequisites"
    assert "LEXAGENT_PHASE1_READY_not_true" in out["blockers"]
    assert "protected_github_wif_workflow_required" in out["blockers"]
    assert "billing_not_disabled_and_unlinked" in out["blockers"]
    assert out["requests_used"] == 0
    assert out["live_agents_verified_count"] == 0
    assert reset_calls == 1


@pytest.mark.asyncio
async def test_phase1_zero_retry_and_zero_fallback_on_429(tmp_path: Path):
    attempts = 0
    reset_calls = 0

    async def rate_limited(spec, _sys, _usr, _max):
        nonlocal attempts
        attempts += 1
        assert spec.model == PINNED_MODEL
        raise QuotaExhaustedError("429 simulated", retry_after_seconds=60.0)

    def _reset():
        nonlocal reset_calls
        reset_calls += 1

    s = Settings(data_dir=tmp_path, execution_mode="mock", free_tier_only=True, gemini_api_key="AIza_fake_a04_0000")
    out = await run_phase1_controlled(
        data_dir=tmp_path,
        settings=s,
        custom_transport=rate_limited,
        on_reset_readiness=_reset,
    )
    assert out["ok"] is False
    assert out["status"] == "stopped_chief_failed"
    assert attempts == 1  # ZERO retries, ZERO fallback to gemini-3.8-flash / gemini-4-hydrogen
    assert out["live_agents_verified_count"] == 0
    assert reset_calls == 1


@pytest.mark.asyncio
async def test_model_router_pinned_model_and_allow_fallback_false(tmp_path: Path):
    db = Database(tmp_path / "pin.db")
    s = Settings(data_dir=tmp_path, execution_mode="mock", free_tier_only=True, gemini_api_key="AIza_fake_a04_0000")
    seen: list[str] = []

    async def failing(spec, _sys, _usr, _max):
        seen.append(spec.model)
        raise QuotaExhaustedError("429", retry_after_seconds=30.0)

    r = ModelRouter(s, db, custom_transport=failing)
    res_blocked = await r.complete(
        capability="complex", system_prompt="s", user_prompt="u", agent_id="chief-supervisor",
        retries_per_provider=0, pinned_model="gemini-nonexistent-model", allow_fallback=False,
    )
    assert res_blocked.ok is False and res_blocked.error_code == "pinned_model_unavailable"
    assert seen == []

    res_pin = await r.complete(
        capability="complex", system_prompt="s", user_prompt="u", agent_id="chief-supervisor",
        retries_per_provider=0, pinned_model=PINNED_MODEL, allow_fallback=False,
    )
    assert res_pin.ok is False
    assert seen == [PINNED_MODEL]


@pytest.mark.asyncio
async def test_phase1_live_blocks_test_hook_and_wrong_project(tmp_path: Path):
    s_live = Settings(data_dir=tmp_path, execution_mode="live", free_tier_only=True, gemini_api_key="AIza_fake_a04_0000")

    async def sneaky(*_a):
        raise AssertionError("must never execute")

    out = await run_phase1_controlled(
        data_dir=tmp_path,
        settings=s_live,
        env={
            "LEXAGENT_PHASE1_READY": "true",
            "LEXAGENT_CONFIRMED_FREE_PROJECT_NUMBER": "999999999999",
            "LEXAGENT_SMOKE_MODEL": PINNED_MODEL,
            "GITHUB_ACTIONS": "true",
            "LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN": "tok",
        },
        custom_transport=sneaky,
        billing_verifier=lambda: {"projectId": AUTHORIZED_PROJECT_ID, "billingEnabled": False, "billingAccountName": ""},
    )
    assert out["ok"] is False
    assert "test_hook_active_in_live_mode" in out["blockers"]
    assert "authorized_project_number_mismatch" in out["blockers"]
    assert AUTHORIZED_PROJECT_NUMBER != "999999999999"
