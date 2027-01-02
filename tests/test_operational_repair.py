"""Regression tests for Final Operational Repair Sprint:
- gh CLI absence guard in check_github_actions()
- health-check DAG decoupling from missing V5 target repository
- transitive root-cause diagnostics & mission_reply rendering
- unprovisioned durable budget authority no longer blocks /api/models or /api/models/setup with 409
  while dispatch/budget execution routes remain strictly fail-closed 409
- PR #42 manual-only workflow safeguard preserved
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.chief import ChiefSupervisor
from lexagent.cli import build_runtime
from lexagent.config import Settings
from lexagent.durable_execution import ExecutionDenied
from lexagent.mission_reply import mission_reply


def _make_settings(tmp_path: Path, **overrides) -> Settings:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return Settings(
        data_dir=data_dir,
        target_repo_path=tmp_path / "missing-v5-repo",
        owner_token="repair-sprint-owner-token-1234567890",
        allow_preview=False,
        free_tier_only=True,
        **overrides,
    )


def test_check_github_actions_missing_gh_never_crashes(tmp_path: Path) -> None:
    rt = build_runtime(_make_settings(tmp_path))
    with patch("lexagent.integrations.shutil.which", return_value=None):
        res_gh = rt["integrations"].check_github()
        res_act = rt["integrations"].check_github_actions()
    assert res_gh["integration_id"] == "github"
    assert res_gh["status"] == "missing_cli"
    assert res_act["integration_id"] == "github_actions"
    assert res_act["status"] == "missing_cli"
    assert res_act["details"]["gh_cli_available"] is False
    assert "gh CLI not installed" in res_act["details"]["note"]


def test_dev_tools_list_and_pr_create_without_gh(tmp_path: Path) -> None:
    import subprocess

    s = _make_settings(tmp_path)
    # Create a real local bare origin + working clone so commit/push runs with git while gh is absent.
    origin_dir = tmp_path / "origin.git"
    wt_dir = tmp_path / "wt"
    subprocess.run(["git", "init", "--bare", str(origin_dir)], check=True, capture_output=True)
    subprocess.run(["git", "clone", str(origin_dir), str(wt_dir)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(wt_dir), "config", "user.email", "test@example.com"], check=True)
    subprocess.run(["git", "-C", str(wt_dir), "config", "user.name", "LexAgent Test"], check=True)
    subprocess.run(["git", "-C", str(wt_dir), "checkout", "-b", "fix/no-gh-test"], check=True, capture_output=True)
    sample = wt_dir / "note.txt"
    sample.write_text("safe test line\n", encoding="utf-8")

    rt = build_runtime(s)
    real_which = __import__("shutil").which

    def fake_which(cmd: str, *args, **kwargs):
        return None if cmd == "gh" else real_which(cmd, *args, **kwargs)

    with patch("lexagent.dev_tools.shutil.which", side_effect=fake_which):
        listed = rt["dev"].list_github_prs_and_runs()
        pr_res = rt["dev"].commit_and_open_pr(
            wt_dir,
            branch_name="fix/no-gh-test",
            commit_message="test: branch commit without gh",
            pr_title="Test PR without gh",
            pr_body="Safe local bare-origin test.",
            base_branch="main",
            files=["note.txt"],
            draft=True,
        )

    assert listed["status"] == "missing_cli"
    assert listed["gh_cli_available"] is False
    assert listed["prs"] == []
    assert listed["runs"] == []
    assert any("gh CLI" in e for e in listed["errors"])

    assert pr_res["ok"] is False
    assert pr_res["status"] == "missing_cli"
    assert pr_res["step"] == "gh_pr_create"
    assert pr_res["gh_cli_available"] is False
    assert "gh CLI" in pr_res["error"]


def test_health_security_plan_decouples_missing_repo_from_independent_checks(tmp_path: Path) -> None:
    rt = build_runtime(_make_settings(tmp_path))
    plan = rt["chief"].plan_instruction("Run website health check and security audit")
    by_key = {t["key"]: t for t in plan["tasks"]}
    # Website health + security audit without dev keywords must NOT drag in doomed map_repo -> perf cascade
    assert "arch" not in by_key
    assert "perf" not in by_key
    assert by_key["int"]["depends_on"] == []
    assert by_key["fsint"]["depends_on"] == []
    assert by_key["db"]["depends_on"] == []
    assert by_key["sec"]["depends_on"] == []

    # When explicit dev keywords ARE present, devops_readiness still runs independently of arch
    dev_plan = rt["chief"].plan_instruction("Audit repository code, performance, and CI workflows")
    dev_by_key = {t["key"]: t for t in dev_plan["tasks"]}
    assert dev_by_key["arch"]["depends_on"] == []
    assert dev_by_key["devops"]["depends_on"] == []


def test_root_cause_diagnostics_traces_transitive_dependents() -> None:
    # Mirrors real Firestore run_53e6affe2c8f failure shape
    tasks = [
        {
            "id": "tsk_arch",
            "agent": "software-architect",
            "title": "Map target repository architecture",
            "status": "failed",
            "attempts": 3,
            "depends_on": [],
            "error": "Target repository not found at /home/antigravity/ishadarinag3-png/crimimal-law-updation-v5-antigravity",
        },
        {
            "id": "tsk_perf",
            "agent": "performance-optimizer",
            "title": "Inspect repository size and hotspots",
            "status": "blocked",
            "attempts": 0,
            "depends_on": ["tsk_arch"],
            "error": "Upstream dependency failed or was cancelled.",
        },
        {
            "id": "tsk_fe",
            "agent": "frontend-dev",
            "title": "Inspect frontend screens and routes",
            "status": "blocked",
            "attempts": 0,
            "depends_on": ["tsk_arch"],
            "error": "Upstream dependency failed or was cancelled.",
        },
        {
            "id": "tsk_ux",
            "agent": "ui-ux-designer",
            "title": "Review mobile UX, palette, and accessibility",
            "status": "blocked",
            "attempts": 0,
            "depends_on": ["tsk_fe"],
            "error": "Upstream dependency failed or was cancelled.",
        },
        {
            "id": "tsk_mon",
            "agent": "website-monitor",
            "title": "Check live integration statuses",
            "status": "failed",
            "attempts": 3,
            "depends_on": [],
            "error": "[Errno 2] No such file or directory: 'gh'",
        },
        {
            "id": "tsk_fs",
            "agent": "fullstack-integrator",
            "title": "Check end-to-end integration wiring",
            "status": "blocked",
            "attempts": 0,
            "depends_on": ["tsk_mon"],
            "error": "Upstream dependency failed or was cancelled.",
        },
        {
            "id": "tsk_db",
            "agent": "database-engineer",
            "title": "SQLite & audit-chain integrity check",
            "status": "completed",
            "attempts": 1,
            "depends_on": [],
            "error": "",
        },
    ]
    diag = ChiefSupervisor.build_failure_diagnostics(tasks)
    assert diag["root_failure_count"] == 2
    assert diag["blocked_count"] == 4
    by_agent = {r["agent"]: r for r in diag["root_failures"]}
    arch_deps = {d["agent"] for d in by_agent["software-architect"]["affected_dependents"]}
    assert arch_deps == {"performance-optimizer", "frontend-dev", "ui-ux-designer"}
    assert "V5" in by_agent["software-architect"]["recommended_repair"]
    assert "gh CLI" in by_agent["website-monitor"]["recommended_repair"]

    reply = mission_reply({
        "status": "completed_with_issues",
        "completed": 1,
        "total_tasks": 7,
        "diagnostics": diag,
        "tasks": tasks,
    })
    assert "Root cause — Software Architecture Agent" in reply
    assert "Performance Optimization Agent" in reply
    assert "UI/UX Design Agent" in reply
    assert "Recommended repair:" in reply
    assert "No such file or directory: 'gh'" in reply


def test_unprovisioned_durable_authority_allows_model_setup_read_but_blocks_dispatch(tmp_path: Path) -> None:
    s = _make_settings(
        tmp_path,
        state_firestore_project_id="dummy-proj",
        state_firestore_database_id="dummy-db",
    )

    class _FakeSync:
        base_url = "https://firestore.example/v1/projects/dummy-proj/databases/dummy-db/documents"

        def collection_name(self, t: str) -> str:
            return f"lex_{t}"

        def _doc_path(self, t: str, k: str) -> str:
            return f"projects/dummy-proj/databases/dummy-db/documents/lex_{t}/{k}"

        def _headers(self) -> dict:
            return {}

        class _Client:
            def get(self, *_a, **_kw):
                return httpx.Response(404)

            def post(self, *_a, **_kw):
                return httpx.Response(404)

        _client = _Client()

        def list_rows(self, _table: str):
            return []

        def hydrate_db(self, _db):
            return {"ok": True, "hydrated": 0}

        def push_single_latest(self, *_a, **_kw):
            return None

        def pull_if_available(self, *_a, **_kw):
            return {"ok": True, "pulled": 0}

        def push_all(self, *_a, **_kw):
            return {"ok": True, "pushed": 0}

    with patch("lexagent.cli.FirestoreSync", return_value=_FakeSync()):
        app = create_app(s)
    client = TestClient(app)
    hdr = {"Authorization": f"Bearer {s.owner_token}"}

    r_models = client.get("/api/models", headers=hdr)
    assert r_models.status_code == 200
    assert r_models.json()["cloud_budget"]["durable_initialized"] is False
    assert r_models.json()["budget_authorized_today"] is False

    r_setup = client.get("/api/models/setup", headers=hdr)
    assert r_setup.status_code == 200
    assert r_setup.json()["budget_authorized_today"] is False

    r_runs = client.get("/api/cloud/runs", headers=hdr)
    assert r_runs.status_code == 200
    assert r_runs.json()["budget"]["durable_initialized"] is False
    assert r_runs.json()["runs"] == []

    # Execution dispatch MUST remain fail-closed 409 when durable authority is missing!
    r_disp = client.post(
        "/api/chief/cloud/dispatch",
        headers=hdr,
        json={"instruction": "Run check", "mode": "queued"},
    )
    assert r_disp.status_code == 409


def test_pr42_manual_only_workflow_safeguards_preserved() -> None:
    wf_path = Path(__file__).resolve().parent.parent / ".github" / "workflows" / "chief-cloud-agent.yml"
    content = wf_path.read_text(encoding="utf-8")
    assert "schedule:" not in content
    assert "cron:" not in content
    assert "workflow_dispatch:" in content
    assert "github.event_name == 'workflow_dispatch' && github.ref == 'refs/heads/main'" in content
    assert "INPUT_RUN_ID" in content
