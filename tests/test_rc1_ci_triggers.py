"""RC1: CI must run for combined integration/review draft branches.

Regression guard: PR #14 (base integration/**) had zero check runs because
ci.yml pull_request branches omitted integration/**, and pushes to
integration/** / review/** never triggered CI at all.
"""
from pathlib import Path

CI = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "ci.yml"


def _trigger_branches(section: str) -> str:
    text = CI.read_text(encoding="utf-8")
    start = text.index(f"  {section}:")
    line = next(
        ln for ln in text[start:].splitlines() if "branches:" in ln
    )
    return line


def test_push_triggers_cover_integration_and_review():
    line = _trigger_branches("push")
    assert '"integration/**"' in line
    assert '"review/**"' in line


def test_pull_request_triggers_cover_integration_base():
    line = _trigger_branches("pull_request")
    assert '"integration/**"' in line
    assert '"review/**"' in line


def test_manual_dispatch_and_concurrency():
    text = CI.read_text(encoding="utf-8")
    assert "workflow_dispatch:" in text
    assert "concurrency:" in text
    assert "permissions:\n  contents: read" in text


def test_push_and_pr_runs_dedupe_by_head_branch():
    """Push + PR for same head must share one concurrency group.

    At b7fab2e both events ran full CI (2 check runs, double free minutes)
    because group keyed on github.ref (branch vs refs/pull/N/merge).
    Keying on head_ref/ref_name lets the later PR run cancel the push run;
    main is never cancelled.
    """
    text = CI.read_text(encoding="utf-8")
    assert "group: lexagent-ci-${{ github.head_ref || github.ref_name }}" in text
    assert "cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}" in text


def test_push_triggers_cover_codex_branches():
    line = _trigger_branches("push")
    assert '"codex/**"' in line
