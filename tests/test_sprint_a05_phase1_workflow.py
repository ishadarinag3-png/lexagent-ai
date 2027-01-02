"""Sprint A05 tests: protected Phase 1 workflow guards, zero-generation preflight,
atomic SharedBudgetGuard caps, immutable SHA check, replay protection, and
mandatory reset marker.

Strictly deterministic/mocked (₹0, zero live API calls, sockets blocked by conftest).
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
WF_PATH = REPO_ROOT / ".github" / "workflows" / "phase1-live-activation.yml"
RUNNER_PATH = REPO_ROOT / "scripts" / "phase1-wif-runner.py"


def _load_runner():
    spec = importlib.util.spec_from_file_location("phase1_wif_runner", RUNNER_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_phase1_workflow_preserves_all_security_restrictions():
    wf = WF_PATH.read_text(encoding="utf-8")
    # Manual dispatch only; zero schedules or push triggers.
    assert "workflow_dispatch:" in wf
    assert "schedule:" not in wf
    assert "cron:" not in wf
    assert "\n  push:" not in wf
    assert "\n  pull_request:" not in wf

    # Zero privileged/broad tokens or write scopes.
    assert "secrets.LEXAGENT_OWNER_TOKEN" not in wf
    assert "secrets.LEXAGENT_WORKER_TOKEN" not in wf
    assert "secrets.GEMINI_API_KEY" not in wf
    assert "secrets.LEXAGENT_SMOKE_GEMINI_API_KEY" in wf
    lines = wf.splitlines()
    in_perm = False
    perm_indent = 0
    perm_entries: list[tuple[str, str]] = []
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        if stripped == "permissions:":
            in_perm = True
            perm_indent = indent
            continue
        if in_perm:
            if indent <= perm_indent:
                in_perm = False
            elif ":" in stripped:
                k, v = [part.strip() for part in stripped.split(":", 1)]
                perm_entries.append((k, v))
    assert perm_entries, "expected explicit permissions blocks in workflow"
    for k, v in perm_entries:
        assert not (k == "actions" and v == "write")
        assert not (k == "contents" and v == "write")
        assert v == "read" or (k == "id-token" and v == "write")

    # Preserves repo, public check, exact branch, owner actor, run_attempt==1, environment, and immutable SHA.
    assert "github.repository == 'ishadarinag3-png/lexagent-ai'" in wf
    assert "github.event.repository.private == false" in wf
    assert "refs/heads/review/controlled-civil-activation-20270101" in wf
    assert "github.actor == github.repository_owner" in wf
    assert "github.run_attempt == 1" in wf
    assert wf.count("environment: lexagent-isolated-smoke") == 2
    assert "vars.LEXAGENT_PHASE1_READY == 'true'" in wf
    assert "vars.LEXAGENT_PHASE1_AUTHORIZED_SHA == inputs.expected_sha" in wf
    assert '[[ "$PHASE1_AUTHORIZED_SHA" == "$EXPECTED_SHA" ]]' in wf
    assert '[[ "$GITHUB_SHA" == "$EXPECTED_SHA" ]]' in wf
    assert "for page in range(1, 11):" in wf
    assert "&branch=" not in wf
    assert "except urllib.error.HTTPError" in wf
    assert "across all branches" in wf
    assert "total_count > 1000" in wf
    assert "concurrent phase1_live dispatch detected" in wf
    assert "NOT proof that GitHub variables were reset" in wf
    assert "providers/github-phase1" in wf
    assert "google-github-actions/auth@9f7340860df7cdfaba9f643d21e26ff0024a5e77" in wf
    assert "access_token_lifetime: 300s" in wf
    assert "create_credentials_file: false" in wf
    assert "export_environment_variables: false" in wf
    assert "REPLAY_GUARD_OK" in wf
    assert "LEXAGENT_PHASE1_READY=false" in wf
    assert "actions: read" in wf

    # Existing chief-cloud-agent.yml remains untouched for isolated-smoke.
    chief_wf = (REPO_ROOT / ".github" / "workflows" / "chief-cloud-agent.yml").read_text(encoding="utf-8")
    assert chief_wf.count("id-token: write") == 1


def test_shared_budget_guard_atomic_caps():
    mod = _load_runner()
    g = mod.SharedBudgetGuard(max_calls=3, max_tokens=10_000)
    assert g.reserve(4000) is True
    assert g.reserve(4000) is True
    # Third call pushing over 10,000 tokens must be denied atomically.
    assert g.reserve(2500) is False
    assert g.calls_reserved == 2
    assert g.tokens_reserved == 8000
    assert g.reserve(2000) is True
    # Fourth call denied even with 0 tokens.
    assert g.reserve(0) is False
    assert g.calls_reserved == 3
    assert g.tokens_reserved == 10_000

    # reconcile() tracks actual usage (incl. thinking tokens) and never refunds downward.
    g2 = mod.SharedBudgetGuard(max_calls=3, max_tokens=10_000)
    assert g2.reserve(1000) is True
    g2.reconcile(1000, 400)
    assert g2.tokens_reserved == 1000
    assert g2.tokens_actual == 400
    assert g2.reserve(1000) is True
    g2.reconcile(1000, 1750)
    assert g2.tokens_reserved == 2750
    assert g2.tokens_actual == 2150


def test_preflight_zero_generation_and_fail_closed():
    mod = _load_runner()
    sha = "a" * 40
    base_env = {
        "LEXAGENT_CONFIRMED_FREE_PROJECT_NUMBER": "287835767854",
        "LEXAGENT_SMOKE_MODEL": "gemini-3.5-flash-lite",
        "LEXAGENT_FREE_TIER_ONLY": "true",
        "GEMINI_API_KEY": "AIza_fake_a05_never_leak_0000",
        "LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN": "fake-wif-token-never-leak",
        "EXPECTED_SHA": sha,
        "GITHUB_SHA": sha,
    }
    seen_urls: list[str] = []

    def ok_google_get(url: str, _params: Any):
        seen_urls.append(url)
        if "lookupKey" in url:
            return {
                "parent": "projects/287835767854/locations/global",
                "name": "projects/287835767854/locations/global/keys/k1",
            }
        if "billingInfo" in url:
            return {"billingEnabled": False, "billingAccountName": ""}
        raise AssertionError(f"unexpected URL: {url}")

    def ok_model_get(_key: str):
        return {
            "name": "models/gemini-3.5-flash-lite",
            "version": "3.5-flash-lite-07-2026",
            "supportedGenerationMethods": ["generateContent", "countTokens"],
        }

    ok = mod.run_preflight(base_env, google_get=ok_google_get, model_get=ok_model_get)
    assert ok["ok"] is True
    assert ok["generation_requests_attempted"] == 0
    assert ok["tokens_used"] == 0
    assert ok["billing_enabled"] is False
    assert ok["key_parent_verified"] is True
    assert all("generateContent" not in u for u in seen_urls)
    assert "AIza_fake_a05_never_leak_0000" not in json.dumps(ok)
    assert "fake-wif-token-never-leak" not in json.dumps(ok)

    # Fails closed on wrong SHA, missing WIF token, billing enabled, or missing generateContent.
    assert mod.run_preflight({**base_env, "GITHUB_SHA": "b" * 40}, google_get=ok_google_get, model_get=ok_model_get)["ok"] is False
    assert mod.run_preflight({**base_env, "LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN": ""}, google_get=ok_google_get, model_get=ok_model_get)["ok"] is False
    assert mod.run_preflight(
        base_env,
        google_get=lambda u, p: {"billingEnabled": True, "billingAccountName": ""} if "billingInfo" in u else ok_google_get(u, p),
        model_get=ok_model_get,
    )["ok"] is False
    assert mod.run_preflight(
        base_env,
        google_get=ok_google_get,
        model_get=lambda _k: {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": ["countTokens"]},
    )["ok"] is False


def test_live_runner_blocks_sha_mismatch_stale_readiness_and_marks_unverified_reset(tmp_path: Path):
    mod = _load_runner()
    receipt = tmp_path / "phase1_receipt.json"
    marker = tmp_path / "phase1_reset_marker.json"
    env = {
        "EXPECTED_SHA": "a" * 40,
        "GITHUB_SHA": "c" * 40,
        "GITHUB_RUN_ID": "999",
    }
    out = asyncio.run(mod.run_live(env, receipt_path=receipt, reset_marker_path=marker))
    assert out["ok"] is False
    assert out["status"] == "blocked_immutable_sha_mismatch"
    assert out["requests_used"] == 0
    assert out["readiness_reset_verified"] is False
    assert marker.exists()
    m = json.loads(marker.read_text(encoding="utf-8"))
    assert m["readiness_reset_required"] is True
    assert m["readiness_reset_verified"] is False
    assert "NOT proof" in m["readiness_reset_proof_note"]

    # Matching SHA with stale/forgotten flag bound to an earlier SHA MUST fail closed.
    marker2 = tmp_path / "phase1_reset_marker2.json"
    env_stale = {
        "EXPECTED_SHA": "a" * 40,
        "GITHUB_SHA": "a" * 40,
        "GITHUB_RUN_ID": "1000",
        "LEXAGENT_PHASE1_READY": "true",
        "LEXAGENT_PHASE1_AUTHORIZED_SHA": "d" * 40,
    }
    out_stale = asyncio.run(mod.run_live(env_stale, receipt_path=tmp_path / "r2.json", reset_marker_path=marker2))
    assert out_stale["ok"] is False
    assert out_stale["status"] == "blocked_readiness_not_authorized_for_sha"
    assert out_stale["requests_used"] == 0
    assert out_stale["readiness_reset_verified"] is False
