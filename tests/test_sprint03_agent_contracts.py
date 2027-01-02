"""Sprint 03 P5: deterministic/mock 21-agent contract tests.

Live agents verified: 0/21.  Every handler, proposer and transport in this
file is a local deterministic fixture or an explicitly labelled mock; no
provider, network, credential, merge, deployment or publication is used.
publication_allowed=false throughout (asserted where a surface exposes it).
"""
from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
from pathlib import Path

import pytest

from lexagent.agent_handoffs import (
    MAX_ORDINARY_RECEIPTS,
    RELEVANT_SOURCES,
    make_receipt,
    project_handoff_output,
    receipts_for,
    validate_receipts,
)
from lexagent.agents import AGENT_BY_ID, AGENTS, COMMON_DENIED, DEPARTMENTS, get_agent, list_agents_dict
from lexagent.chief import ChiefSupervisor
from lexagent.config import Settings
from lexagent.db import Database
from lexagent.hybrid_v2.verification_guard_v2 import AgenticLegalCoordinator, select_minimal_agents
from lexagent.legal_rag import HybridLegalRAG, ensure_legal_engine_schema
from lexagent.legal_verifier import AuditInput, IndependentLegalVerifier, LegalMissionRunner, dashboard_snapshot
from lexagent.memory import MemoryStore
from lexagent.model_router import VERIFIED_FREE_GEMINI_MODELS, ModelRouter, SharedBudgetDenied
from lexagent.queue import TaskQueue


def _chief(tmp_path: Path, db: Database, queue: TaskQueue) -> ChiefSupervisor:
    # router/dev/legal/integrations are None: plan/drain paths exercised here
    # must not reach a live model or external tool.
    return ChiefSupervisor(
        Settings(data_dir=tmp_path / "data", free_tier_only=True, gemini_api_key=""),
        db, MemoryStore(db), queue, None, None, None, None,
    )


# --- Contract 1: 21-agent registry completeness ----------------------------

def test_registry_is_exactly_21_complete_unique_agents():
    assert len(AGENTS) == 21
    assert [a.number for a in AGENTS] == list(range(1, 22))
    assert len({a.id for a in AGENTS}) == 21
    assert len({a.memory_namespace for a in AGENTS}) == 21
    assert {a.department for a in AGENTS} == set(DEPARTMENTS)
    for agent in AGENTS:
        assert agent.name and agent.role and agent.system_prompt
        assert agent.allowed_tools and agent.kpis and agent.verification_requirements
        assert agent.model_tier in {"complex", "standard", "fast"}
        assert set(COMMON_DENIED) <= set(agent.denied_tools)
        assert not (set(agent.allowed_tools) & set(agent.denied_tools))
        assert agent.budget.max_model_calls > 0
        assert agent.budget.max_tool_calls > 0
        assert agent.budget.max_total_tokens > 0
        assert agent.budget.timeout_seconds > 0
    listed = list_agents_dict()
    assert len(listed) == 21
    assert {row["id"] for row in listed} == set(AGENT_BY_ID)
    assert all(set(row["budget"]) == {
        "max_model_calls", "max_tool_calls", "max_total_tokens", "timeout_seconds"
    } for row in listed)
    with pytest.raises(KeyError):
        get_agent("synthetic-unknown-agent")


def test_chief_delegation_roster_and_auditor_independence():
    chief = get_agent("chief-supervisor")
    assert set(chief.can_delegate_to) == set(AGENT_BY_ID) - {"chief-supervisor"}
    assert len(chief.can_delegate_to) == 20
    # Only the chief carries a delegation roster in the registry.
    assert all(not a.can_delegate_to for a in AGENTS if a.id != "chief-supervisor")
    auditor = get_agent("independent-auditor")
    assert auditor.number == 21
    assert {"edit_source_files", "push_branch", "publish_judgment"} <= set(auditor.denied_tools)
    # Owner-gated actions are declared, never silently permitted.
    assert {"production_deploy", "merge_to_main", "publish_judgment"} <= set(chief.requires_approval_for)
    assert "activate_paid_billing" in COMMON_DENIED
    assert "read_raw_secrets" in COMMON_DENIED


# --- Contract 2: minimal DAG planning with auditor fan-in ------------------

