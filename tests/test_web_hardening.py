from dataclasses import replace

from fastapi.testclient import TestClient

from lexagent.api import FRONTEND_DIR, create_app


def client(settings, **changes):
    return TestClient(create_app(replace(settings, **changes)), raise_server_exceptions=False)


def test_inline_script_is_blocked_and_the_app_does_not_need_it(tmp_settings):
    policy = client(tmp_settings).get("/").headers["content-security-policy"]
    assert "script-src 'self';" in policy
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    assert html.count("<script") == html.count("<script src=")


def test_spoofed_forwarded_entries_cannot_dodge_the_login_limit(tmp_settings):
    app = client(tmp_settings, trust_proxy=True)
    codes = [app.post("/api/auth/login", json={"token": "wrong-token-000000000000"},
                      headers={"x-forwarded-for": f"10.0.0.{i}, 203.0.113.9"}).status_code for i in range(12)]
    assert codes[:10] == [401] * 10 and codes[10:] == [429] * 2


def test_bad_input_is_a_client_error(tmp_settings):
    app = client(tmp_settings)
    auth = {"authorization": f"Bearer {tmp_settings.owner_token}", "content-type": "application/json"}
    assert app.post("/api/judgments/sources/nope/probe", headers=auth).status_code == 404
    for body in (b"{bad", b"[1]"):
        assert app.post("/api/schedules/ingest", content=body, headers=auth).status_code == 400
