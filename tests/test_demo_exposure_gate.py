"""Approval-gate regressions for proposed public exposure of draft curriculum data."""

from __future__ import annotations

import subprocess
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from lexagent.chief import ChiefSupervisor
from lexagent.config import Settings
from lexagent.db import Database
from lexagent.dev_tools import DevWorkspace
from lexagent.integrations import IntegrationManager
from lexagent.legal_research import LegalResearchEngine
from lexagent.memory import MemoryStore
from lexagent.model_router import ModelRouter
from lexagent.queue import TaskQueue
from lexagent.website_mission import (
    MISSIONS,
    MISSION_ID,
    mission_plan,
)

DEMO_MISSION_ID = "v5-demo-data-module-v1"
EXPECTED_GATE_ERROR = (
    "Explicit owner approval required before proposing public exposure of draft curriculum data."
)


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True)


@pytest.fixture
def demo_chief(tmp_path: Path):
    repo = tmp_path / "v5"
    (repo / "lib").mkdir(parents=True)
    (repo / "app").mkdir()
    (repo / "public" / "demo").mkdir(parents=True)
    (repo / "tests" / "unit").mkdir(parents=True)
    (repo / "middleware.ts").write_text(
        "const BLOCKED_PATHS = [\n  /^\\/demo\\/vercel\\.json$/i,\n  /^\\/demo\\/data\\.mjs$/i,\n];\n",
        encoding="utf-8",
    )
    (repo / "public" / "demo" / "index.html").write_text("<p>demo</p>\n", encoding="utf-8")
    (repo / "app" / "page.tsx").write_text('<a href="/demo/index.html">d</a>\n', encoding="utf-8")
    (repo / "package.json").write_text('{"name":"v5-test","scripts":{}}', encoding="utf-8")
    _git(repo, "init", "-q", "-b", "commercial-launch")
    _git(repo, "config", "user.email", "test@example.com")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "fixture")

    settings = Settings(
        data_dir=tmp_path / "data",
        target_repo_path=repo,
        owner_token="lex_test_owner_token_1234567890",
        allow_preview=True,
    )
    settings.ensure_dirs()
    db = Database(settings.db_path)
    queue = TaskQueue(db)
    dev = DevWorkspace(settings)
    chief = ChiefSupervisor(
        settings,
        db,
        MemoryStore(db),
        queue,
        ModelRouter(settings, db),
        dev,
        LegalResearchEngine(settings, db),
        IntegrationManager(settings, db, dev),
    )
    return chief, db, queue, dev, repo


def test_catalog_public_exposure_approval_flags():
    by_id = {m.id: m for m in MISSIONS}
    assert by_id[DEMO_MISSION_ID].requires_public_exposure_approval is True
    assert by_id[MISSION_ID].requires_public_exposure_approval is False


def test_mission_plan_marks_only_demo_pr_as_requiring_approval():
    demo_plan = mission_plan("Repair the demo data module on my website")
    demo_by_key = {t["key"]: t for t in demo_plan["tasks"]}
    assert demo_by_key["pr"]["kind"] == "mission_pr"
    assert demo_by_key["pr"]["requires_approval"] is True
    assert isinstance(demo_by_key["pr"].get("approval_reason"), str)
    assert demo_by_key["pr"]["approval_reason"].strip() != ""
    assert "draft curriculum" in demo_by_key["pr"]["approval_reason"].lower()
    for key, task in demo_by_key.items():
        if key != "pr":
            assert not task.get("requires_approval", False), key

    seo_plan = mission_plan(f"Run {MISSION_ID} now")
    for task in seo_plan["tasks"]:
        assert not task.get("requires_approval", False), task["key"]


@pytest.mark.asyncio
@pytest.mark.parametrize("approval_status", [None, "none", "pending", "rejected", "other"])
async def test_demo_mission_pr_handler_refuses_without_owner_approval(demo_chief, approval_status):
    chief, _, _, dev, _ = demo_chief
    mock_pr = MagicMock(return_value={"ok": True, "pr_url": "https://example.invalid/pr/1"})
    dev.commit_and_open_pr = mock_pr

    task = {"assigned_agent": "devops-deployment", "input": {"mission": DEMO_MISSION_ID}}
    if approval_status is not None:
        task["approval_status"] = approval_status

    # Refuses even before checking for a worktree.
    res_no_wt = await chief._custom_handlers["mission_pr"](task)
    assert res_no_wt == {
        "ok": False,
        "retryable": False,
        "approval_required": True,
        "error": EXPECTED_GATE_ERROR,
    }
    mock_pr.assert_not_called()

    # Refuses even when repair has already created a worktree.
    assert (await chief._custom_handlers["mission_inspect"](task))["ok"]
    assert (await chief._custom_handlers["mission_repair"](task))["ok"]
    res_with_wt = await chief._custom_handlers["mission_pr"](task)
    assert res_with_wt == {
        "ok": False,
        "retryable": False,
        "approval_required": True,
        "error": EXPECTED_GATE_ERROR,
    }
    mock_pr.assert_not_called()


