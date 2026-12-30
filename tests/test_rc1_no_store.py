"""RC1: authenticated/API responses must never be stored by caches.

Previously only /api/auth/ carried Cache-Control: no-store, leaving other
/api/ responses (owner data, task state, errors) cacheable by browsers and
intermediaries. All /api/ responses, including 401/413 errors, must be
no-store; static PWA assets must remain cacheable.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from lexagent.api import MAX_REQUEST_BODY_BYTES, create_app


def test_api_responses_are_no_store(tmp_settings):
    client = TestClient(create_app(tmp_settings))
    for path in ("/api/health", "/api/agents", "/api/auth/session"):
        r = client.get(path)
        assert r.headers.get("cache-control") == "no-store", path


def test_api_error_responses_are_no_store(tmp_settings):
    client = TestClient(create_app(tmp_settings))
    # 401 from auth gate.
    r = client.post("/api/chief/ask", json={"instruction": "run audit"})
    assert r.status_code == 401
    assert r.headers.get("cache-control") == "no-store"
    # 413 from the body-size guard (outermost rejection path).
    payload = b'{"instruction":"' + b"x" * (MAX_REQUEST_BODY_BYTES + 1) + b'"}'
    r = client.post(
        "/api/chief/ask",
        content=payload,
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 413
    assert r.headers.get("cache-control") == "no-store"


def test_static_assets_remain_cacheable_and_agents_preserved(tmp_settings):
    client = TestClient(create_app(tmp_settings))
    r = client.get("/")
    assert r.status_code == 200
    assert r.headers.get("cache-control") != "no-store"
    assert client.get("/api/agents").json()["count"] == 21
