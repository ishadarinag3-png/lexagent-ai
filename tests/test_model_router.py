from __future__ import annotations

import pytest

from lexagent.config import Settings
from lexagent.model_router import ModelRouter, QuotaExhaustedError


@pytest.mark.asyncio
async def test_router_fallback_on_429_and_zero_budget_enforcement(tmp_path, tmp_db):
    s = Settings(
        data_dir=tmp_path / "data",
        free_tier_only=True,
        daily_token_cap=10_000,
        gemini_api_key="AIza_test_key_0000000000000000000",
        openai_compat_api_key="sk_test_000000000000000000000",
        openai_compat_base_url="https://example.free/v1",
        openai_compat_model="open-free-model",
        openai_compat_free_verified=True,  # owner explicitly verified this endpoint is free
        deepseek_api_key="sk_ds_000000000000000000000000",
    )

    called = []

    async def fake_transport(spec, _sys, _usr, _max):
        called.append(spec.id)
        if spec.id.startswith("gemini-"):
            raise QuotaExhaustedError("429 rate limit")
        return {"text": "fallback ok", "tokens_in": 20, "tokens_out": 15}

    router = ModelRouter(s, tmp_db, custom_transport=fake_transport)
    status = router.list_status()
    ds = next(p for p in status["providers"] if p["id"] == "deepseek")
    assert ds["status"] == "blocked_by_zero_budget"
    neon = next(p for p in status["providers"] if p["id"] == "gemini-neon-paid")
    assert neon["status"] == "blocked_by_zero_budget"

    res = await router.complete(capability="complex", system_prompt="sys", user_prompt="usr", agent_id="chief-supervisor")
    assert res.ok is True
    assert res.provider == "openai-compat"
    assert res.estimated_cost_inr == 0.0
    assert called == ["gemini-hydrogen", "gemini-flash", "gemini-flash-lite", "openai-compat"]

    # Verify daily token cap pauses execution cleanly.
    s_cap = Settings(data_dir=tmp_path / "data", free_tier_only=True, daily_token_cap=10, gemini_api_key="AIza_x")
    router_cap = ModelRouter(s_cap, tmp_db, custom_transport=fake_transport)
    capped = await router_cap.complete(capability="complex", system_prompt="sys", user_prompt="usr", agent_id="chief-supervisor")
    assert capped.ok is False
    assert "cap reached" in capped.error.lower()