@pytest.mark.asyncio
async def test_demo_mission_pr_handler_allows_when_approved(demo_chief):
    chief, _, _, dev, _ = demo_chief
    mock_pr = MagicMock(return_value={"ok": True, "pr_url": "https://example.invalid/pr/1"})
    dev.commit_and_open_pr = mock_pr

    task = {
        "assigned_agent": "devops-deployment",
        "input": {"mission": DEMO_MISSION_ID},
        "approval_status": "approved",
    }
    assert (await chief._custom_handlers["mission_inspect"](task))["ok"]
    assert (await chief._custom_handlers["mission_repair"](task))["ok"]
    res = await chief._custom_handlers["mission_pr"](task)
    assert res["ok"] is True
    mock_pr.assert_called_once()


@pytest.mark.asyncio
async def test_seo_mission_pr_handler_does_not_require_exposure_approval(demo_chief):
    chief, _, _, dev, repo = demo_chief
    mock_pr = MagicMock(return_value={"ok": True, "pr_url": "https://example.invalid/pr/2"})
    dev.commit_and_open_pr = mock_pr
    wt = dev.create_worktree("lexagent/seo-test", "HEAD")
    # Trigger mission state worktree via inspect/repair stubbing on a demo-free path:
    # use the SEO repair? We can write a minimal valid seo.ts in the fixture first.
    (repo / "lib" / "seo.ts").write_text(
        "export function getCanonicalSiteUrl(\n"
        "  env: Record<string, string | undefined> = process.env\n"
        "): string {\n"
        "  const raw = env.APP_URL?.trim();\n"
        "  if (raw) {\n"
        "    try {\n"
        "      const parsed = new URL(raw);\n"
        "      if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {\n"
        "        return parsed.origin;\n"
        "      }\n"
        "    } catch {\n"
        "      // fall through\n"
        "    }\n"
        "  }\n"
        "  return 'http://127.0.0.1:8080';\n"
        "}\n",
        encoding="utf-8",
    )
    _git(repo, "add", "lib/seo.ts")
    _git(repo, "commit", "-qm", "seo")
    del wt

    task = {"assigned_agent": "devops-deployment", "input": {"mission": MISSION_ID}}
    assert (await chief._custom_handlers["mission_inspect"](task))["ok"]
    assert (await chief._custom_handlers["mission_repair"](task))["ok"]
    res = await chief._custom_handlers["mission_pr"](task)
    assert res["ok"] is True
    mock_pr.assert_called_once()


def test_admit_supervised_run_propagates_requires_approval_and_creates_approval_row(demo_chief):
    _, db, queue, _, _ = demo_chief
    plan = mission_plan("Repair the demo data module on my website")
    stamp = db.get_control_mode()["updated_at"]
    assert queue.admit_supervised_run(
        run_id="run_demo_1",
        instruction="Repair the demo data module on my website",
        initiated_by="owner",
        source="api",
        plan=plan,
        planning_source="catalog",
        llm_note="",
        control_stamp=stamp,
    )

    tasks = {t["idempotency_key"].split(":")[-1]: t for t in queue.list_tasks(parent_id="run_demo_1")}
    pr_task = tasks["pr"]
    assert pr_task["requires_approval"] is True
    assert pr_task["status"] == "awaiting_approval"
    assert pr_task["approval_status"] == "pending"

    for key, task in tasks.items():
        if key != "pr":
            assert task["requires_approval"] is False
            assert task["approval_status"] == "none"
            assert task["status"] in {"queued", "pending"}

    approvals = queue.list_approvals(status="pending")
    assert len(approvals) == 1
    apr = approvals[0]
    assert apr["task_id"] == pr_task["id"]
    assert apr["action_type"] == "mission_pr"
    assert apr["requested_by"] == "devops-deployment"
    assert apr["rationale"] == next(t["approval_reason"] for t in plan["tasks"] if t["key"] == "pr")

    # Even if qa & sec are completed, pr must not become ready until approved.
    for dep_key in ("arch", "inspect", "repair", "integrate", "qa", "sec"):
        db.execute("UPDATE tasks SET status='completed', result_json='{\"ok\":true}' WHERE id=?", (tasks[dep_key]["id"],))
    assert queue.ready_tasks(parent_id="run_demo_1") == []

    # Enqueue event reflects requires_approval=True for pr.
    evt = db.query_one(
        "SELECT details_json FROM execution_events WHERE task_id=? AND event_type='task_enqueued'",
        (pr_task["id"],),
    )
    assert evt is not None and '"requires_approval": true' in evt["details_json"]
    assert db.verify_event_chain()["ok"]

    # SEO mission creates zero approval rows.
    seo_plan = mission_plan(f"Run {MISSION_ID} now")
    stamp = db.get_control_mode()["updated_at"]
    assert queue.admit_supervised_run(
        run_id="run_seo_1",
        instruction=f"Run {MISSION_ID} now",
        initiated_by="owner",
        source="api",
        plan=seo_plan,
        planning_source="catalog",
        llm_note="",
        control_stamp=stamp,
    )
    assert len(queue.list_approvals()) == 1


