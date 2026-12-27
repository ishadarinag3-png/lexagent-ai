from __future__ import annotations

from lexagent.agents import AGENTS, AGENT_BY_ID, DEPARTMENTS, get_agent
from lexagent.antigravity_adapter import (
    SDK_AVAILABLE,
    build_chief_agent_config,
    build_safety_policies,
    build_subagent_config,
    sdk_capabilities_report,
)
from lexagent.config import Settings


def test_exact_21_agents_hierarchy():
    assert len(AGENTS) == 21
    assert [a.number for a in AGENTS] == list(range(1, 22))
    assert set(a.department for a in AGENTS) == set(DEPARTMENTS)
    chief = get_agent("chief-supervisor")
    assert len(chief.can_delegate_to) == 20
    for sid in chief.can_delegate_to:
        assert sid in AGENT_BY_ID
    for a in AGENTS:
        assert a.system_prompt and len(a.system_prompt) > 40
        assert a.budget.max_model_calls > 0
        assert a.budget.max_total_tokens > 0
        assert "modify_security_policy" in a.denied_tools
        assert "activate_paid_billing" in a.denied_tools
        assert "bypass_captcha" in a.denied_tools
        assert a.memory_namespace


def test_antigravity_sdk_subagent_and_chief_config(tmp_settings: Settings):
    assert SDK_AVAILABLE is True
    rep = sdk_capabilities_report(tmp_settings)
    assert rep["sdk_installed"] is True
    assert rep["total_agents_mapped"] == 21
    assert rep["cloud_automations_free_tier"] is False

    spec = get_agent("judgment-verifier")
    sub = build_subagent_config(spec)
    assert sub.name == "judgment_verifier"
    policies = build_safety_policies(spec)
    assert len(policies) >= 2

    cfg_settings = Settings(
        data_dir=tmp_settings.data_dir,
        target_repo_path=tmp_settings.target_repo_path,
        gemini_api_key="AIza_fake_unit_test_key_00000000000000",
    )
    chief_cfg = build_chief_agent_config(cfg_settings, active_specialist_ids=["sci-research", "judgment-verifier"])
    assert len(chief_cfg.subagents) == 2
    assert chief_cfg.budget_config.max_model_calls == AGENT_BY_ID["chief-supervisor"].budget.max_model_calls
