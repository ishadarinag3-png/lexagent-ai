"""RC1: request-body size ceiling (DoS bound) on the LexAgent API.

No endpoint accepts uploads and the largest legitimate field is 8,000
characters, so bodies are capped well above any valid payload. Oversized
bodies must be rejected with 413 before authentication or JSON parsing,
whether the size is declared (Content-Length) or streamed chunked.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from lexagent.api import MAX_REQUEST_BODY_BYTES, create_app


def test_oversized_declared_body_rejected_413_before_auth(tmp_settings):
    client = TestClient(create_app(tmp_settings))
    payload = b'{"instruction":"' + b"x" * (MAX_REQUEST_BODY_BYTES + 1) + b'"}'
    r = client.post(
        "/api/chief/ask",
        content=payload,
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 413
    assert r.json()["code"] == "request_body_too_large"


def test_oversized_streamed_body_rejected_413(tmp_settings):
    client = TestClient(create_app(tmp_settings))

    def chunks():
        remaining = MAX_REQUEST_BODY_BYTES + 4096
        while remaining > 0:
            piece = b"x" * min(8192, remaining)
            remaining -= len(piece)
            yield piece

    r = client.post(
        "/api/chief/ask",
        content=chunks(),
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 413
    assert r.json()["code"] == "request_body_too_large"


def test_normal_requests_unaffected(tmp_settings):
    client = TestClient(create_app(tmp_settings))
    # Unauthenticated small body still reaches auth (401, not 413).
    r = client.post("/api/chief/ask", json={"instruction": "run audit"})
    assert r.status_code == 401
    # GETs and health are untouched.
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/agents").json()["count"] == 21