def test_plan_instruction_minimal_team_and_complete_auditor_fan_in(tmp_path):
    db = Database(tmp_path / "plan.db")
    chief = _chief(tmp_path, db, TaskQueue(db))
    plan = chief.plan_instruction("Verify Supreme Court judgment citation and statute")
    assert plan["selected_agents"][0] == "chief-supervisor"
    assert plan["selected_agents"][-1] == "independent-auditor"
    assert len(plan["selected_agents"]) < 21  # minimal activation, not all hands
    keys = [t["key"] for t in plan["tasks"]]
    assert len(keys) == len(set(keys))
    audit = plan["tasks"][-1]
    assert audit["agent"] == "independent-auditor"
    assert audit["kind"] == "independent_audit"
    assert set(audit["depends_on"]) == set(keys) - {"audit"}
    # Dependencies only ever point backwards (acyclic by construction).
    seen: set[str] = set()
    for task in plan["tasks"]:
        assert set(task["depends_on"]) <= seen
        assert task["agent"] in AGENT_BY_ID
        seen.add(task["key"])


def test_plan_instruction_all_21_only_on_explicit_request(tmp_path):
    db = Database(tmp_path / "plan21.db")
    chief = _chief(tmp_path, db, TaskQueue(db))
    plan = chief.plan_instruction("all 21 full team complete checkup")
    assert set(plan["selected_agents"]) == set(AGENT_BY_ID)
    assert len(plan["tasks"]) == 20  # chief plans; 20 specialists execute
    assert {t["agent"] for t in plan["tasks"]} == set(AGENT_BY_ID) - {"chief-supervisor"}


def test_select_minimal_agents_always_chief_plus_auditor():
    assert set(select_minimal_agents("unrelated synthetic note")) == {
        "chief-supervisor", "independent-auditor", "rag-engineer",
    }
    legal = select_minimal_agents("Supreme Court section saving clause, verify overruled")
    assert {"chief-supervisor", "independent-auditor", "sci-research",
            "statutory-research", "judgment-verifier"} <= set(legal)
    assert len(legal) < 21


# --- Contract 3: delegation / handoff receipt fields -----------------------

def test_admitted_run_writes_delegate_messages_with_exact_fields(tmp_path):
    db = Database(tmp_path / "delegate.db")
    queue = TaskQueue(db)
    plan = {
        "selected_agents": ["chief-supervisor", "qa-testing", "independent-auditor"],
        "tasks": [
            {"key": "qa", "agent": "qa-testing", "title": "Synthetic QA",
             "kind": "fixture", "depends_on": []},
            {"key": "audit", "agent": "independent-auditor", "title": "Synthetic audit",
             "kind": "independent_audit", "depends_on": ["qa"]},
        ],
    }
    assert queue.admit_supervised_run(
        run_id="run_sprint03_delegate", instruction="synthetic fixture",
        initiated_by="owner-synthetic", source="test", plan=plan,
        planning_source="deterministic_only", llm_note="",
        control_stamp=db.get_control_mode()["updated_at"],
    ) is True
    tasks = {t["assigned_agent"]: t for t in queue.list_tasks(parent_id="run_sprint03_delegate")}
    assert tasks["qa-testing"]["input"] == {"kind": "fixture"}
    assert tasks["independent-auditor"]["depends_on"] == [tasks["qa-testing"]["id"]]
    delegates = [m for m in queue.list_messages(limit=20) if m["msg_type"] == "delegate"]
    assert len(delegates) == 2
    for msg in delegates:
        assert msg["from_agent"] == "chief-supervisor"
        assert set(msg["payload"]) == {"title", "kind", "depends_on"}
    audit_msg = next(m for m in delegates if m["to_agent"] == "independent-auditor")
    assert audit_msg["payload"]["depends_on"] == [tasks["qa-testing"]["id"]]


