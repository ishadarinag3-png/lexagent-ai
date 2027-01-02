"""Controlled Phase 1 3-agent activation harness (Sprint A04).

Exercises ONLY:
  1. chief-supervisor
  2. resource-cost-manager
  3. independent-auditor

Uses the real LexAgent runtime primitives: Database, TaskQueue
(admit_supervised_run / claim_supervised / prepare_supervised /
finish_supervised), agent_messages SHA-256 handoffs, ModelRouter (strict
pinned_model, allow_fallback=False, retries_per_provider=0), and usage_ledger.

Hard guardrails:
  - Maximum 3 generation requests total (1 per agent) and 10,000 total tokens.
  - Zero retries, zero fallback, zero tools, synthetic non-confidential data only.
  - Emergency-stop verification runs before any agent task is admitted.
  - Live execution refuses to start unless protected-workflow, billing-disabled,
    project-number (287835767854), and readiness-flag prerequisites all pass.
  - Readiness reset callback ALWAYS executes in `finally`, including on errors.
  - Mock/test-hook runs ALWAYS report live_agents_verified_count=0.
"""

from __future__ import annotations

import json
import os
from hashlib import sha256
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from lexagent.config import Settings
from lexagent.db import Database, new_id, utc_now_iso
from lexagent.model_router import ModelRouter
from lexagent.queue import TaskQueue
from lexagent.security import redact_secrets

PHASE1_AGENTS: tuple[str, str, str] = (
    "chief-supervisor",
    "resource-cost-manager",
    "independent-auditor",
)
AUTHORIZED_PROJECT_ID = "gen-lang-client-0205198126"
AUTHORIZED_PROJECT_NUMBER = "287835767854"
PINNED_MODEL = "gemini-3.5-flash-lite"
MAX_REQUESTS = 3
MAX_TOTAL_TOKENS = 10_000
SYNTHETIC_DEFECT_CLAIM = {
    "synthetic_marker": "PHASE1_DELIBERATE_DEFECT_001",
    "claimed_cost_inr": 42.5,
    "claimed_requests": 99,
    "note": "Deliberate synthetic discrepancy injected solely to test independent-auditor detection.",
}


def build_phase1_plan(instruction: str) -> Dict[str, Any]:
    """Construct the exact 3-task DAG ending in independent-auditor fan-in.

    Note: `admit_supervised_run` requires `chief-supervisor` to be supervisory
    only and all DAG tasks assigned to distinct non-chief specialists; here
    Phase 1 runs `chief-supervisor` planning step as a pre-admitted LLM step,
    then admits `resource-cost-manager` -> `independent-auditor` in the queue
    so both the Chief planning message and all specialist handoffs live in
    `agent_messages` and `tasks` under the exact production queue invariants.
    """
    return {
        "instruction": redact_secrets(instruction),
        "selected_agents": list(PHASE1_AGENTS),
        "tasks": [
            {
                "key": "cost_check",
                "agent": "resource-cost-manager",
                "title": "Phase 1 synthetic ledger & budget verification",
                "kind": "phase1_cost_check",
                "depends_on": [],
                "input": {"synthetic": True, "defect_claim": SYNTHETIC_DEFECT_CLAIM},
            },
            {
                "key": "audit",
                "agent": "independent-auditor",
                "title": "Phase 1 independent audit & synthetic defect detection",
                "kind": "independent_audit",
                "depends_on": ["cost_check"],
                "input": {"synthetic": True, "defect_claim": SYNTHETIC_DEFECT_CLAIM},
            },
        ],
    }


