import json

import pytest

from lexagent.autonomous_loop import (
    QUALITY_GATES, add_task, ledger_hash, load_ledger, new_ledger,
    record_failure, record_iteration, render_progress, save_ledger,
    select_next, set_gate, transition, validate_ledger,
)


def _ledger():
    led = new_ledger(branch="feat/x", base_commit="abc123")
    add_task(led, {"id": "T2", "title": "second", "lane": "muse", "priority": 20,
                   "acceptance_criteria": ["tests pass"]})
    add_task(led, {"id": "T1", "title": "first", "lane": "muse", "priority": 10,
                   "acceptance_criteria": ["tests pass"]})
    add_task(led, {"id": "T3", "title": "blocked", "lane": "muse", "priority": 1,
                   "acceptance_criteria": ["x"], "blockers": ["owner approval"]})
    add_task(led, {"id": "T4", "title": "other lane", "lane": "antigravity",
                   "priority": 1, "acceptance_criteria": ["x"]})
    return led


def test_select_next_priority_lane_blockers():
    led = _ledger()
    assert select_next(led)["id"] == "T1"
    assert select_next(led, lane="antigravity")["id"] == "T4"


def test_no_start_without_criteria_and_no_complete_without_gates():
    led = new_ledger(branch="b", base_commit="c")
    add_task(led, {"id": "T1", "title": "t", "lane": "muse", "priority": 1})
    transition(led, "T1", "selected")
    with pytest.raises(ValueError, match="acceptance criteria"):
        transition(led, "T1", "in_progress")
    led["tasks"][0]["acceptance_criteria"] = ["done means tested"]
    transition(led, "T1", "in_progress")
    transition(led, "T1", "validating")
    with pytest.raises(ValueError, match="gates not passed"):
        transition(led, "T1", "completed")
    for gate in QUALITY_GATES:
        set_gate(led, "T1", gate, "passed", receipt="pytest exit 0", reviewer="review-lane")
    transition(led, "T1", "completed")
    assert validate_ledger(led) == []


def test_failure_cap_quarantine_and_authorization_block():
    led = _ledger()
    transition(led, "T1", "selected")
    transition(led, "T1", "in_progress")
    for _ in range(5):
        task = record_failure(led, "T1", error="boom", root_cause="r",
                              hypothesis="h")
        if task["state"] == "failed":
            transition(led, "T1", "in_progress")
    assert task["state"] == "quarantined" and task["attempts"] == 5
    assert select_next(led)["id"] == "T2"
    transition(led, "T2", "selected")
    transition(led, "T2", "in_progress")
    task = record_failure(led, "T2", error="needs owner", root_cause="auth",
                          hypothesis="stop", authorization_sensitive=True)
    assert task["state"] == "blocked"


def test_ledger_roundtrip_atomic_and_safety_invariants(tmp_path):
    led = _ledger()
    record_iteration(led, {"number": 1, "task_id": "T0", "result": "completed",
                           "commit": "abc123", "tests": "1 passed", "ci": "success"})
    path = tmp_path / "ledger.json"
    digest = save_ledger(path, led)
    loaded = load_ledger(path)
    assert ledger_hash(loaded) == digest
    assert loaded["publication_allowed"] is False and loaded["gate0"] == "open"
    assert loaded["checkpoint"]["next_task_id"] == "T1"
    assert "T1" in render_progress(loaded)
    bad = json.loads(path.read_text())
    bad["publication_allowed"] = True
    assert validate_ledger(bad)


def test_dependencies_gate_selection():
    led = _ledger()
    add_task(led, {"id": "T5", "title": "dep", "lane": "muse", "priority": 5,
                   "acceptance_criteria": ["x"], "depends_on": ["T1"]})
    assert select_next(led)["id"] == "T1"


def test_adversarial_bypasses_rejected():
    led = _ledger()
    led["max_attempts"] = 999
    assert validate_ledger(led)
    led = _ledger(); led["forbidden_actions"] = []
    assert validate_ledger(led)
    led = _ledger(); led["tasks"][0]["applicable_gates"] = []
    assert validate_ledger(led)
    with pytest.raises(ValueError):
        add_task(_ledger(), {"id": "X", "title": "x", "lane": "muse",
                             "priority": 1, "state": "completed"})
    with pytest.raises(ValueError):
        add_task(_ledger(), {"id": "X", "title": "x", "lane": "muse",
                             "priority": 1, "quality_gates": {"regression": "passed"}})
    led = _ledger()
    with pytest.raises(ValueError, match="validating"):
        set_gate(led, "T1", "regression", "passed", receipt="r")
    transition(led, "T1", "selected"); transition(led, "T1", "in_progress")
    # single-writer: no next while in progress
    assert select_next(led) is None
    transition(led, "T1", "validating")
    with pytest.raises(ValueError, match="receipt"):
        set_gate(led, "T1", "regression", "passed")
    with pytest.raises(ValueError, match="reviewer"):
        set_gate(led, "T1", "independent_review", "passed", receipt="r")
    with pytest.raises(ValueError, match="unknown lane"):
        select_next(led, lane="nope")


def test_terminal_failure_does_not_mutate():
    led = _ledger()
    transition(led, "T1", "selected"); transition(led, "T1", "quarantined")
    before = led["tasks"][1]["attempts"]
    with pytest.raises(ValueError, match="terminal"):
        record_failure(led, "T1", error="e", root_cause="r", hypothesis="h")
    assert led["tasks"][1]["attempts"] == before
    with pytest.raises(ValueError, match="owner"):
        transition(led, "T1", "pending")
    transition(led, "T1", "pending", owner_authorized=True)
    assert led["tasks"][1]["attempts"] == 0