def test_handoff_receipt_fields_digest_and_tamper_rejection():
    output = {"agent_id": "software-architect", "ok": True,
              "inference_type": "mock", "tokens_in": 0, "tokens_out": 0,
              "metrics": {"files_sampled": 3}}
    receipt = make_receipt("run_sprint03_receipt", "qa-testing", output)
    assert set(receipt) == {
        "version", "run_id", "source_agent", "target_agent", "ok",
        "inference_type", "tokens_in", "tokens_out", "metrics", "receipt_id",
    }
    assert receipt["source_agent"] == "software-architect"
    assert receipt["target_agent"] == "qa-testing"
    assert receipt["inference_type"] == "mock"  # labelled mock, never live_llm
    assert len(receipt["receipt_id"]) == 64
    assert validate_receipts("run_sprint03_receipt", "qa-testing", [receipt]) == [receipt]
    tampered = {**receipt, "ok": False}
    with pytest.raises(ValueError):
        validate_receipts("run_sprint03_receipt", "qa-testing", [tampered])
    with pytest.raises(ValueError):  # self-handoff is not evidence sharing
        make_receipt("run_sprint03_receipt", "software-architect", output)
    with pytest.raises(ValueError):  # duplicate source in one batch
        validate_receipts("run_sprint03_receipt", "qa-testing", [receipt, receipt])


def test_handoff_projection_strips_raw_text_and_unknown_metrics():
    projected = project_handoff_output("software-architect", {
        "ok": True, "inference_type": "mock",
        "evidence": {"repo_map": {"files_sampled": 5, "secret_path": "x"},
                     "raw": "synthetic private prompt must not cross agents"},
    })
    assert projected["metrics"] == {"files_sampled": 5}
    assert "synthetic private prompt" not in json.dumps(projected)
    assert "secret_path" not in json.dumps(projected)


# --- Contract 4: specialist evidence sharing is bounded --------------------

def _synthetic_job():
    outputs = [
        {"agent_id": "chief-supervisor", "ok": True, "inference_type": "deterministic_only",
         "tokens_in": 0, "tokens_out": 0, "metrics": {}},
        {"agent_id": "software-architect", "ok": True, "inference_type": "mock",
         "tokens_in": 0, "tokens_out": 0, "metrics": {"files_sampled": 3}},
        {"agent_id": "qa-testing", "ok": False, "inference_type": "error",
         "tokens_in": 0, "tokens_out": 0, "metrics": {}},
    ]
    return {"id": "run_sprint03_share",
            "selected_agents": ["chief-supervisor", "software-architect",
                                "qa-testing", "independent-auditor", "frontend-dev"],
            "completed_keys": [o["agent_id"] for o in outputs],
            "agent_outputs": outputs}


def test_ordinary_agent_sees_bounded_success_only_auditor_sees_all():
    job = _synthetic_job()
    ordinary = receipts_for(job, "frontend-dev")
    assert [r["source_agent"] for r in ordinary] == ["chief-supervisor", "software-architect"]
    assert all(r["ok"] for r in ordinary)  # negative evidence withheld from ordinary agents
    assert len(ordinary) <= MAX_ORDINARY_RECEIPTS
    audit = receipts_for(job, "independent-auditor")
    assert [r["source_agent"] for r in audit] == [
        "chief-supervisor", "software-architect", "qa-testing"]
    assert audit[-1]["ok"] is False  # auditor receives the failure report too
    # Fixed advisory fan-in only: every relevant source is a registered agent,
    # never the agent itself, and the graph has no self-loop to expand scope.
    for target, sources in RELEVANT_SOURCES.items():
        assert target in AGENT_BY_ID
        assert target not in sources
        assert set(sources) <= set(AGENT_BY_ID)


# --- Contract 5: independent auditor criticism -----------------------------

def test_auditor_flags_failed_specialist_instead_of_approving(tmp_path):
    db = Database(tmp_path / "audit.db")
    queue = TaskQueue(db)
    chief = _chief(tmp_path, db, queue)

    async def failing_specialist(task):  # deterministic fixture, labelled mock work
        return {"ok": False, "retryable": False, "error": "synthetic specialist failure"}

    chief.register_custom_handler("fixture_fail", failing_specialist)
    specialist = queue.enqueue(
        goal="synthetic", title="Specialist report", assigned_agent="qa-testing",
        parent_id="run_sprint03_audit", input_data={"kind": "fixture_fail"}, max_retries=0)
    audit = queue.enqueue(
        goal="synthetic", title="Independent audit", assigned_agent="independent-auditor",
        parent_id="run_sprint03_audit", depends_on=[specialist["id"]],
        input_data={"kind": "independent_audit"}, max_retries=0)
    summary = asyncio.run(chief.drain_parent("run_sprint03_audit"))
    assert summary["failed"] == 1 and summary["completed"] == 1
    result = queue.get(audit["id"])["result"]
    assert result["verdict"] == "issues_flagged"  # criticism, not rubber-stamp
    assert result["failed_siblings"] == ["Specialist report"]
    handoffs = [m for m in queue.list_messages(task_id=audit["id"]) if m["msg_type"] == "handoff"]
    assert len(handoffs) == 1
    payload = handoffs[0]["payload"]
    assert payload["source_agent"] == "qa-testing"
    assert payload["target_agent"] == "independent-auditor"
    assert payload["status"] == "failed" and payload["result_ok"] is False
    assert len(payload["result_sha256"]) == 64
    reviews = [m for m in queue.list_messages(task_id=audit["id"]) if m["msg_type"] == "review_result"]
    assert reviews and reviews[0]["payload"]["verdict"] == "issues_flagged"


