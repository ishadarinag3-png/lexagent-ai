"""RC1: validation errors must not echo submitted input back to the caller.

FastAPI's default 422 body includes the raw ``input`` value for each error,
so a mistyped login/service request reflects credentials or client PII in
the response (where intermediaries/logs may retain it). Errors must keep
loc/msg/type for usability but never the submitted value or its context.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from lexagent.api import create_app

SECRET = "super-secret-value-12345"


def test_login_validation_error_does_not_echo_input(tmp_settings):
    client = TestClient(create_app(tmp_settings))
    # Wrong type for email forces a validation error carrying the password.
    r = client.post(
        "/api/auth/login",
        json={"email": 12345, "password": SECRET},
    )
    assert r.status_code == 422
    assert SECRET not in r.text
    assert "12345" not in r.text
    detail = r.json()["detail"]
    assert isinstance(detail, list) and detail
    for err in detail:
        assert "input" not in err
        assert "ctx" not in err
        assert "loc" in err and "msg" in err


def test_body_validation_error_does_not_echo_input(tmp_settings):
    client = TestClient(create_app(tmp_settings))
    r = client.post(
        "/api/chief/ask",
        json={"instruction": {"nested": SECRET}},
        headers={"Authorization": "Bearer " + tmp_settings.owner_token},
    )
    assert r.status_code == 422
    assert SECRET not in r.text
    assert r.headers.get("cache-control") == "no-store"


def test_agents_preserved(tmp_settings):
    client = TestClient(create_app(tmp_settings))
    assert client.get("/api/agents").json()["count"] == 21