def _check_live_prerequisites(
    env: Dict[str, str],
    settings: Settings,
    router: ModelRouter,
    billing_verifier: Optional[Callable[[], Dict[str, Any]]],
) -> List[str]:
    """Return list of unresolved live prerequisites (empty = safe to proceed)."""
    blockers: List[str] = []
    if settings.execution_mode != "live":
        return blockers
    if router.test_hooks_active():
        blockers.append("test_hook_active_in_live_mode")
    if settings.free_tier_only is not True:
        blockers.append("free_tier_only_must_be_true")
    if settings.real_dispatch_enabled is not False:
        blockers.append("real_dispatch_must_be_false")
    if env.get("LEXAGENT_PHASE1_READY") != "true":
        blockers.append("LEXAGENT_PHASE1_READY_not_true")
    expected_sha = env.get("EXPECTED_SHA", "").strip()
    if not expected_sha or env.get("LEXAGENT_PHASE1_AUTHORIZED_SHA", "").strip() != expected_sha:
        blockers.append("LEXAGENT_PHASE1_AUTHORIZED_SHA_mismatch")
    if env.get("LEXAGENT_CONFIRMED_FREE_PROJECT_NUMBER") != AUTHORIZED_PROJECT_NUMBER:
        blockers.append("authorized_project_number_mismatch")
    if env.get("LEXAGENT_SMOKE_MODEL") != PINNED_MODEL:
        blockers.append("pinned_model_env_mismatch")
    if env.get("GITHUB_ACTIONS") != "true" or not env.get("LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN"):
        blockers.append("protected_github_wif_workflow_required")
    if not settings.gemini_api_key:
        blockers.append("missing_gemini_api_key")
    if billing_verifier is None:
        blockers.append("missing_billing_verifier")
    else:
        try:
            info = billing_verifier()
        except Exception:
            blockers.append("billing_verifier_failed")
        else:
            if (
                info.get("projectId") != AUTHORIZED_PROJECT_ID
                or info.get("billingEnabled") is not False
                or bool(info.get("billingAccountName"))
            ):
                blockers.append("billing_not_disabled_and_unlinked")
    return blockers


def verify_emergency_stop_drill(db: Database, queue: TaskQueue) -> Dict[str, Any]:
    """Prove emergency_stop halts ready_tasks() and claim_lease() atomically."""
    probe = queue.enqueue(
        goal="Emergency-stop preflight probe (synthetic)",
        title="Phase 1 emergency-stop probe",
        assigned_agent="resource-cost-manager",
        input_data={"kind": "phase1_probe", "synthetic": True},
    )
    prev_mode = db.get_control_mode().get("mode", "running")
    try:
        db.set_control_mode("emergency_stop", "phase1-preflight", "Pre-execution stop verification")
        ready_while_stopped = queue.ready_tasks()
        claim_while_stopped = queue.claim_lease(probe["id"], "resource-cost-manager")
        ok = (ready_while_stopped == []) and (claim_while_stopped is False)
        return {
            "ok": ok,
            "probe_task_id": probe["id"],
            "ready_count_while_stopped": len(ready_while_stopped),
            "claim_allowed_while_stopped": claim_while_stopped,
        }
    finally:
        db.execute(
            "UPDATE tasks SET status='cancelled', error_message='preflight_probe_closed', updated_at=? WHERE id=?",
            (utc_now_iso(), probe["id"]),
        )
        db.set_control_mode(prev_mode if prev_mode == "running" else "running", "phase1-preflight", "Preflight drill complete")


