"""Bounded, persistent, state-machine autonomous development loop.

Native-first equivalent of Ralph-style iteration for LexAgent, designed to run
inside Muse (subagents / cron / background exec) without external agent
frameworks, live LLM calls, or paid services.

Safety invariants (enforced in code, not just documented):
- publication_allowed is always False; Gate 0 stays open in the ledger.
- A task cannot start without measurable acceptance criteria.
- A task cannot complete unless every applicable quality gate passed.
- Repair attempts are capped (default 5); then the task is quarantined.
- Authorization-sensitive failures stop the task as ``blocked``.
- Next-task selection only returns unblocked tasks for the requested lane.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

SCHEMA_VERSION = 1
MAX_ATTEMPTS = 5
STATES = ("pending", "selected", "in_progress", "validating",
          "completed", "failed", "quarantined", "blocked")
TERMINAL = ("completed", "quarantined")
TRANSITIONS = {
    "pending": {"selected", "blocked", "quarantined"},
    "selected": {"in_progress", "pending", "blocked", "quarantined"},
    "in_progress": {"validating", "failed", "blocked", "quarantined"},
    "validating": {"completed", "failed", "blocked", "quarantined"},
    "failed": {"in_progress", "blocked", "quarantined"},
    "blocked": {"pending", "quarantined"},
    "completed": set(),
    "quarantined": {"pending"},  # only via explicit owner requeue
}
QUALITY_GATES = ("regression", "security", "retrieval", "legal_evidence",
                 "citation_accuracy", "fp_fn", "resources_cost",
                 "independent_review")
LANES = ("muse", "chatgpt", "antigravity", "babbu", "counsel", "sim")
# Actions the loop must never perform autonomously.
FORBIDDEN_ACTIONS = ("production_merge", "deployment", "paid_billing",
                     "live_api_call", "credential_change", "iam_change",
                     "schedule_resumption", "website_publication",
                     "permission_letter_dispatch")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_ledger(*, branch: str, base_commit: str) -> Dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "project": "lexagent-ai",
        "branch": branch,
        "base_commit": base_commit,
        "publication_allowed": False,
        "gate0": "open",
        "max_attempts": MAX_ATTEMPTS,
        "forbidden_actions": list(FORBIDDEN_ACTIONS),
        "tasks": [],
        "iterations": [],
        "checkpoint": {"last_validated_commit": base_commit,
                       "next_task_id": None, "updated_at": _now()},
    }


def validate_ledger(ledger: Dict[str, Any]) -> List[str]:
    errors: List[str] = []
    if ledger.get("schema_version") != SCHEMA_VERSION:
        errors.append("schema_version mismatch")
    if ledger.get("publication_allowed") is not False:
        errors.append("publication_allowed must be False")
    if ledger.get("gate0") != "open":
        errors.append("gate0 must remain open in ledger")
    if ledger.get("max_attempts") != MAX_ATTEMPTS:
        errors.append("max_attempts must be pinned to 5")
    if set(ledger.get("forbidden_actions", [])) != set(FORBIDDEN_ACTIONS):
        errors.append("forbidden_actions tampered")
    ids = set()
    for task in ledger.get("tasks", []):
        tid = task.get("id")
        if not tid or tid in ids:
            errors.append(f"duplicate/missing task id {tid!r}")
        ids.add(tid)
        if task.get("state") not in STATES:
            errors.append(f"{tid}: bad state {task.get('state')!r}")
        if task.get("lane") not in LANES:
            errors.append(f"{tid}: bad lane {task.get('lane')!r}")
        if not isinstance(task.get("attempts", 0), int) or task.get("attempts", 0) < 0:
            errors.append(f"{tid}: bad attempts")
        if task.get("attempts", 0) > MAX_ATTEMPTS:
            errors.append(f"{tid}: attempts exceed cap")
        if not task.get("applicable_gates"):
            errors.append(f"{tid}: applicable_gates must be non-empty")
        for gate in task.get("applicable_gates", []):
            if gate not in QUALITY_GATES:
                errors.append(f"{tid}: unknown gate {gate!r}")
        for gate, val in task.get("quality_gates", {}).items():
            if gate not in QUALITY_GATES or val not in ("passed", "failed", "not_applicable"):
                errors.append(f"{tid}: bad gate value {gate}={val!r}")
        if task.get("state") in ("in_progress", "validating", "completed") \
                and not [c for c in task.get("acceptance_criteria", []) if str(c).strip()]:
            errors.append(f"{tid}: started without acceptance criteria")
        if task.get("state") == "completed":
            gates = task.get("quality_gates", {})
            applicable = task.get("applicable_gates", list(QUALITY_GATES))
            for gate in applicable:
                if gates.get(gate) != "passed":
                    errors.append(f"{tid}: completed with gate {gate}={gates.get(gate)!r}")
    for task in ledger.get("tasks", []):
        for dep in task.get("depends_on", []):
            if dep not in ids:
                errors.append(f"{task.get('id')}: unknown dependency {dep!r}")
            if dep == task.get("id"):
                errors.append(f"{task.get('id')}: self dependency")
    return errors


def add_task(ledger: Dict[str, Any], task: Dict[str, Any]) -> Dict[str, Any]:
    task = dict(task)
    if task.get("state", "pending") != "pending":
        raise ValueError("tasks must be born pending")
    if task.get("quality_gates"):
        raise ValueError("gates cannot be pre-filled")
    task["state"] = "pending"
    task.setdefault("attempts", 0)
    task.setdefault("depends_on", [])
    task.setdefault("blockers", [])
    task.setdefault("acceptance_criteria", [])
    task.setdefault("applicable_gates", list(QUALITY_GATES))
    task.setdefault("quality_gates", {})
    task.setdefault("history", [])
    if any(t["id"] == task["id"] for t in ledger["tasks"]):
        raise ValueError(f"duplicate task {task['id']}")
    ledger["tasks"].append(task)
    errors = validate_ledger(ledger)
    if errors:
        ledger["tasks"].pop()
        raise ValueError("; ".join(errors))
    return task


def _task(ledger: Dict[str, Any], task_id: str) -> Dict[str, Any]:
    for task in ledger["tasks"]:
        if task["id"] == task_id:
            return task
    raise KeyError(task_id)


def transition(ledger: Dict[str, Any], task_id: str, new_state: str,
               *, note: str = "", owner_authorized: bool = False) -> Dict[str, Any]:
    errors = validate_ledger(ledger)
    if errors:
        raise ValueError("; ".join(errors))
    task = _task(ledger, task_id)
    if task["state"] == "quarantined" and new_state == "pending":
        if not owner_authorized:
            raise ValueError("requeue requires owner authorization")
        task["attempts"] = 0
    if new_state not in TRANSITIONS[task["state"]]:
        raise ValueError(f"{task_id}: {task['state']} -> {new_state} not allowed")
    if new_state == "in_progress" and not task["acceptance_criteria"]:
        raise ValueError(f"{task_id}: acceptance criteria required before editing")
    if new_state == "completed":
        gates = task.get("quality_gates", {})
        failed = [g for g in task["applicable_gates"] if gates.get(g) != "passed"]
        if failed:
            raise ValueError(f"{task_id}: gates not passed: {failed}")
    task["history"].append({"at": _now(), "from": task["state"],
                            "to": new_state, "note": note})
    task["state"] = new_state
    return task


def record_failure(ledger: Dict[str, Any], task_id: str, *, error: str,
                   root_cause: str, hypothesis: str,
                   authorization_sensitive: bool = False) -> Dict[str, Any]:
    """Self-correcting failure loop: cap attempts, quarantine, or block."""
    task = _task(ledger, task_id)
    if task["state"] in TERMINAL:
        raise ValueError(f"{task_id}: terminal state {task['state']}")
    task["attempts"] += 1
    task["history"].append({"at": _now(), "event": "failure",
                            "attempt": task["attempts"], "error": error,
                            "root_cause": root_cause, "hypothesis": hypothesis})
    if authorization_sensitive:
        task["blockers"].append(f"authorization-sensitive: {error}")
        if task["state"] != "blocked":
            transition(ledger, task_id, "blocked", note=error)
    elif task["attempts"] >= ledger.get("max_attempts", MAX_ATTEMPTS):
        transition(ledger, task_id, "quarantined",
                   note=f"attempt cap reached: {root_cause}")
    elif task["state"] in ("in_progress", "validating"):
        transition(ledger, task_id, "failed", note=root_cause)
    return task


def set_gate(ledger: Dict[str, Any], task_id: str, gate: str, result: str,
             *, receipt: str = "", reviewer: str = "") -> None:
    if gate not in QUALITY_GATES:
        raise ValueError(f"unknown gate {gate}")
    if result not in ("passed", "failed", "not_applicable"):
        raise ValueError(f"bad gate result {result}")
    if result == "passed" and not receipt.strip():
        raise ValueError("gate pass requires receipt")
    if gate == "independent_review" and result == "passed" and not reviewer.strip():
        raise ValueError("independent_review requires reviewer identity")
    task = _task(ledger, task_id)
    if task["state"] != "validating":
        raise ValueError("gates can only be set while validating")
    if result == "not_applicable" and len(task["applicable_gates"]) <= 1:
        raise ValueError("cannot mark last applicable gate not_applicable")
    task["quality_gates"][gate] = result
    if result == "not_applicable" and gate in task["applicable_gates"]:
        task["applicable_gates"].remove(gate)
    task["history"].append({"at": _now(), "event": "gate", "gate": gate,
                            "result": result, "receipt": receipt,
                            "reviewer": reviewer})


def select_next(ledger: Dict[str, Any], *, lane: str = "muse") -> Optional[Dict[str, Any]]:
    """Highest-priority unblocked task for a lane (lower priority = sooner)."""
    if lane not in LANES:
        raise ValueError(f"unknown lane {lane}")
    if any(t["lane"] == lane and t["state"] in ("in_progress", "validating")
           for t in ledger["tasks"]):
        return None  # single-writer: finish current task first
    done = {t["id"] for t in ledger["tasks"] if t["state"] == "completed"}
    candidates = [
        t for t in ledger["tasks"]
        if t["lane"] == lane and t["state"] in ("pending", "selected", "failed")
        and not t.get("blockers")
        and all(dep in done for dep in t.get("depends_on", []))
        and t.get("attempts", 0) < ledger.get("max_attempts", MAX_ATTEMPTS)
    ]
    if not candidates:
        return None
    return sorted(candidates, key=lambda t: (t.get("priority", 999), t["id"]))[0]


def record_iteration(ledger: Dict[str, Any], iteration: Dict[str, Any]) -> None:
    iteration = dict(iteration)
    iteration.setdefault("at", _now())
    ledger["iterations"].append(iteration)
    nxt = select_next(ledger)
    ledger["checkpoint"] = {
        "last_validated_commit": iteration.get("commit",
                                               ledger["checkpoint"]["last_validated_commit"]),
        "next_task_id": nxt["id"] if nxt else None,
        "updated_at": _now(),
    }


def ledger_hash(ledger: Dict[str, Any]) -> str:
    payload = json.dumps(ledger, sort_keys=True, ensure_ascii=False).encode()
    return hashlib.sha256(payload).hexdigest()


def save_ledger(path: str | Path, ledger: Dict[str, Any]) -> str:
    errors = validate_ledger(ledger)
    if errors:
        raise ValueError("; ".join(errors))
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(ledger, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
            fh.flush(); os.fsync(fh.fileno())
        os.replace(tmp, path)  # atomic checkpoint
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    return ledger_hash(ledger)


def load_ledger(path: str | Path) -> Dict[str, Any]:
    ledger = json.loads(Path(path).read_text(encoding="utf-8"))
    errors = validate_ledger(ledger)
    if errors:
        raise ValueError("; ".join(errors))
    return ledger


def render_progress(ledger: Dict[str, Any]) -> str:
    lines = ["# LexAgent Autonomous Loop — Progress", "",
             f"Branch: `{ledger['branch']}` · Gate 0: **{ledger['gate0']}** · "
             f"publication_allowed: **{ledger['publication_allowed']}**",
             f"Checkpoint: `{ledger['checkpoint']['last_validated_commit']}` · "
             f"Next: `{ledger['checkpoint'].get('next_task_id')}`", "",
             "| ID | Pri | Lane | State | Attempts | Task |",
             "|---|---|---|---|---|---|"]
    for t in sorted(ledger["tasks"], key=lambda x: (x.get("priority", 999), x["id"])):
        lines.append(f"| {t['id']} | {t.get('priority')} | {t['lane']} | "
                     f"{t['state']} | {t.get('attempts', 0)} | {t['title']} |")
    lines += ["", "## Iterations", ""]
    for it in ledger["iterations"]:
        lines.append(f"- Iteration {it.get('number')}: {it.get('task_id')} — "
                     f"{it.get('result')} — commit `{it.get('commit')}` — "
                     f"tests: {it.get('tests')} — CI: {it.get('ci')}")
    lines += ["", "## Blockers", ""]
    blocked = [t for t in ledger["tasks"] if t.get("blockers")]
    lines += [f"- {t['id']}: {'; '.join(t['blockers'])}" for t in blocked] or ["- none recorded"]
    return "\n".join(lines) + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("status", "next", "validate", "render"))
    parser.add_argument("--ledger", default="docs/autonomous-loop/ledger.json")
    parser.add_argument("--lane", default="muse")
    args = parser.parse_args(argv)
    ledger = load_ledger(args.ledger)
    if args.command == "validate":
        print(f"valid sha256={ledger_hash(ledger)} tasks={len(ledger['tasks'])}")
    elif args.command == "next":
        nxt = select_next(ledger, lane=args.lane)
        print(json.dumps(nxt, indent=2, ensure_ascii=False) if nxt else "none")
    elif args.command == "render":
        print(render_progress(ledger), end="")
    else:
        counts: Dict[str, int] = {}
        for t in ledger["tasks"]:
            counts[t["state"]] = counts.get(t["state"], 0) + 1
        print(json.dumps({"checkpoint": ledger["checkpoint"], "states": counts},
                         indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
