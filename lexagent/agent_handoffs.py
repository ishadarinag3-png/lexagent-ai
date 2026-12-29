"""Versioned, run-bound cloud evidence receipts. No raw prompts or model text."""
from hashlib import sha256
import json
import re

from lexagent.agents import AGENT_BY_ID

KINDS = frozenset({"live_llm", "deterministic_only", "blocked_pii", "blocked_quota", "error", "mock"})
METRICS = frozenset({"files_sampled", "unit_test_files", "files_scanned", "findings_count"})
MAX_AGENTS = len(AGENT_BY_ID)


def _digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":"),
                             ensure_ascii=True, allow_nan=False).encode()).hexdigest()


def _telemetry(output):
    if (not isinstance(output, dict) or not isinstance(output.get("agent_id"), str)
            or output["agent_id"] not in AGENT_BY_ID):
        raise ValueError("Invalid handoff source.")
    if (type(output.get("ok")) is not bool or not isinstance(output.get("inference_type"), str)
            or output["inference_type"] not in KINDS):
        raise ValueError("Invalid handoff outcome.")
    result = {k: output[k] for k in ("ok", "inference_type")}
    for key in ("tokens_in", "tokens_out"):
        value = output.get(key)
        if type(value) is not int or not 0 <= value <= 10_000_000:
            raise ValueError("Invalid handoff usage.")
        result[key] = value
    metrics = output.get("metrics", {})
    if not isinstance(metrics, dict):
        raise ValueError("Invalid handoff metrics.")
    result["metrics"] = {}
    for key in METRICS:
        if key in metrics:
            value = metrics[key]
            if type(value) is not int or not 0 <= value <= 10_000_000:
                raise ValueError("Invalid handoff metric.")
            result["metrics"][key] = value
    return result


def make_receipt(run_id, target, output):
    source = output["agent_id"]
    if (not isinstance(run_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,120}", run_id)
            or target not in AGENT_BY_ID or source == target):
        raise ValueError("Invalid handoff destination.")
    telemetry = _telemetry(output)
    receipt = {"version": 1, "run_id": run_id, "source_agent": source,
               "target_agent": target, **telemetry}
    receipt["receipt_id"] = _digest(receipt)
    return receipt


def receipts_for(job, agent):
    """Ordinary agents see Chief and latest successful predecessor; auditor sees all outcomes.

    Derive from canonical persisted results, never the worker's proposed context.
    """
    completed, outputs = job["completed_keys"], job["agent_outputs"]
    if (not isinstance(completed, list) or not isinstance(outputs, list)
            or len(completed) > MAX_AGENTS or len(outputs) != len(completed)
            or [o.get("agent_id") for o in outputs if isinstance(o, dict)] != completed
            or len(set(completed)) != len(completed)
            or any(a not in job["selected_agents"] for a in completed)):
        raise ValueError("Invalid canonical handoff checkpoint.")
    # Validate all outcomes even if not forwarded.
    for o in outputs:
        _telemetry(o)
    if agent != "independent-auditor":
        successful = [o for o in outputs if o["ok"]]
        chief = [o for o in successful if o["agent_id"] == "chief-supervisor"]
        previous = successful[-1:]
        outputs = chief + [o for o in previous if o not in chief]
    return [make_receipt(job["id"], agent, o) for o in outputs]


def validate_receipts(run_id, target, receipts):
    """Worker-side schema/digest check; reject unexpected fields or negative non-auditor evidence."""
    if not isinstance(receipts, list) or len(receipts) >= MAX_AGENTS:
        raise ValueError("Invalid handoff batch.")
    seen = set()
    for r in receipts:
        if (not isinstance(r, dict) or not isinstance(r.get("source_agent"), str)
                or type(r.get("version")) is not int):
            raise ValueError("Invalid handoff receipt.")
        source = r["source_agent"]
        expected = make_receipt(run_id, target, {**r, "agent_id": source})
        if r != expected or source in seen or (not r["ok"] and target != "independent-auditor"):
            raise ValueError("Invalid or repeated handoff receipt.")
        seen.add(source)
    return receipts