def test_stage2_auditor_input_is_structurally_blind_to_stage1():
    fields = {f.name for f in dataclasses.fields(AuditInput)}
    assert fields == {"claim_text", "category", "jurisdiction", "as_of_date", "punjabi_text"}
    assert not (fields & {"verdict", "rationale", "evidence", "cited_chunk_ids", "stage1"})


# --- Contract 6: bounded correction / retry, then abstain ------------------

def test_coordinator_correction_rounds_are_clamped_and_abstain():
    calls: list[tuple[str, int]] = []

    def retrieve(query, round_num):  # deterministic fixture: never any evidence
        calls.append((query, round_num))
        return []

    out = AgenticLegalCoordinator(max_retries=99).run(
        original_claim="Unsupported synthetic proposition about quantum land records.",
        retrieve_fn=retrieve,
        rewrite_fn=lambda _orig, n, _status: f"synthetic rewrite {n}",
    )
    assert out["rounds_used"] == 4  # clamped: initial + max 3 retries, never unbounded
    assert [round_num for _q, round_num in calls] == [0, 1, 2, 3]
    assert out["verdict"]["overall_status"] == "abstained_insufficient_evidence"
    # Original claim is immutable across rewrites.
    assert out["original_claim_sha256"] == hashlib.sha256(
        out["original_claim"].encode("utf-8")).hexdigest()
    assert all(h["original_claim_sha256"] == out["original_claim_sha256"]
               for h in out["handoffs"])
    assert out["handoffs"][-1]["msg_type"] == "final_audit"
    assert out["handoffs"][-1]["from_agent"] == "independent-auditor"
    assert AgenticLegalCoordinator(max_retries=-5).max_retries == 0


def test_queue_retry_budget_exhausts_to_failed_not_infinite(tmp_path):
    db = Database(tmp_path / "retry.db")
    queue = TaskQueue(db)
    chief = _chief(tmp_path, db, queue)
    attempts = {"n": 0}

    async def always_fails(task):  # deterministic fixture
        attempts["n"] += 1
        return {"ok": False, "error": "synthetic retryable failure"}

    chief.register_custom_handler("fixture_retry", always_fails)
    task = queue.enqueue(
        goal="synthetic", title="Retry fixture", assigned_agent="qa-testing",
        parent_id="run_sprint03_retry", input_data={"kind": "fixture_retry"}, max_retries=1)
    summary = asyncio.run(chief.drain_parent("run_sprint03_retry", max_waves=10))
    assert attempts["n"] == 2  # initial attempt + exactly one bounded retry
    assert queue.get(task["id"])["status"] == "failed"
    assert summary["failed"] == 1 and summary["pending"] == 0


# --- Contract 7: persistent checkpoints survive restart --------------------

def test_queue_checkpoint_and_control_mode_survive_reopen(tmp_path):
    path = tmp_path / "checkpoint.db"
    db = Database(path)
    queue = TaskQueue(db)
    task = queue.enqueue(
        goal="synthetic", title="Checkpoint fixture", assigned_agent="qa-testing",
        parent_id="run_sprint03_checkpoint", input_data={"kind": "fixture"}, max_retries=1)
    queue.save_checkpoint(task["id"], {"cursor": "cp-7", "stage": "synthetic"})
    db.set_control_mode("emergency_stop", "owner-synthetic", "sprint03 fixture")

    reopened_db = Database(path)  # simulated process restart, same SQLite file
    reopened = TaskQueue(reopened_db)
    assert reopened_db.get_control_mode()["mode"] == "emergency_stop"
    assert reopened.get(task["id"])["checkpoint"] == {"cursor": "cp-7", "stage": "synthetic"}
    assert reopened.ready_tasks(parent_id="run_sprint03_checkpoint") == []
    reopened_db.set_control_mode("running", "owner-synthetic", "resume fixture")
    assert [t["id"] for t in reopened.ready_tasks(
        parent_id="run_sprint03_checkpoint")] == [task["id"]]


