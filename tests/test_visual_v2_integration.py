"""Check the AI Studio UI against the unmodified orchestration/auth backend."""
from pathlib import Path
import re
from fastapi.testclient import TestClient
from lexagent.api import create_app

ROOT = Path(__file__).resolve().parents[1]


def test_v2_pwa_and_authenticated_contract(tmp_settings):
    app = create_app(tmp_settings)
    with TestClient(app, base_url="https://testserver") as client:
        shell = client.get("/")
        assert shell.status_code == 200
        assert "script-src 'self';" in shell.headers["content-security-policy"]
        assert "no-cache" in shell.headers["cache-control"]
        assert "microphone=(self)" in shell.headers["permissions-policy"]
        for asset in ("api.js", "activity.js", "visuals.js", "theme-init.js", "app.js",
                      "version.json", "pwa-192x192.png", "pwa-512x512.png"):
            assert client.get("/static/" + asset).status_code == 200
        assert client.get("/sw.js").headers["cache-control"] == "no-cache, must-revalidate"
        assert client.get("/api/agents").json()["count"] == 21
        assert client.get("/api/tasks").status_code == 401
        login = client.post("/api/auth/login", json={"token": tmp_settings.owner_token,
                            "remember_device": True, "device_label": "V2 test device"})
        assert login.status_code == 200
        cookie = next(c for c in login.headers.get_list("set-cookie") if c.startswith("lex_session="))
        assert "HttpOnly" in cookie and "Secure" in cookie and "Max-Age=15552000" in cookie
        assert client.get("/api/auth/session").json()["role"] == "owner"
        assert client.get("/api/tasks").status_code == 200
        assert client.get("/api/events").status_code == 200
        assert client.get("/api/models").json()["usage"]["daily_token_cap"] == tmp_settings.daily_token_cap
        # A privileged request with a session but no CSRF must not execute.
        path = "/api/chief/cloud/dispatch"
        body = {"instruction": "Review cost budget", "mode": "queued"}
        assert client.post(path, json=body).status_code == 403
        logout = client.post("/api/auth/logout", headers={"X-CSRF-Token": login.json()["csrf_token"]})
        assert logout.status_code == 200
        assert not client.get("/api/auth/session").json()["authenticated"]


def test_v2_adapter_paths_exist_in_python(tmp_settings):
    app = create_app(tmp_settings)
    routes = {re.sub(r"\{[^}]+\}", "{}", r.path) for r in app.routes if hasattr(r, "path")}
    source = (ROOT / "frontend/api.js").read_text()
    paths = re.findall(r"apiRequest\(['\x60](/api/[^'\x60]+)", source)
    assert len(paths) >= 35
    for path in paths:
        path = re.sub(r"\$\{[^}]+\}", "{}", path).split("?")[0]
        assert path in routes, path
    ui = (ROOT / "frontend/app.js").read_text()
    assert "sessionStorage.setItem" not in ui
    assert "updateViaCache: 'none'" in ui
