"""Sprint A02 security regression tests: approval-intent mapping, queue gates,
readiness auth, worker expiry, persistent cooldowns, and isolated smoke-script guards.

Strictly deterministic/mocked (₹0, zero live API calls, sockets blocked by conftest).
"""

from __future__ import annotations

import dataclasses
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from lexagent.agents import AGENT_BY_ID
from lexagent.api import create_app
from lexagent.chief import (
    ACTION_APPROVAL_MAP,
    ChiefSupervisor,
    _APPROVAL_INTENTS,
    _validate_approval_intents,
)
from lexagent.cli import build_runtime
from lexagent.cloud_worker import execute_cloud_run
from lexagent.config import Settings
from lexagent.db import Database
from lexagent.model_router import ModelRouter, QuotaExhaustedError
from lexagent.queue import TaskQueue

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_script(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / "scripts" / filename)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_all_21_agents_registry_actions_mapped_in_chief_and_intents():
    assert len(AGENT_BY_ID) == 21
    registry_actions = {
        action
        for spec in AGENT_BY_ID.values()
        for action in spec.requires_approval_for
    }
    intent_actions = {action for action, _agent, _pats in _APPROVAL_INTENTS}
    assert registry_actions == set(ACTION_APPROVAL_MAP.keys())
    assert registry_actions == intent_actions
    report = ChiefSupervisor.approval_policy_report()
    assert set(report["intent_actions"].keys()) == registry_actions
    for action, agent_id, _pats in _APPROVAL_INTENTS:
        assert action in AGENT_BY_ID[agent_id].requires_approval_for


@pytest.mark.parametrize(
    ("instruction", "expected_agent", "expected_action"),
    [
        ("deploy the website to production", "devops-deployment", "production_deploy"),
        ("merge the PR to main", "devops-deployment", "merge_to_main"),
        ("publish the judgment", "judgment-verifier", "publish_judgment"),
        ("rotate the API key", "cybersecurity", "credential_change"),
        ("enable paid billing", "resource-cost-manager", "financial_commitment"),
        ("drop table users", "database-engineer", "destructive_operation"),
        ("deploy firestore rules", "database-engineer", "firestore_rules_deploy"),
        ("grant IAM role to worker", "cybersecurity", "permission_change"),
        ("add new dependency requests", "software-architect", "dependency_addition"),
        ("migrate the database schema", "database-engineer", "sensitive_db_write"),
        ("rewrite the backend architecture", "software-architect", "major_refactor"),
        ("change the brand palette", "ui-ux-designer", "brand_palette_change"),
    ],
)
def test_intent_stamping_covers_all_12_registry_actions(
    tmp_path: Path, instruction: str, expected_agent: str, expected_action: str
):
    rt = build_runtime(Settings(data_dir=tmp_path, allow_preview=False))
    plan = rt["chief"].plan_instruction(instruction)
    tasks = plan["tasks"]
    # Auditor is always last, depends on every upstream task, and is never stamped.
    audit = tasks[-1]
    assert audit["agent"] == "independent-auditor"
    assert not audit.get("requires_approval")
    assert set(audit["depends_on"]) == {t["key"] for t in tasks[:-1]}

    target_tasks = [t for t in tasks if t["agent"] == expected_agent]
    assert len(target_tasks) == 1
    assert target_tasks[0].get("requires_approval") is True
    assert expected_action in target_tasks[0].get("approval_reason", "")
    assert expected_agent in plan["selected_agents"]

    # Admitted run places the gated task in awaiting_approval with 1 pending approval row.
    q: TaskQueue = rt["queue"]
    stamp = rt["db"].query_one("SELECT updated_at FROM system_control WHERE id=1")["updated_at"]
    admitted = q.admit_supervised_run(
        run_id=f"run_{expected_action}",
        instruction=instruction,
        initiated_by="owner",
        source="test",
        plan=plan,
        planning_source="rule_based",
        llm_note="deterministic test",
        control_stamp=stamp,
    )
    assert admitted is True
    approvals = q.list_approvals(status="pending")
    gated_ids = {t["id"] for t in q.list_tasks(parent_id=f"run_{expected_action}") if t["requires_approval"]}
    assert {a["task_id"] for a in approvals} == gated_ids
    for gid in gated_ids:
        assert q.get(gid)["status"] == "awaiting_approval"
        assert q.claim_lease(gid, q.get(gid)["assigned_agent"]) is False


