"""Offline independent financial gate regression; all provider calls mocked."""
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock
import pytest
import lexagent.cloud_worker as worker
import lexagent.cli as cli


def fresh():
    now = datetime.now(timezone.utc)
    return {"actions": {"allowed_to_dispatch": True, "month_utc": now.strftime("%Y-%m")},
            "gemini": {"date_utc": now.strftime("%Y-%m-%d"), "total_tokens": 0, "calls": 0}}


@pytest.mark.parametrize("mode", ["discover_models", "queued", "test_all_21"])
@pytest.mark.parametrize("case", ["error", "empty", "actions", "tokens", "calls", "missing",
                                   "malformed", "stale_day", "stale_month"])
async def test_gate(tmp_settings, monkeypatch, mode, case):
    router, initialize, bridge = Mock(), Mock(), Mock()
    initialize.return_value = {"router": router}
    monkeypatch.setattr(worker, "build_runtime", initialize)
    b = fresh()
    if case == "error": bridge.get_budget.side_effect = RuntimeError("unavailable")
    elif case == "empty": b = {}
    elif case == "actions": b["actions"]["allowed_to_dispatch"] = False
    elif case == "tokens": b["gemini"]["total_tokens"] = tmp_settings.daily_token_cap
    elif case == "calls": b["gemini"]["calls"] = tmp_settings.daily_request_cap
    elif case == "missing": b["gemini"] = {}
    elif case == "malformed": b["gemini"]["total_tokens"] = "bad"
    elif case == "stale_day": b["gemini"]["date_utc"] = (datetime.now(timezone.utc)-timedelta(days=3)).strftime("%Y-%m-%d")
    elif case == "stale_month": b["actions"]["month_utc"] = "2020-01"
    bridge.get_budget.return_value = b
    result = await worker.execute_cloud_run(run_id="synthetic", mode=mode, settings=tmp_settings, bridge=bridge, pace_seconds=0)
    assert result["ok"] is False and result["status"].startswith("blocked_")
    initialize.assert_not_called()
    router.discover_gemini_models.assert_not_called()
    router.complete.assert_not_called()
    bridge.get_next.assert_not_called()
    bridge.claim.assert_not_called()
    bridge.progress.assert_not_called()


async def test_no_bridge(tmp_settings, monkeypatch):
    monkeypatch.delenv("LEXAGENT_APP_URL", raising=False)
    initialize = Mock()
    monkeypatch.setattr(worker, "build_runtime", initialize)
    s = tmp_settings.__class__(**{**tmp_settings.__dict__, "gemini_api_key": "synthetic-token"})
    out = await worker.execute_cloud_run(mode="discover_models", settings=s)
    assert out["status"] == "blocked_budget_unverified"
    initialize.assert_not_called()


async def test_valid_budget(tmp_settings, monkeypatch):
    router = Mock()
    router.discover_gemini_models.return_value = {"ok": True, "free_eligible": []}
    monkeypatch.setattr(worker, "build_runtime", lambda s: {"router": router})
    bridge = Mock()
    bridge.get_budget.return_value = fresh()
    assert (await worker.execute_cloud_run(mode="discover_models", settings=tmp_settings, bridge=bridge))["ok"]
    router.discover_gemini_models.assert_called_once()


async def test_init_waits(tmp_settings, monkeypatch):
    initialize, bridge = Mock(), Mock()
    monkeypatch.setattr(worker, "build_runtime", initialize)
    bridge.get_budget.side_effect = RuntimeError("unavailable")
    out = await worker.execute_cloud_run(settings=tmp_settings, bridge=bridge)
    assert out["status"] == "blocked_budget_unverified"
    initialize.assert_not_called()


async def test_mid_run(tmp_settings, monkeypatch):
    monkeypatch.setattr(worker, "build_runtime", lambda s: {"router": Mock()})
    steps = []
    async def specialist(rt, aid, *args, **kwargs):
        steps.append(aid)
        return {"agent_id": aid, "ok": True, "model": "none", "response": "synthetic",
                "tokens_in": 0, "tokens_out": 0, "provider": "none",
                "inference_type": "mock", "latency_ms": 0.0}
    monkeypatch.setattr(worker, "run_agent_step", specialist)
    bridge = Mock()
    bridge.get_budget.side_effect = [fresh(), RuntimeError("mid-run")]
    bridge.claim.return_value = {"ok": True, "goal": "synthetic",
        "selected_agents": ["chief-supervisor", "independent-auditor"], "control_mode": "running"}
    bridge.progress.return_value = {"control_mode": "running", "cancel_requested": False}
    out = await worker.execute_cloud_run(run_id="synthetic", settings=tmp_settings, bridge=bridge, pace_seconds=0)
    assert out["status"] == "blocked_budget_unverified"
    assert bridge.get_budget.call_count == 2
    assert steps == ["chief-supervisor"]


def test_cli_discovery_cannot_bypass(tmp_settings, monkeypatch):
    monkeypatch.delenv("LEXAGENT_APP_URL", raising=False)
    monkeypatch.setattr(cli, "load_settings", lambda: tmp_settings)
    initialize = Mock()
    monkeypatch.setattr(cli, "build_runtime", initialize)
    monkeypatch.setattr(worker, "build_runtime", initialize)
    assert cli.main(["discover-models"]) == 1
    initialize.assert_not_called()


@pytest.mark.parametrize("bad", [True, -1, 0.1, None, "0"])
def test_invalid_counters(tmp_settings, bad):
    bridge = Mock()
    bridge.get_budget.return_value = fresh()
    bridge.get_budget.return_value["gemini"]["calls"] = bad
    assert worker.budget_denial(bridge, tmp_settings)["status"] == "blocked_budget_unverified"