def test_admit_supervised_run_validates_approval_fields_and_rolls_back_atomically(demo_chief):
    _, db, queue, _, _ = demo_chief
    plan = mission_plan("Repair the demo data module on my website")
    stamp = db.get_control_mode()["updated_at"]

    bad_bool = {**plan, "tasks": [dict(t) for t in plan["tasks"]]}
    bad_bool["tasks"][6]["requires_approval"] = "false"
    with pytest.raises(ValueError):
        queue.admit_supervised_run(
            run_id="run_bad_1", instruction="x", initiated_by="owner", source="api",
            plan=bad_bool, planning_source="catalog", llm_note="", control_stamp=stamp,
        )

    bad_reason = {**plan, "tasks": [dict(t) for t in plan["tasks"]]}
    bad_reason["tasks"][6]["approval_reason"] = 123
    with pytest.raises(ValueError):
        queue.admit_supervised_run(
            run_id="run_bad_2", instruction="x", initiated_by="owner", source="api",
            plan=bad_reason, planning_source="catalog", llm_note="", control_stamp=stamp,
        )

    db.execute(
        "CREATE TRIGGER fail_approval_insert BEFORE INSERT ON approvals "
        "BEGIN SELECT RAISE(ABORT, 'fixture'); END"
    )
    with pytest.raises(Exception):
        queue.admit_supervised_run(
            run_id="run_rollback", instruction="x", initiated_by="owner", source="api",
            plan=plan, planning_source="catalog", llm_note="", control_stamp=stamp,
        )
    for table in ("runs", "tasks", "approvals", "agent_messages", "execution_events"):
        assert db.query_one(f"SELECT count(*) AS n FROM {table}")["n"] == 0, table


@pytest.mark.asyncio
async def test_demo_mission_pauses_at_pr_then_proceeds_only_after_owner_approval(demo_chief):
    chief, db, queue, dev, _ = demo_chief
    mock_pr = MagicMock(return_value={"ok": True, "pr_url": "https://example.invalid/pr/99"})
    dev.commit_and_open_pr = mock_pr

    async def ok_qa(task):
        return {"ok": True, "mode": "deterministic"}

    chief.register_custom_handler("mission_qa", ok_qa)

    first = await chief.execute_instruction("Repair the demo data module on my website")
    assert first["ok"] is False
    assert first["status"] == "incomplete"
    mock_pr.assert_not_called()

    by_agent = {t["agent"]: t for t in first["tasks"]}
    assert by_agent["devops-deployment"]["status"] == "awaiting_approval"
    assert by_agent["independent-auditor"]["status"] == "pending"

    approvals = queue.list_approvals(status="pending")
    assert len(approvals) == 1
    queue.decide_approval(approvals[0]["id"], "approved", "owner", "Reviewed public exposure")

    resumed = await chief.resume_run(first["run_id"])
    assert resumed["ok"] is True, resumed
    assert resumed["status"] == "completed"
    mock_pr.assert_called_once()
    assert db.verify_event_chain()["ok"]


@pytest.mark.asyncio
async def test_demo_mission_reject_cancels_pr_and_auditor_sees_it(demo_chief):
    chief, db, queue, dev, _ = demo_chief
    mock_pr = MagicMock(return_value={"ok": True, "pr_url": "https://example.invalid/pr/100"})
    dev.commit_and_open_pr = mock_pr

    async def ok_qa(task):
        return {"ok": True, "mode": "deterministic"}

    chief.register_custom_handler("mission_qa", ok_qa)

    first = await chief.execute_instruction("Repair the demo data module on my website")
    assert first["status"] == "incomplete"
    approvals = queue.list_approvals(status="pending")
    queue.decide_approval(approvals[0]["id"], "rejected", "owner", "Keep draft curriculum private")

    resumed = await chief.resume_run(first["run_id"])
    assert resumed["ok"] is False
    mock_pr.assert_not_called()
    by_agent = {t["agent"]: t for t in resumed["tasks"]}
    assert by_agent["devops-deployment"]["status"] == "cancelled"
    assert by_agent["independent-auditor"]["status"] == "completed"
    assert by_agent["independent-auditor"]["result"]["verdict"] == "issues_flagged"
    assert db.verify_event_chain()["ok"]