@pytest.mark.parametrize(
    "instruction",
    [
        "check deployment status / CI health",
        "audit ₹0 budget and quota ledger",
        "check billing status",
        "verify staged judgments",
        "check security audit",
        "do not deploy, only report",
        "never publish judgments without approval",
        "do not merge the PR",
        "without rotating credentials",
        "do not enable paid billing",
        "do not delete records from database",
    ],
)
def test_readonly_and_negated_instructions_are_not_stamped(tmp_path: Path, instruction: str):
    rt = build_runtime(Settings(data_dir=tmp_path, allow_preview=False))
    plan = rt["chief"].plan_instruction(instruction)
    assert all(not t.get("requires_approval") for t in plan["tasks"])


def test_mixed_clause_multi_intent_and_registry_supremacy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    rt = build_runtime(Settings(data_dir=tmp_path, allow_preview=False))

    # Mixed clause: negated merge must NOT stamp merge_to_main, affirmative deploy MUST stamp production_deploy.
    mixed = rt["chief"].plan_instruction("do not merge, deploy to production now")
    devops_mixed = [t for t in mixed["tasks"] if t["agent"] == "devops-deployment"]
    assert len(devops_mixed) == 1
    assert devops_mixed[0]["requires_approval"] is True
    assert "production_deploy" in devops_mixed[0]["approval_reason"]
    assert "merge_to_main" not in devops_mixed[0]["approval_reason"]

    # Multiple intents for the same agent stay on one task and record both actions.
    both = rt["chief"].plan_instruction("deploy to production and merge to main")
    devops_both = [t for t in both["tasks"] if t["agent"] == "devops-deployment"]
    assert len(devops_both) == 1
    assert "production_deploy" in devops_both[0]["approval_reason"]
    assert "merge_to_main" in devops_both[0]["approval_reason"]

    # Registry supremacy: removing production_deploy from devops-deployment spec stops stamping.
    orig_spec = AGENT_BY_ID["devops-deployment"]
    stripped = dataclasses.replace(
        orig_spec,
        requires_approval_for=tuple(a for a in orig_spec.requires_approval_for if a != "production_deploy"),
    )
    monkeypatch.setitem(AGENT_BY_ID, "devops-deployment", stripped)
    sup = rt["chief"].plan_instruction("deploy the website to production")
    assert all(not t.get("requires_approval") for t in sup["tasks"])
    with pytest.raises(RuntimeError, match="drifted from AGENT_BY_ID"):
        _validate_approval_intents()


