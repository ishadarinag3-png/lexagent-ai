from __future__ import annotations

from fastapi.testclient import TestClient

from lexagent.api import create_app


def test_api_preview_vs_owner_rbac_and_pwa_assets(tmp_settings):
    app = create_app(tmp_settings)
    client = TestClient(app)

    # PWA assets load cleanly with security headers.
    r_idx = client.get("/")
    assert r_idx.status_code == 200
    assert "LexAgent AI" in r_idx.text
    assert r_idx.headers.get("x-content-type-options") == "nosniff"
    assert r_idx.headers.get("x-frame-options") == "DENY"
    assert client.get("/manifest.webmanifest").status_code == 200
    assert client.get("/sw.js").status_code == 200
    assert client.get("/icon.svg").status_code == 200

    # Preview read works; privileged writes rejected with 401!
    assert client.get("/api/overview").status_code == 200
    assert client.get("/api/agents").json()["count"] == 21
    assert client.post("/api/chief/ask", json={"instruction": "run audit"}).status_code == 401
    assert client.post("/api/control", json={"mode": "emergency_stop"}).status_code == 401
    assert client.post("/api/memory", json={"namespace": "x", "mem_key": "y", "content": "z"}).status_code == 401

    # Owner Bearer token unlocks privileged endpoints.
    hdr = {"Authorization": f"Bearer {tmp_settings.owner_token}"}
    assert client.get("/api/auth/session", headers=hdr).json()["role"] == "owner"

    run_res = client.post("/api/chief/ask", headers=hdr, json={"instruction": "Audit security and check ₹0 cost budget"})
    assert run_res.status_code == 200
    body = run_res.json()
    # This fixture has no real target checkout or integration credentials. A
    # successful HTTP response must not pretend those specialist checks passed.
    assert body["ok"] is False
    assert body["status"] == "completed_with_issues"
    assert "cybersecurity" in body["selected_agents"]
    assert "independent-auditor" in body["selected_agents"]
    assert body["planning_source"] == "rule_based"
    assert client.post(f"/api/chief/runs/{body['run_id']}/resume").status_code == 401
    assert client.post("/api/chief/runs/missing/resume", headers=hdr).status_code == 404
    # A real local cost-ledger tool and the independent audit can complete.
    cost_run = client.post("/api/chief/ask", headers=hdr, json={"instruction": "Review cost budget"})
    assert cost_run.status_code == 200 and cost_run.json()["ok"] is True

    # Telegram webhook rejects missing/bad secret.
    assert client.post("/api/telegram/webhook", json={"message": {"from": {"id": 99887766}, "text": "/status"}}).status_code == 401
