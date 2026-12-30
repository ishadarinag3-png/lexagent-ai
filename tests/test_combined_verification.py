"""Integration boundaries across the Chief, scoped services and offline adapter."""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.cli import build_runtime
from lexagent.openhands_adapter import V5
from lexagent.security import hash_token


def bearer(value):
    return {"Authorization": f"Bearer {value}"}


@pytest.fixture
def combined(tmp_settings, monkeypatch):
    monkeypatch.setenv("LEXAGENT_OPENHANDS_MODE", "offline")
    read = "test-only-lexagent-status-read"
    worker = "test-only-lexagent-actions-worker"
    settings = replace(
        tmp_settings,
        allow_preview=False,
        read_token_hash=hash_token(read),
        worker_token_hash=hash_token(worker),
    )
    return (
        TestClient(create_app(settings)),
        bearer(read),
        bearer(worker),
        bearer(settings.owner_token),
    )


def test_v5_scoped_contract(combined):
    client, read, worker, owner = combined
    paths = {
        "health": {"ok", "name", "version", "mode"},
        "agents": {"id", "number", "name", "department", "role"},
        "tasks": {
            "id",
            "assigned_agent",
            "status",
            "created_at",
            "updated_at",
            "completed_at",
        },
        "runs": {"id", "status", "created_at", "completed_at"},
    }
    request = client.post(
        "/api/chief/cloud/dispatch",
        headers=owner,
        json={"instruction": "Offline test fixture only"},
    )
    assert request.status_code == 200
    for name, keys in paths.items():
        url = f"/api/service/{name}"
        for denied in ({}, worker):
            assert client.get(url, headers=denied).status_code == 401
        result = client.get(url, headers=read).json()
        rows = [result] if name == "health" else result[name]
        assert rows and all(set(row) == keys for row in rows)
        if name == "agents":
            assert len({a["id"] for a in rows}) == result["count"] == 21
    assert (
        client.get("/api/cloud/budget", headers=worker).json()["free_tier_only"] is True
    )
    assert client.get("/api/cloud/budget", headers=read).status_code == 401


def test_offline_approval_is_owner_only_and_single_use(combined):
    client, read, worker, owner = combined
    proposal = {"repository": V5, "revision": "b" * 40}
    url = "/api/chief/openhands"
    aid = client.post(url, headers=owner, json=proposal).json()["approval_id"]
    decision = f"/api/approvals/{aid}/decide"
    for denied in (read, worker):
        assert client.post(url, headers=denied, json=proposal).status_code == 401
        assert (
            client.post(
                decision, headers=denied, json={"decision": "approved"}
            ).status_code
            == 401
        )
        assert client.post(f"{url}/{aid}/cancel", headers=denied).status_code == 401
    for status in (200, 409):
        assert (
            client.post(
                decision, headers=owner, json={"decision": "approved"}
            ).status_code
            == status
        )
    assert client.get(f"{url}/{aid}", headers=owner).json()["live_budget_usd"] == 0


def test_stop_and_resume_do_not_cross_run_types(combined):
    client, _, worker, owner = combined
    route = "/api/chief/cloud/dispatch"
    payload = {"instruction": "Offline test fixture only"}
    rid = client.post(route, headers=owner, json=payload).json()["run_id"]
    assert (
        client.post(f"/api/chief/runs/{rid}/resume", headers=owner).status_code == 404
    )
    assert (
        client.post(
            "/api/control", headers=owner, json={"mode": "emergency_stop"}
        ).status_code
        == 200
    )
    assert client.post(route, headers=owner, json=payload).status_code == 409
    assert (
        client.post(
            f"/api/cloud/runs/{rid}/claim",
            headers=worker,
            json={"worker_id": "offline-worker"},
        ).status_code
        == 409
    )
    assert (
        client.post(f"/api/cloud/runs/{rid}/resume", headers=owner).status_code == 409
    )
    assert (
        client.post(f"/api/cloud/runs/{rid}/cancel", headers=owner).status_code == 200
    )


def test_reject_other_academy_before_runtime(tmp_settings):
    with pytest.raises(RuntimeError, match="V5"):
        build_runtime(replace(tmp_settings, target_repo="legacy/V4"))