def test_multi_gate_isolation_emergency_stop_and_enqueue_parity(tmp_path: Path):
    rt = build_runtime(Settings(data_dir=tmp_path, allow_preview=False))
    q: TaskQueue = rt["queue"]
    db: Database = rt["db"]

    plan = rt["chief"].plan_instruction("deploy to production and publish the judgment")
    stamp = db.query_one("SELECT updated_at FROM system_control WHERE id=1")["updated_at"]
    assert q.admit_supervised_run(
        run_id="run_multi_gate",
        instruction="deploy to production and publish the judgment",
        initiated_by="owner",
        source="test",
        plan=plan,
        planning_source="rule_based",
        llm_note="test",
        control_stamp=stamp,
    )
    approvals = q.list_approvals(status="pending")
    by_agent = {q.get(a["task_id"])["assigned_agent"]: a for a in approvals}
    assert {"devops-deployment", "judgment-verifier"}.issubset(by_agent.keys())

    # Approving devops-deployment does NOT unblock judgment-verifier.
    q.decide_approval(by_agent["devops-deployment"]["id"], "approved", "owner", "OK deploy")
    assert q.get(by_agent["judgment-verifier"]["task_id"])["status"] == "awaiting_approval"
    assert q.get(by_agent["devops-deployment"]["task_id"])["status"] == "queued"

    # Replay rejected.
    with pytest.raises(ValueError, match="replay rejected"):
        q.decide_approval(by_agent["devops-deployment"]["id"], "rejected", "owner", "replay")

    # Emergency stop still blocks the already-approved task.
    db.set_control_mode("emergency_stop", "owner", "stop drill")
    assert q.ready_tasks() == []
    assert q.claim_lease(by_agent["devops-deployment"]["task_id"], "devops-deployment") is False

    # Direct enqueue parity: requires_approval=False creates zero approval rows;
    # requires_approval=True creates 1 row atomically and respects idempotency_key.
    db.set_control_mode("running", "owner", "resume")
    plain = q.enqueue(goal="audit", title="Plain check", assigned_agent="website-monitor", requires_approval=False)
    assert plain["status"] == "queued"
    assert all(a["task_id"] != plain["id"] for a in q.list_approvals())

    g1 = q.enqueue(
        goal="publish", title="Gated", assigned_agent="judgment-verifier",
        idempotency_key="idem-a02-1", requires_approval=True,
    )
    g2 = q.enqueue(
        goal="publish", title="Gated", assigned_agent="judgment-verifier",
        idempotency_key="idem-a02-1", requires_approval=True,
    )
    assert g1["id"] == g2["id"]
    assert len([a for a in q.list_approvals(status="pending") if a["task_id"] == g1["id"]]) == 1


