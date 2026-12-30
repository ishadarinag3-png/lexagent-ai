"""Worker report for public Actions logs and artifacts: project only safe telemetry."""
import math
import re
from typing import Any, Dict

from lexagent.agents import AGENT_BY_ID
from lexagent.model_router import VERIFIED_FREE_GEMINI_MODELS

_STATUSES = frozenset({
    "completed", "completed_with_issues", "failed", "paused", "cancelled",
    "idle_no_queued_runs", "claim_failed", "blocked_budget_unverified",
    "blocked_actions_quota", "blocked_quota", "blocked_pii", "blocked_invalid_worker_id",
    "blocked_worker_token_missing", "blocked_invalid_app_url", "blocked_lease_unverified",
    "blocked_finalization_unverified", "blocked_checkout_unverified", "blocked_checkout_changed",
})
_MODES = frozenset({"queued", "discover_models", "test_all_21"})
_INFERENCE = frozenset({"live_llm", "deterministic_only", "blocked_pii", "blocked_quota", "unconfigured", "error"})
_MODELS = frozenset((*VERIFIED_FREE_GEMINI_MODELS, "none"))
_TOOLS = frozenset({
    "map_repository", "inspect_test_suite", "perf_bundle_map", "static_security_scan",
    "verify_event_chain", "sqlite_integrity_and_chain", "probe_official_court_SCI",
    "probe_official_court_PHHC", "list_judgments_for_verification", "probe_indiacode",
    "check_rag_index", "probe_integrations", "audit_free_tier_quotas", "independent_chain_audit",
    "chief_context_snapshot", *(f"{agent_id}_tool" for agent_id in AGENT_BY_ID),
})
_COUNTS = ("live_llm_ok", "deterministic_only", "failed_count", "tokens_in", "tokens_out", "billed_minutes_estimate")


def _known(value, choices):
    return isinstance(value, str) and value in choices


def _count(value):
    return type(value) is int and 0 <= value <= 2**53 - 1


def _number(value):
    return type(value) in (int, float) and 0 <= value <= 2**53 - 1 and math.isfinite(value)


def _known_list(value, choices):
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(item for item in value if _known(item, choices)))


def _agent(entry):
    if not isinstance(entry, dict) or not _known(entry.get("agent_id"), AGENT_BY_ID):
        return None
    safe = {"agent_id": entry["agent_id"]}
    if type(entry.get("ok")) is bool:
        safe["ok"] = entry["ok"]
    for field, choices in (("model", _MODELS), ("inference_type", _INFERENCE)):
        if _known(entry.get(field), choices):
            safe[field] = entry[field]
    for field in ("tokens_in", "tokens_out"):
        if _count(entry.get(field)):
            safe[field] = entry[field]
    if _number(entry.get("latency_ms")):
        safe["latency_ms"] = entry["latency_ms"]
    calls = entry.get("tool_calls")
    safe["tool_calls"] = [
        {"tool": call["tool"], "ok": call["ok"]}
        for call in calls if isinstance(call, dict) and _known(call.get("tool"), _TOOLS)
        and type(call.get("ok")) is bool
    ] if isinstance(calls, list) else []
    return safe


def public_report(report: Dict[str, Any]) -> Dict[str, Any]:
    """Never copy free text, nested provider evidence, or arbitrary identifiers.

    The authenticated runtime retains diagnostics. The public summary is rebuilt
    solely from validated status and numeric counters, rather than relying on a
    secret regex to identify all confidential text.
    """
    status = report.get("status")
    out = {"status": status if _known(status, _STATUSES) else "unknown"}
    if type(report.get("ok")) is bool:
        out["ok"] = report["ok"]
    if _known(report.get("mode"), _MODES):
        out["mode"] = report["mode"]
    # Only the runtime's generated correlation ID is useful to the public report.
    run_id = report.get("run_id")
    if isinstance(run_id, str) and re.fullmatch(r"cloud_[0-9a-f]{12}", run_id):
        out["run_id"] = run_id
    for field in _COUNTS:
        if _count(report.get(field)):
            out[field] = report[field]
    if _number(report.get("estimated_cost_inr")):
        out["estimated_cost_inr"] = report["estimated_cost_inr"]
    for field, choices in (("selected_agents", AGENT_BY_ID), ("completed_keys", AGENT_BY_ID), ("models_used", _MODELS)):
        if field in report:
            out[field] = _known_list(report[field], choices)
    if isinstance(report.get("agent_outputs"), list):
        out["agent_outputs"] = [safe for entry in report["agent_outputs"] if (safe := _agent(entry)) is not None]
    summary = f"Worker status: {out['status']}."
    if "completed_keys" in out and "selected_agents" in out:
        summary += f" Agents: {len(out['completed_keys'])}/{len(out['selected_agents'])}."
    for field in ("live_llm_ok", "deterministic_only", "failed_count", "tokens_in", "tokens_out"):
        if field in out:
            summary += f" {field}: {out[field]}."
    out["summary"] = summary
    if report.get("error"):
        out["error"] = "Details withheld from public report."
    return out
