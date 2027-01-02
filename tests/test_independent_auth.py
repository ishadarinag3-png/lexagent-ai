from dataclasses import replace
from datetime import datetime, timedelta, timezone
import pytest
from fastapi.testclient import TestClient
from lexagent.api import create_app
from lexagent.auth_sessions import verify_csrf
from lexagent.security import hash_token


@pytest.mark.parametrize("origin", ["null", "", "http://host", "https://host:81", "https://host:bad",
                                    "https://user@host", "https://host/path", "https://[", "https://host?"])
def test_origin(origin):
    args = dict(host="host", scheme="https", referer=None, origin=origin)
    assert not verify_csrf({"csrf_token": "x"}, "x", **args)
    args.update(origin="https://HOST:443", referer="https://host/settings?q=a")
    assert verify_csrf({"csrf_token": "x"}, "x", **args)
    args.update(referer="http://host/settings")
    assert not verify_csrf({"csrf_token": "x"}, "x", **args)


def test_hosted_credentials(tmp_settings, monkeypatch):
    token = "r" * 40
    s = replace(tmp_settings, read_token_hash=hash_token(token))
    app = create_app(s)
    monkeypatch.setenv("K_SERVICE", "local-test")
    http = TestClient(app)
    https = TestClient(app, base_url="https://testserver")
    headers = {"Authorization": "Bearer " + token}
    path = "/api/service/health"
    assert http.get(path, headers=headers).status_code == 403
    assert http.get("/api/auth/session", headers={"Authorization": "Bearer " + s.owner_token}).status_code == 403
    assert https.get(path, headers=headers).status_code == 401
    monkeypatch.delenv("K_SERVICE")
    expiry = (datetime.now(timezone.utc) + timedelta(minutes=5)).isoformat()
    https = TestClient(create_app(replace(s, read_token_expires_at=expiry)), base_url="https://testserver")
    monkeypatch.setenv("K_SERVICE", "local-test")
    assert https.get(path, headers=headers).status_code == 200


def test_lost_authenticator_recovery_and_trusted_device(tmp_settings):
    app = create_app(tmp_settings)
    phone, lost, recovery = [TestClient(app, base_url="https://testserver") for _ in range(3)]
    login = {"token": tmp_settings.owner_token, "remember_device": True}
    trusted = phone.post("/api/auth/login", json=login, headers={"User-Agent": "iPhone Safari"}).json()
    missing = lost.post("/api/auth/login", json=login).json()
    path = "/api/auth/sessions/" + missing["session"]["id"] + "/revoke"
    old = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    app.state.rt["db"].execute("UPDATE owner_sessions SET created_at=?", (old,))
    headers = {"X-CSRF-Token": trusted["csrf_token"]}
    assert phone.post(path, headers=headers).status_code == 403
    assert phone.post("/api/auth/logout-all", headers=headers).status_code == 403
    assert recovery.post("/api/auth/login", json={"token": "invalid" * 5}).status_code == 401
    fresh = recovery.post("/api/auth/login", json=login).json()
    assert recovery.post(path, headers={"X-CSRF-Token": fresh["csrf_token"]}).status_code == 200
    assert not lost.get("/api/auth/session").json()["authenticated"]
    assert phone.get("/api/auth/session").json()["authenticated"]
    assert recovery.get("/api/auth/session").json()["authenticated"]
