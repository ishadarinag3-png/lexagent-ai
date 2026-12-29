"""Versioned, run-bound cloud evidence receipts. No raw prompts or model text."""
from hashlib import sha256
import json
import re

from lexagent.agents import AGENT_BY_ID
from lexagent.agent_observations import extract_observations, validate_observations

KINDS = frozenset({"live_llm", "deterministic_only", "blocked_pii", "blocked_quota", "error", "mock"})
METRICS = frozenset({"files_sampled", "unit_test_files", "files_scanned", "findings_count"})
MAX_AGENTS = len(AGENT_BY_ID)
MAX_ORDINARY_RECEIPTS = 5
# Fixed advisory fan-in only; no dynamic delegation, cycles or scope expansion.
RELEVANT_SOURCES = {
    "frontend-dev": ("software-architect",),
    "backend-dev": ("software-architect",),
    "database-engineer": ("software-architect", "backend-dev"),
    "fullstack-integrator": ("software-architect", "frontend-dev", "backend-dev", "database-engineer"),
    "ui-ux-designer": ("frontend-dev", "software-architect"),
    "qa-testing": ("fullstack-integrator", "backend-dev", "frontend-dev"),
    "debugging-repair": ("qa-testing", "backend-dev", "software-architect"),
    "judgment-verifier": ("sci-research", "phhc-research"),
    "statutory-research": ("judgment-verifier", "sci-research", "phhc-research"),
    "rag-engineer": ("judgment-verifier", "statutory-research", "database-engineer"),
    "legal-content": ("judgment-verifier", "statutory-research", "rag-engineer"),
    "cybersecurity": ("database-engineer", "backend-dev", "fullstack-integrator"),
    "devops-deployment": ("cybersecurity", "qa-testing", "fullstack-integrator"),
    "website-monitor": ("devops-deployment", "cybersecurity", "qa-testing"),
    "performance-optimizer": ("website-monitor", "qa-testing", "software-architect"),
    "resource-cost-manager": ("performance-optimizer", "website-monitor", "devops-deployment"),
}

def project_handoff_output(agent, entry):
    """Shared projection for canonical server checkpoint and worker comparison."""
    kind = entry.get("inference_type")
    out = {"agent_id": agent, "ok": entry.get("ok"),
           "inference_type": kind if isinstance(kind, str) and kind in KINDS else "error",
           "tokens_in": entry.get("tokens_in", 0), "tokens_out": entry.get("tokens_out", 0),
           "metrics": {}}
    evidence = entry.get("evidence")
    if isinstance(evidence, dict):
        for section, fields in {"repo_map": ("files_sampled",), "tests": ("unit_test_files",),
                                "security_scan": ("files_scanned", "findings_count")}.items():
            values = evidence.get(section)
            if isinstance(values, dict):
                for f in fields:
                    v = values.get(f)
                    if type(v) is int and 0 <= v <= 10_000_000:
                        out["metrics"][f] = v
    obs = extract_observations(agent, evidence)
    if obs:
        out["observations"] = obs
    _telemetry(out)
    return out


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
    if "observations" in output:
        result["observations"] = validate_observations(output["agent_id"], output["observations"])
    return result


def make_receipt(run_id, target, output):
    source = output["agent_id"]
    if (not isinstance(run_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,120}", run_id)
            or target not in AGENT_BY_ID or source == target):
        raise ValueError("Invalid handoff destination.")
    telemetry = _telemetry(output)
    receipt = {"version": 2 if "observations" in telemetry else 1, "run_id": run_id, "source_agent": source,
               "target_agent": target, **telemetry}
    receipt["receipt_id"] = _digest(receipt)
    return receipt


def receipts_for(job, agent):
    """Ordinary agents see Chief, latest success, and bounded role-relevant prior observations.

    Independent auditor sees all outcomes, including negative evidence.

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
        already = {o["agent_id"] for o in outputs}
        eligible = {o["agent_id"]: o for o in successful if o.get("observations")}
        for source in RELEVANT_SOURCES.get(agent, ()):
            if len(outputs) >= MAX_ORDINARY_RECEIPTS:
                break
            if source not in already and source in eligible:
                outputs.append(eligible[source])
                already.add(source)
    return [make_receipt(job["id"], agent, o) for o in outputs]


def validate_receipts(run_id, target, receipts):
    """Worker-side schema/digest check; reject unexpected fields or negative non-auditor evidence."""
    if (not isinstance(receipts, list) or len(receipts) >= MAX_AGENTS
            or (target != "independent-auditor" and len(receipts) > MAX_ORDINARY_RECEIPTS)):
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