def test_legal_mission_checkpoint_resumes_after_reopen(tmp_path):
    path = tmp_path / "mission.db"
    db = Database(path)
    ensure_legal_engine_schema(db)
    runner = LegalMissionRunner(db, IndependentLegalVerifier(HybridLegalRAG(db), db))
    mission = runner.create_mission("synthetic sprint03", [
        {"claim_text": "Unsupported synthetic claim one."},
        {"claim_text": "Unsupported synthetic claim two."},
    ])
    first = runner.run_steps(mission["id"], max_steps=1)
    assert first["next_index"] == 1 and first["status"] == "running"

    db2 = Database(path)  # restart: new objects, same durable checkpoint
    runner2 = LegalMissionRunner(db2, IndependentLegalVerifier(HybridLegalRAG(db2), db2))
    done = runner2.run_steps(mission["id"])
    assert done["status"] == "completed" and done["next_index"] == 2
    assert [r["index"] for r in done["checkpoint"]["results"]] == [0, 1]
    assert all(r["inference_type"] == "deterministic_only"
               for r in done["checkpoint"]["results"])
    assert dashboard_snapshot(db2)["publication_allowed"] is False


def test_shared_memory_versions_and_provenance_survive_reopen(tmp_path):
    path = tmp_path / "memory.db"
    memory = MemoryStore(Database(path))
    memory.write("shared/executive", "sprint03", "first synthetic evidence",
                 provenance="chief-supervisor", source_ref="run_sprint03")
    memory.write("shared/executive", "sprint03", "second synthetic evidence",
                 provenance="independent-auditor", source_ref="run_sprint03",
                 verified_by="independent-auditor")
    reopened = MemoryStore(Database(path))
    latest = reopened.get_latest("shared/executive", "sprint03")
    assert latest["content"] == "second synthetic evidence"
    assert latest["version"] == 2 and latest["provenance"] == "independent-auditor"
    assert [(h["version"], h["stale"]) for h in reopened.history(
        "shared/executive", "sprint03")] == [(2, 0), (1, 1)]


# --- Contract 8: emergency stop --------------------------------------------

def test_emergency_stop_blocks_chief_queue_and_claim(tmp_path):
    db = Database(tmp_path / "stop.db")
    queue = TaskQueue(db)
    chief = _chief(tmp_path, db, queue)
    task = queue.enqueue(
        goal="synthetic", title="Stop fixture", assigned_agent="qa-testing",
        parent_id="run_sprint03_stop", input_data={"kind": "fixture"})
    db.set_control_mode("emergency_stop", "owner-synthetic", "sprint03 fixture")
    assert queue.ready_tasks(parent_id="run_sprint03_stop") == []
    assert queue.claim_lease(task["id"], "qa-testing") is False
    result = asyncio.run(chief.execute_instruction("Check security audit"))
    assert result["ok"] is False and result["status"] == "emergency_stop"
    with pytest.raises(ValueError):
        db.set_control_mode("synthetic_invalid_mode", "owner-synthetic")


# --- Contract 9: approval gate, exactly once -------------------------------

