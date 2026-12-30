"""Worker report for places anyone can read: this repository's Actions logs and artifacts are public."""
from typing import Any, Dict

_RUN = ("ok", "status", "error", "summary", "run_id", "mode", "worker_id", "selected_agents", "completed_keys",
        "live_llm_ok", "deterministic_only", "failed_count", "tokens_in", "tokens_out", "models_used",
        "estimated_cost_inr", "billed_minutes_estimate", "completed_at")
_AGENT = ("agent_id", "ok", "inference_type", "model", "tokens_in", "tokens_out", "latency_ms")


def public_report(report: Dict[str, Any]) -> Dict[str, Any]:
    """Keep counters and outcomes; drop model text, evidence and anything read from the private website."""
    out = {key: report[key] for key in _RUN if key in report}
    if "agent_outputs" in report:
        out["agent_outputs"] = [
            {**{key: entry[key] for key in _AGENT if key in entry},
             "tool_calls": [{"tool": c.get("tool"), "ok": c.get("ok")} for c in entry.get("tool_calls") or []]}
            for entry in report["agent_outputs"]]
    return out
