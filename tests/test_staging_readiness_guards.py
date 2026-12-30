"""Regression guards for staging isolation, worker-token-only auth, and bound worker identity."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest
from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.cloud_worker import CloudBridgeClient, execute_cloud_run
from lexagent.durable_budget import DurableBudget
from lexagent.durable_execution import DurableExecution
from lexagent.durable_owner_sessions import DurableOwnerSessions
from lexagent.firestore_sync import FirestoreSync, validate_collection_prefix
from lexagent.security import hash_token


def test_require_worker_rejects_owner_token(tmp_settings):
    worker_tok = "worker-only-token-" + "w" * 24
    s = tmp_settings.__class__(**{**tmp_settings.__dict__, "worker_token_hash": hash_token(worker_tok)})
    client = TestClient(create_app(s), base_url="https://testserver")
    owner_hdr = {"Authorization": f"Bearer {s.owner_token}"}
    worker_hdr = {"Authorization": f"Bearer {worker_tok}"}

    assert client.get("/api/cloud/queue/next", headers=owner_hdr).status_code == 401
    assert client.get("/api/cloud/budget", headers=owner_hdr).status_code == 401
    assert client.post("/api/cloud/runs/run-1/claim", json={"worker_id": "gha-staging-worker"}, headers=owner_hdr).status_code == 401
    assert client.get("/api/cloud/queue/next", headers=worker_hdr).status_code == 200


@pytest.mark.asyncio
async def test_cloud_worker_refuses_owner_token_fallback(tmp_settings, monkeypatch):
    monkeypatch.setenv("LEXAGENT_APP_URL", "https://lexagent-ai-staging-fixture.run.app")
    monkeypatch.delenv("LEXAGENT_WORKER_TOKEN", raising=False)
    monkeypatch.setenv("LEXAGENT_OWNER_TOKEN", tmp_settings.owner_token)
    out = await execute_cloud_run(run_id="cloud_test123", mode="test_all_21", settings=tmp_settings)
    assert out["ok"] is False
    assert out["status"] == "blocked_worker_token_missing"


@pytest.mark.asyncio
async def test_cloud_worker_validates_and_uses_bound_worker_id(tmp_settings, monkeypatch):
    worker_tok = "worker-bound-token-" + "b" * 24
    s = tmp_settings.__class__(**{**tmp_settings.__dict__, "worker_token_hash": hash_token(worker_tok)})
    monkeypatch.setenv("LEXAGENT_WORKER_CREDENTIAL_BINDINGS", json.dumps({hash_token(worker_tok): "gha-staging-worker"}))
    monkeypatch.setenv("LEXAGENT_WORKER_ID", "bad worker id!")
    bad = await execute_cloud_run(run_id="cloud_test123", mode="queued", settings=s)
    assert bad["ok"] is False
    assert bad["status"] == "blocked_invalid_worker_id"

    seen_workers: list[str] = []
    app = create_app(s)
    client = TestClient(app, base_url="https://testserver")

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/claim"):
            seen_workers.append(json.loads(req.content)["worker_id"])
            res = client.post(req.url.path, headers=dict(req.headers), content=req.content)
            return httpx.Response(res.status_code, content=res.content, headers=dict(res.headers))
        return httpx.Response(404)

    bridge = CloudBridgeClient(
        "https://lexagent-ai-staging-fixture.run.app",
        worker_tok,
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    monkeypatch.setenv("LEXAGENT_WORKER_ID", "gha-staging-worker")
    with patch("lexagent.cloud_worker.budget_denial", return_value=None):
        await execute_cloud_run(run_id="cloud_missing", mode="queued", settings=s, bridge=bridge)
    assert seen_workers == ["gha-staging-worker"]

    # Wrong bound ID is still rejected fail-closed with 403 by the server
    wrong = client.post(
        "/api/cloud/runs/cloud_missing/claim",
        headers={"Authorization": f"Bearer {worker_tok}"},
        json={"worker_id": "gha-other-worker"},
    )
    assert wrong.status_code == 403


def test_firestore_collection_prefix_isolation(tmp_settings, monkeypatch):
    assert validate_collection_prefix("lex_") == "lex_"
    assert validate_collection_prefix("lex_stg_") == "lex_stg_"
    for bad in ("prod_", "evil_stg_", "lex_../x_", "LEX_STG_", "lex_stg"):
        with pytest.raises(ValueError):
            validate_collection_prefix(bad)

    s = tmp_settings.__class__(
        **{
            **tmp_settings.__dict__,
            "state_firestore_project_id": "intelligent-cosine-kghtt",
            "state_firestore_database_id": "lexagent-ai-db",
        }
    )
    monkeypatch.setenv("LEXAGENT_ENVIRONMENT", "staging")
    monkeypatch.delenv("LEXAGENT_STATE_COLLECTION_PREFIX", raising=False)
    with pytest.raises(RuntimeError, match="production 'lex_'"):
        FirestoreSync.from_settings(s)

    monkeypatch.setenv("LEXAGENT_STATE_COLLECTION_PREFIX", "lex_stg_")
    fs = FirestoreSync.from_settings(s)
    assert fs is not None
    assert fs.collection_name("execution_control") == "lex_stg_execution_control"
    assert "/documents/lex_stg_budget_authority/2026-12-30" in fs._doc_path("budget_authority", "2026-12-30")
    assert "/documents/lex_stg_owner_device_authority/v1" in fs._doc_path("owner_device_authority", "v1")
    # Ensure durable modules all honor the staging prefix
    seen_paths: list[str] = []

    class _CapClient:
        def get(self, url, headers=None, params=None):
            seen_paths.append(url)
            return httpx.Response(404)

    fs._client = _CapClient()  # type: ignore[assignment]
    fs._token_provider = lambda: "fixture"
    DurableBudget(fs, s).snapshot()
    try:
        DurableExecution(fs, s).control()
    except Exception:
        pass
    DurableOwnerSessions(fs, s).resolve_session("lxs_" + "a" * 48)
    assert any("/lex_stg_budget_authority/" in p for p in seen_paths)
    assert any("/lex_stg_execution_control/" in p for p in seen_paths)
    assert any("/lex_stg_owner_device_authority/" in p for p in seen_paths)
    assert not any("/lex_budget_authority/" in p or "/lex_execution_control/" in p or "/lex_owner_device_authority/" in p for p in seen_paths)


def test_workflows_have_no_owner_token_fallback_and_staging_blocks_prod():
    wf_dir = Path(__file__).resolve().parent.parent / ".github" / "workflows"
    for yml in sorted(wf_dir.glob("*.yml")):
        text = yml.read_text(encoding="utf-8")
        assert "secrets.LEXAGENT_OWNER_TOKEN" not in text, f"{yml.name} must not fall back to LEXAGENT_OWNER_TOKEN"

    staging = (wf_dir / "staging-verify.yml").read_text(encoding="utf-8")
    assert "schedule:" not in staging
    assert "environment: staging" in staging
    assert "vars.STAGING_APP_URL" in staging
    assert "secrets.STAGING_WORKER_TOKEN" in staging
    assert "lexagent-ai-626961294297.asia-southeast1.run.app" in staging
    assert "lexagent-ai-yx4bttgxnq-as.a.run.app" in staging
    assert "LEXAGENT_WORKER_ID" in staging