def test_approval_gate_blocks_until_owner_decides_exactly_once(tmp_path):
    db = Database(tmp_path / "approval.db")
    queue = TaskQueue(db)
    plan = {
        "selected_agents": ["chief-supervisor", "devops-deployment", "independent-auditor"],
        "tasks": [
            {"key": "devops", "agent": "devops-deployment", "title": "Synthetic deploy gate",
             "kind": "fixture", "depends_on": [], "requires_approval": True,
             "approval_reason": "synthetic owner gate"},
            {"key": "audit", "agent": "independent-auditor", "title": "Synthetic audit",
             "kind": "independent_audit", "depends_on": ["devops"]},
        ],
    }
    assert queue.admit_supervised_run(
        run_id="run_sprint03_approval", instruction="synthetic fixture",
        initiated_by="owner-synthetic", source="test", plan=plan,
        planning_source="deterministic_only", llm_note="",
        control_stamp=db.get_control_mode()["updated_at"],
    ) is True
    gated = next(t for t in queue.list_tasks(parent_id="run_sprint03_approval")
                 if t["assigned_agent"] == "devops-deployment")
    assert gated["status"] == "awaiting_approval" and gated["approval_status"] == "pending"
    assert queue.ready_tasks(parent_id="run_sprint03_approval") == []
    assert queue.claim_lease(gated["id"], "devops-deployment") is False
    pending = queue.list_approvals(status="pending")
    assert len(pending) == 1 and pending[0]["task_id"] == gated["id"]
    decided = queue.decide_approval(pending[0]["id"], "approved", "owner-synthetic")
    assert decided["status"] == "approved"
    assert queue.get(gated["id"])["status"] == "queued"
    assert [t["id"] for t in queue.ready_tasks(
        parent_id="run_sprint03_approval")] == [gated["id"]]
    with pytest.raises(ValueError):  # replay / re-decision rejected
        queue.decide_approval(pending[0]["id"], "approved", "owner-synthetic")


# --- Contract 10: model router ₹0 fail-closed, no live call ----------------

def test_router_without_credential_is_unconfigured_and_never_live(tmp_path):
    db = Database(tmp_path / "router.db")
    settings = Settings(data_dir=tmp_path / "data", free_tier_only=True,
                        monthly_budget_inr=0.0, gemini_api_key="")
    router = ModelRouter(settings, db)
    status = {p["id"]: p for p in router.list_status()["providers"]}
    for provider_id in ("gemini-hydrogen", "gemini-flash", "gemini-flash-lite"):
        assert status[provider_id]["configured"] is False
        assert status[provider_id]["status"] == "not_configured"
    assert status["gemini-neon-paid"]["tier"] == "paid_blocked"
    assert status["gemini-neon-paid"]["status"] == "blocked_by_zero_budget"
    assert status["openai-compat"]["tier"] == "unverified"
    assert status["muse-ai"]["tier"] == "unverified"
    assert router._select_candidates("complex") == []
    result = asyncio.run(router.complete(
        capability="complex", system_prompt="synthetic", user_prompt="synthetic",
        agent_id="chief-supervisor"))
    assert result.ok is False
    assert result.inference_type == "unconfigured"  # not live_llm: 0 live calls
    assert result.estimated_cost_inr == 0.0 and result.attempts == []
    # The code's free-tier model list is an assertion in code, not evidence
    # that any particular Google project is billing-free (see readiness doc).
    assert "gemini-4-neon" not in VERIFIED_FREE_GEMINI_MODELS


def test_router_paid_and_unverified_providers_never_candidates(tmp_path):
    db = Database(tmp_path / "router2.db")
    # Synthetic non-real key string only to flip is_configured(); no call is made.
    settings = Settings(data_dir=tmp_path / "data", free_tier_only=True,
                        gemini_api_key="synthetic-not-a-real-key")
    router = ModelRouter(settings, db)
    candidate_ids = [p.id for p in router._select_candidates("complex")]
    assert candidate_ids  # free-tier-labelled Gemini entries only
    assert "gemini-neon-paid" not in candidate_ids
    assert "deepseek" not in candidate_ids
    assert "openai-compat" not in candidate_ids
    assert "muse-ai" not in candidate_ids
    assert all(p.cost_per_1k_inr == 0.0 for p in router._select_candidates("complex"))


def test_real_http_path_requires_injected_shared_budget_reserve(tmp_path):
    """A credential alone is not budget authority: without the injected
    shared_reserve callback the real HTTP transport refuses before any
    network attempt (conftest also blocks external sockets)."""
    db = Database(tmp_path / "router3.db")
    settings = Settings(data_dir=tmp_path / "data", free_tier_only=True,
                        gemini_api_key="synthetic-not-a-real-key")
    router = ModelRouter(settings, db)
    assert router.shared_reserve is None
    spec = next(p for p in router.providers if p.id == "gemini-flash")
    with pytest.raises(SharedBudgetDenied):
        asyncio.run(router._default_http_call(spec, "synthetic", "synthetic", 16))
    # Model discovery likewise refuses without key / shared reserve.
    no_key = ModelRouter(Settings(data_dir=tmp_path / "data", gemini_api_key=""), db)
    assert no_key.discover_gemini_models()["ok"] is False
    assert router.discover_gemini_models()["error"] == "Shared budget not authorized."
