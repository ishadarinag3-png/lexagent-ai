from __future__ import annotations

import pytest

from lexagent.cloud_worker import run_agent_step
from lexagent.config import Settings
from lexagent.db import Database
from lexagent.model_router import ModelRouter, QuotaExhaustedError


def test_discover_gemini_models_marks_argon_carbon_neon_paid_only_blocked(tmp_path):
    db = Database(tmp_path / "m.db")
    s = Settings(data_dir=tmp_path, gemini_api_key="AIza_dummy_for_unit_test_000000")
    router = ModelRouter(s, db)

    class _Resp:
        def raise_for_status(self):
            pass

        def json(self):
            return {
                "models": [
                    {"name": "models/gemini-4-hydrogen", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-4-argon", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-4-carbon", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-4-neon", "supportedGenerationMethods": ["generateContent"]},
                    {"name": "models/gemini-unverified-exp", "supportedGenerationMethods": ["generateContent"]},
                ]
            }

    class _Client:
        def get(self, url, headers=None):
            return _Resp()

    disc = router.discover_gemini_models(http_client=_Client())  # type: ignore[arg-type]
    assert disc["ok"] is True
    assert disc["free_eligible"] == ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite"]
    by_id = {m["id"]: m["free_tier_eligibility"] for m in disc["models"]}
    assert by_id["gemini-4-argon"] == "paid_only_blocked"
    assert by_id["gemini-4-carbon"] == "paid_only_blocked"
    assert by_id["gemini-4-neon"] == "paid_only_blocked"
    assert by_id["gemini-unverified-exp"] == "unverified_blocked_under_zero_budget"


@pytest.mark.asyncio
async def test_routing_reason_records_primary_and_fallback_selection(tmp_path):
    db = Database(tmp_path / "r.db")
    s = Settings(
        data_dir=tmp_path,
        free_tier_only=True,
        daily_token_cap=50_000,
        gemini_api_key="AIza_dummy_for_unit_test_000000",
    )

    async def transport(spec, _sys, _usr, _max):
        if spec.id == "gemini-hydrogen":
            raise QuotaExhaustedError("429 simulated")
        return {"text": "fallback ok", "tokens_in": 12, "tokens_out": 8}

    router = ModelRouter(s, db, custom_transport=transport)
    res = await router.complete(
        capability="complex",
        system_prompt="sys",
        user_prompt="Verify routing reason telemetry",
        agent_id="chief-supervisor",
    )
    assert res.ok is True
    assert res.model == "gemini-3.8-flash"
    assert "capability=complex" in res.routing_reason
    assert "selected=gemini-3.8-flash" in res.routing_reason
    assert "fallback=True" in res.routing_reason
    assert "free_tier_only=True" in res.routing_reason


@pytest.mark.asyncio
async def test_cloud_worker_preserves_routing_reason_in_agent_output(tmp_settings, monkeypatch):
    from lexagent.cli import build_runtime
    from lexagent import model_router as mr

    s = tmp_settings.__class__(**{**tmp_settings.__dict__, "gemini_api_key": "AIza_dummy_for_unit_test_000000"})
    rt = build_runtime(s)

    async def fake_http(self, spec, _sys, _usr, _max):
        return {"text": "grounded check", "tokens_in": 10, "tokens_out": 6}

    monkeypatch.setattr(mr.ModelRouter, "_default_http_call", fake_http)
    out = await run_agent_step(rt, "chief-supervisor", "Check routing telemetry", run_id="run_test_rr", use_llm=True)
    assert out["ok"] is True
    assert "selected=gemini-4-hydrogen" in out["routing_reason"]