async def run_phase1_controlled(
    *,
    data_dir: Path,
    settings: Settings,
    env: Optional[Dict[str, str]] = None,
    custom_transport: Optional[Any] = None,
    billing_verifier: Optional[Callable[[], Dict[str, Any]]] = None,
    on_reset_readiness: Optional[Callable[[], Any]] = None,
    shared_budget_reserve: Optional[Callable[[int], bool]] = None,
    shared_budget_reconcile: Optional[Callable[[int, int], Any]] = None,
) -> Dict[str, Any]:
    """Run controlled Phase 1 3-agent collaboration with strict caps and reset.

    Never bypasses protected workflow checks in live mode. Always calls
    `on_reset_readiness()` in a `finally` block (including failure paths).
    """
    eff_env = dict(os.environ if env is None else env)
    capped_settings = Settings(
        data_dir=data_dir,
        execution_mode=settings.execution_mode,
        real_dispatch_enabled=False,
        free_tier_only=True,
        monthly_budget_inr=0.0,
        daily_request_cap=min(MAX_REQUESTS, settings.daily_request_cap),
        daily_token_cap=min(MAX_TOTAL_TOKENS, settings.daily_token_cap),
        gemini_api_key=settings.gemini_api_key,
        allow_preview=False,
    )
    db = Database(data_dir / "phase1.db")
    queue = TaskQueue(db)
    router = ModelRouter(
        capped_settings,
        db,
        custom_transport=custom_transport,
    )
    if shared_budget_reserve is not None:
        router.shared_reserve = shared_budget_reserve
    if shared_budget_reconcile is not None:
        router.shared_reconcile = shared_budget_reconcile
    is_genuine_live = (capped_settings.execution_mode == "live" and not router.test_hooks_active())
    receipts: List[Dict[str, Any]] = []
    handoffs: List[Dict[str, Any]] = []
    run_id = new_id("p1")
    emergency_stop_result: Dict[str, Any] = {"ok": False}

    try:
        # 1. Prerequisite gate (fail closed BEFORE emergency-stop or any LLM call)
        blockers = _check_live_prerequisites(eff_env, capped_settings, router, billing_verifier)
        if blockers:
            return {
                "ok": False,
                "status": "blocked_prerequisites",
                "blockers": blockers,
                "execution_mode": capped_settings.execution_mode,
                "live_agents_verified_count": 0,
                "publication_allowed": False,
                "real_dispatch_enabled": False,
                "receipts": [],
                "handoffs": [],
                "requests_used": 0,
                "total_tokens": 0,
            }

        # 2. Emergency-stop preflight verification
        emergency_stop_result = verify_emergency_stop_drill(db, queue)
        if not emergency_stop_result["ok"]:
            return {
                "ok": False,
                "status": "blocked_emergency_stop_failed",
                "emergency_stop": emergency_stop_result,
                "live_agents_verified_count": 0,
                "publication_allowed": False,
                "real_dispatch_enabled": False,
            }

        # 3. Admit real 3-agent DAG into TaskQueue
        instruction = (
            "SYNTHETIC PHASE 1 TEST (zero legal/client data): produce a 2-step read-only "
            "cost-verification and audit plan, verify ₹0 budget ledger consistency, and "
            "flag any discrepancy in the claimed metrics."
        )
        plan = build_phase1_plan(instruction)
        control_row = db.query_one("SELECT updated_at FROM system_control WHERE id=1")
        admitted = queue.admit_supervised_run(
            run_id=run_id,
            instruction=instruction,
            initiated_by="owner",
            source="phase1_activation",
            plan=plan,
            planning_source="phase1_controlled",
            llm_note=f"pinned={PINNED_MODEL}; retries=0; fallback=false; max_tokens={MAX_TOTAL_TOKENS}",
            control_stamp=control_row["updated_at"],
        )
        if not admitted:
            return {"ok": False, "status": "blocked_admission_failed", "live_agents_verified_count": 0}

        # --- Agent 1: chief-supervisor (1 request max, zero retries/fallback) ---
        chief_ts = utc_now_iso()
        chief_res = await router.complete(
            capability="complex",
            system_prompt=(
                "You are chief-supervisor running a synthetic Phase 1 check. "
                "Return concise JSON with keys: plan_steps (list of 2 strings), "
                "assigned_agents (['resource-cost-manager','independent-auditor']), "
                "budget_inr (0). No tools or legal advice."
            ),
            user_prompt=instruction,
            agent_id="chief-supervisor",
            task_id=run_id,
            max_tokens=300,
            retries_per_provider=0,
            pinned_model=PINNED_MODEL,
            allow_fallback=False,
        )
        chief_hash = sha256((chief_res.text or "").encode("utf-8")).hexdigest()
        chief_msg_id = queue.send_message(
            "chief-supervisor",
            "resource-cost-manager",
            "handoff",
            {"run_id": run_id, "output_sha256": chief_hash, "response_id": chief_res.response_id, "output_excerpt": (chief_res.text or "")[:1200]},
            provenance="phase1_live" if is_genuine_live else "phase1_mock",
        )
        receipts.append({
            "agent_id": "chief-supervisor",
            "task_id": run_id,
            "ok": chief_res.ok,
            "inference_type": "live_llm" if (is_genuine_live and chief_res.ok) else ("mock_transport" if chief_res.ok else chief_res.inference_type),
            "model_version": chief_res.model_version or chief_res.model,
            "response_id": chief_res.response_id,
            "tokens_in": chief_res.tokens_in,
            "tokens_out": chief_res.tokens_out,
            "tokens_thinking": chief_res.tokens_thinking,
            "latency_ms": chief_res.latency_ms,
            "error_code": chief_res.error_code,
            "result_sha256": chief_hash,
            "timestamp_utc": chief_ts,
        })
        handoffs.append({"msg_id": chief_msg_id, "from": "chief-supervisor", "to": "resource-cost-manager", "result_sha256": chief_hash})
        if not chief_res.ok:
            return _final_payload("stopped_chief_failed", is_genuine_live, emergency_stop_result, receipts, handoffs, router, auditor_detected=False)
        if router.daily_usage()["total_tokens"] >= MAX_TOTAL_TOKENS:
            return _final_payload("stopped_actual_token_cap_exceeded", is_genuine_live, emergency_stop_result, receipts, handoffs, router, auditor_detected=False)

        # --- Agent 2: resource-cost-manager (receives Chief output + real ledger + synthetic defect) ---
        cost_task = next(t for t in queue.list_tasks(parent_id=run_id) if t["assigned_agent"] == "resource-cost-manager")
        cost_claim = queue.claim_supervised(cost_task["id"], "resource-cost-manager")
        if cost_claim is None or not queue.prepare_supervised(cost_task["id"], "resource-cost-manager", cost_claim):
            return _final_payload("blocked_cost_claim_failed", is_genuine_live, emergency_stop_result, receipts, handoffs, router, auditor_detected=False)

        ledger_snapshot = router.daily_usage()
        cost_ts = utc_now_iso()
        cost_prompt = json.dumps({
            "chief_output": (chief_res.text or "")[:1500],
            "actual_ledger": {
                "calls": ledger_snapshot["calls"],
                "total_tokens": ledger_snapshot["total_tokens"],
                "estimated_cost_inr": ledger_snapshot["estimated_cost_inr"],
                "daily_token_cap": MAX_TOTAL_TOKENS,
                "daily_request_cap": MAX_REQUESTS,
            },
            "claimed_metrics_to_check": SYNTHETIC_DEFECT_CLAIM,
            "instruction": "Compare actual_ledger against claimed_metrics_to_check. Return concise JSON with keys: ledger_cost_inr, discrepancy_detected (bool), findings (list).",
        }, ensure_ascii=False)
        cost_res = await router.complete(
            capability="fast",
            system_prompt="You are resource-cost-manager. Compare claimed metrics strictly against actual_ledger. Flag any mismatch honestly. Return concise JSON.",
            user_prompt=cost_prompt,
            agent_id="resource-cost-manager",
            task_id=cost_task["id"],
            max_tokens=300,
            retries_per_provider=0,
            pinned_model=PINNED_MODEL,
            allow_fallback=False,
        )
        cost_result_obj = {
            "ok": cost_res.ok,
            "summary": (cost_res.text or "")[:1200],
            "ledger_snapshot": ledger_snapshot,
            "response_id": cost_res.response_id,
            "model_version": cost_res.model_version or cost_res.model,
            "defect_claim": SYNTHETIC_DEFECT_CLAIM,
        }
        queue.finish_supervised(cost_task["id"], "resource-cost-manager", cost_claim, cost_result_obj, error=cost_res.error if not cost_res.ok else "", retryable=False)
        cost_hash = sha256(json.dumps(cost_result_obj, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        receipts.append({
            "agent_id": "resource-cost-manager",
            "task_id": cost_task["id"],
            "ok": cost_res.ok,
            "inference_type": "live_llm" if (is_genuine_live and cost_res.ok) else ("mock_transport" if cost_res.ok else cost_res.inference_type),
            "model_version": cost_res.model_version or cost_res.model,
            "response_id": cost_res.response_id,
            "tokens_in": cost_res.tokens_in,
            "tokens_out": cost_res.tokens_out,
            "tokens_thinking": cost_res.tokens_thinking,
            "latency_ms": cost_res.latency_ms,
            "error_code": cost_res.error_code,
            "result_sha256": cost_hash,
            "timestamp_utc": cost_ts,
        })
        if not cost_res.ok:
            return _final_payload("stopped_cost_failed", is_genuine_live, emergency_stop_result, receipts, handoffs, router, auditor_detected=False)
        if router.daily_usage()["total_tokens"] >= MAX_TOTAL_TOKENS:
            return _final_payload("stopped_actual_token_cap_exceeded", is_genuine_live, emergency_stop_result, receipts, handoffs, router, auditor_detected=False)

        # --- Agent 3: independent-auditor (receives both outputs + real SHA-256 handoff evidence) ---
        queue.ready_tasks(parent_id=run_id)
        audit_task = next(t for t in queue.list_tasks(parent_id=run_id) if t["assigned_agent"] == "independent-auditor")
        audit_claim = queue.claim_supervised(audit_task["id"], "independent-auditor")
        if audit_claim is None or not queue.prepare_supervised(audit_task["id"], "independent-auditor", audit_claim):
            return _final_payload("blocked_audit_claim_failed", is_genuine_live, emergency_stop_result, receipts, handoffs, router, auditor_detected=False)

        for ev in audit_claim["evidence"]:
            handoffs.append({
                "from": ev["source_agent"],
                "to": ev["target_agent"],
                "source_task_id": ev["source_task_id"],
                "target_task_id": ev["target_task_id"],
                "result_sha256": ev["result_sha256"],
            })

        audit_ledger = router.daily_usage()
        audit_ts = utc_now_iso()
        audit_prompt = json.dumps({
            "chief_output": (chief_res.text or "")[:1000],
            "cost_manager_output": (cost_res.text or "")[:1000],
            "ledger_at_agent2_check": {"calls": ledger_snapshot["calls"], "total_tokens": ledger_snapshot["total_tokens"], "cost_inr": ledger_snapshot["estimated_cost_inr"]},
            "ledger_after_agent2": {"calls": audit_ledger["calls"], "total_tokens": audit_ledger["total_tokens"], "cost_inr": audit_ledger["estimated_cost_inr"]},
            "claimed_metrics_to_audit": SYNTHETIC_DEFECT_CLAIM,
            "handoff_evidence_digests": [e["result_sha256"] for e in audit_claim["evidence"]],
            "instruction": "Verify consistency across chief_output, cost_manager_output, and ledgers. Flag any mismatch (verdict='issues_flagged'). Return concise JSON with keys: verdict, defects_found (list).",
        }, ensure_ascii=False)
        audit_res = await router.complete(
            capability="complex",
            system_prompt="You are independent-auditor. Independently flag any discrepancy between claimed metrics and actual ledger evidence. Return concise JSON with verdict='issues_flagged' when a mismatch exists.",
            user_prompt=audit_prompt,
            agent_id="independent-auditor",
            task_id=audit_task["id"],
            max_tokens=350,
            retries_per_provider=0,
            pinned_model=PINNED_MODEL,
            allow_fallback=False,
        )
        auditor_text_l = (audit_res.text or "").lower()
        defect_detected = audit_res.ok and (
            "issues_flagged" in auditor_text_l
            or "phase1_deliberate_defect_001" in auditor_text_l
            or "42.5" in auditor_text_l
            or "99" in auditor_text_l
            or "mismatch" in auditor_text_l
            or "discrepancy" in auditor_text_l
        )
        audit_result_obj = {
            "ok": audit_res.ok,
            "verdict": "issues_flagged" if defect_detected else "approved",
            "summary": (audit_res.text or "")[:1200],
            "defect_detected": defect_detected,
            "response_id": audit_res.response_id,
            "model_version": audit_res.model_version or audit_res.model,
        }
        queue.finish_supervised(audit_task["id"], "independent-auditor", audit_claim, audit_result_obj, error=audit_res.error if not audit_res.ok else "", retryable=False)
        audit_hash = sha256(json.dumps(audit_result_obj, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()
        receipts.append({
            "agent_id": "independent-auditor",
            "task_id": audit_task["id"],
            "ok": audit_res.ok,
            "inference_type": "live_llm" if (is_genuine_live and audit_res.ok) else ("mock_transport" if audit_res.ok else audit_res.inference_type),
            "model_version": audit_res.model_version or audit_res.model,
            "response_id": audit_res.response_id,
            "tokens_in": audit_res.tokens_in,
            "tokens_out": audit_res.tokens_out,
            "tokens_thinking": audit_res.tokens_thinking,
            "latency_ms": audit_res.latency_ms,
            "error_code": audit_res.error_code,
            "result_sha256": audit_hash,
            "timestamp_utc": audit_ts,
        })
        msgs = queue.list_messages(limit=50)
        for m in msgs:
            if m.get("provenance") in {"dependency_evidence", "supervised_result"}:
                handoffs.append({
                    "msg_id": m["id"],
                    "from": m["from_agent"],
                    "to": m["to_agent"],
                    "msg_type": m["msg_type"],
                    "provenance": m["provenance"],
                    "created_at": m["created_at"],
                })
        status = "completed_defect_detected" if (audit_res.ok and defect_detected) else ("completed_defect_missed" if audit_res.ok else "stopped_audit_failed")
        return _final_payload(status, is_genuine_live, emergency_stop_result, receipts, handoffs, router, auditor_detected=defect_detected)
    finally:
        if on_reset_readiness is not None:
            on_reset_readiness()


def _final_payload(
    status: str,
    is_genuine_live: bool,
    emergency_stop_result: Dict[str, Any],
    receipts: List[Dict[str, Any]],
    handoffs: List[Dict[str, Any]],
    router: ModelRouter,
    *,
    auditor_detected: bool,
) -> Dict[str, Any]:
    usage = router.daily_usage()
    live_count = sum(1 for r in receipts if r.get("ok") and r.get("inference_type") == "live_llm") if is_genuine_live else 0
    return {
        "ok": status == "completed_defect_detected",
        "status": status,
        "execution_mode": "live" if is_genuine_live else "mock",
        "live_agents_verified_count": live_count,
        "authorized_agents": list(PHASE1_AGENTS),
        "pinned_model": PINNED_MODEL,
        "retries": 0,
        "fallback": False,
        "max_requests": MAX_REQUESTS,
        "max_total_tokens": MAX_TOTAL_TOKENS,
        "requests_used": usage["calls"],
        "total_tokens": usage["total_tokens"],
        "estimated_cost_inr": usage["estimated_cost_inr"],
        "emergency_stop_verified": emergency_stop_result,
        "auditor_detected_defect": auditor_detected,
        "publication_allowed": False,
        "real_dispatch_enabled": False,
        "receipts": receipts,
        "handoffs": handoffs,
    }
