"""RC1: unhandled errors must return a generic, header-hardened 500.

Starlette's default ServerErrorMiddleware sits outside the security-header
middleware, so an unexpected exception in any endpoint currently returns a
bare plain-text 500 with no nosniff/CSP/no-store headers. The response must
never carry the exception message (which may embed credentials, paths or
client data) and must keep the same hardening as ordinary API responses.
"""
from __future__ import annotations

from fastapi.testclient import TestClient

from lexagent.api import create_app

SECRET = "rc1-internal-secret-marker-7f3a"


def _client_with_boom(tmp_settings):
    app = create_app(tmp_settings)

    @app.get("/api/rc1-boom")
    def boom():
        raise RuntimeError(f"db failed for token {SECRET} at /private/path")

    return TestClient(app, raise_server_exceptions=False)


def test_unhandled_error_is_generic_and_hardened(tmp_settings):
    client = _client_with_boom(tmp_settings)
    r = client.get("/api/rc1-boom")
    assert r.status_code == 500
    assert SECRET not in r.text
    assert "/private/path" not in r.text
    assert r.json() == {"error": "Internal server error", "code": "internal_error"}
    assert r.headers.get("cache-control") == "no-store"
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
    assert "frame-ancestors 'none'" in r.headers.get("content-security-policy", "")


def test_known_errors_and_agents_unaffected(tmp_settings):
    client = _client_with_boom(tmp_settings)
    assert client.get("/api/agents").json()["count"] == 21
    r = client.get("/api/does-not-exist")
    assert r.status_code == 404
    assert r.headers.get("cache-control") == "no-store"