@pytest.mark.asyncio
async def test_cooldown_persistence_worker_expiry_and_readiness_intent_actions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db = Database(tmp_path / "cd.db")
    s_mock = Settings(data_dir=tmp_path, execution_mode="mock", free_tier_only=True, gemini_api_key="AIza_fake_a02_0000")

    async def rl(_spec, _sys, _usr, _max):
        raise QuotaExhaustedError("429", retry_after_seconds=90.0)

    await ModelRouter(s_mock, db, custom_transport=rl).complete(
        capability="fast", system_prompt="s", user_prompt="u", agent_id="website-monitor"
    )
    assert ModelRouter(s_mock, db).get_cooldowns().get("gemini-flash-lite", 0) > 0

    monkeypatch.setenv("LEXAGENT_APP_URL", "https://lexagent-ai-example.run.app")
    monkeypatch.setenv("LEXAGENT_WORKER_TOKEN", "fake-worker-a02")
    monkeypatch.setenv("LEXAGENT_WORKER_TOKEN_EXPIRES_AT", (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat())
    exp = await execute_cloud_run(mode="queued", settings=s_mock)
    assert exp["ok"] is False and exp["status"] == "blocked_worker_token_expired"

    owner_tok = "owner-a02-secret-never-leak-12345"
    monkeypatch.setenv("LEXAGENT_DATA_DIR", str(tmp_path / "api_a02"))
    monkeypatch.setenv("LEXAGENT_OWNER_TOKEN", owner_tok)
    monkeypatch.setenv("LEXAGENT_ALLOW_PREVIEW", "false")
    monkeypatch.setenv("LEXAGENT_FREE_TIER_ONLY", "true")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    app = create_app()
    client = TestClient(app)
    assert client.get("/api/control-centre/readiness").status_code == 401
    resp = client.get("/api/control-centre/readiness", headers={"Authorization": f"Bearer {owner_tok}"})
    assert resp.status_code == 200
    assert owner_tok not in resp.text
    body = resp.json()
    assert body["execution_honesty"]["live_llm_verified_agents_count"] == 0
    assert body["execution_honesty"]["publication_allowed"] is False
    assert len(body["approvals"]["policy"]["intent_actions"]) == 12


def test_isolated_smoke_script_and_workflow_guards():
    smoke_mod = _load_script("isolated_smoke_mod", "isolated-gemini-smoke.py")
    assert smoke_mod.BODY == {
        "contents": [{"parts": [{"text": "Reply with exactly OK."}]}],
        "generationConfig": {"maxOutputTokens": 16, "temperature": 0},
    }
    assert smoke_mod.URL.endswith("/v1beta/models/gemini-3.5-flash-lite:generateContent")

    base_env = {
        "LEXAGENT_SMOKE_READY": "true",
        "LEXAGENT_SMOKE_MODEL": "gemini-3.5-flash-lite",
        "LEXAGENT_CONFIRMED_FREE_PROJECT_NUMBER": "287835767854",
        "LEXAGENT_FREE_TIER_ONLY": "true",
        "GEMINI_API_KEY": "AIza_fake_smoke_key_0000",
    }

    def ok_req(url: str, params: Any):
        if "lookupKey" in url:
            return {
                "parent": "projects/287835767854/locations/global",
                "name": "projects/287835767854/locations/global/keys/k123",
            }
        if "billingInfo" in url:
            return {"billingEnabled": False, "billingAccountName": ""}
        raise AssertionError(f"unexpected url: {url}")

    calls: list[tuple[str, dict[str, Any]]] = []

    def ok_gen(url: str, _key: str, body: dict[str, Any]):
        calls.append((url, body))
        return {"candidates": [{"content": {"parts": [{"text": "OK"}]}}]}

    assert smoke_mod.smoke(base_env, ok_req, ok_gen) is True
    assert len(calls) == 1
    assert calls[0][1]["generationConfig"] == {"maxOutputTokens": 16, "temperature": 0}

    # Thought-only "OK" must NOT pass.
    assert smoke_mod.smoke(
        base_env, ok_req, lambda *_a: {"candidates": [{"content": {"parts": [{"text": "OK", "thought": True}]}}]}
    ) is False

    # Every unsafe env or billing mutation must abort with 0 generate calls.
    bad_cases = [
        ({**base_env, "LEXAGENT_SMOKE_READY": "false"}, ok_req),
        ({**base_env, "LEXAGENT_SMOKE_MODEL": "gemini-4-helium"}, ok_req),
        ({**base_env, "GOOGLE_API_KEY": "leak"}, ok_req),
        ({**base_env, "GOOGLE_GENAI_USE_VERTEXAI": "true"}, ok_req),
        ({**base_env, "GOOGLE_GEMINI_BASE_URL": "https://evil.example"}, ok_req),
        (base_env, lambda u, p: {"billingEnabled": True, "billingAccountName": ""} if "billingInfo" in u else ok_req(u, p)),
        (base_env, lambda u, p: {"billingEnabled": False, "billingAccountName": "billingAccounts/X"} if "billingInfo" in u else ok_req(u, p)),
        (base_env, lambda u, p: {"parent": "projects/999999/locations/global", "name": "projects/999999/locations/global/keys/k"} if "lookupKey" in u else ok_req(u, p)),
    ]
    for env_case, req_case in bad_cases:
        gen_calls = 0

        def never_gen(*_a):
            nonlocal gen_calls
            gen_calls += 1
            return {}

        with pytest.raises(RuntimeError):
            smoke_mod.smoke(env_case, req_case, never_gen)
        assert gen_calls == 0

    wf = (REPO_ROOT / ".github" / "workflows" / "chief-cloud-agent.yml").read_text(encoding="utf-8")
    assert "GEMINI_API_KEY: ${{ secrets.LEXAGENT_SMOKE_GEMINI_API_KEY }}" in wf
    assert "environment: lexagent-isolated-smoke" in wf
    assert 'LEXAGENT_FREE_TIER_ONLY: "true"' in wf
    assert "refs/heads/review/controlled-civil-activation-20270101" in wf
