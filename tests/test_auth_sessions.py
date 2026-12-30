from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.auth_sessions import SESSION_COOKIE_NAME, CSRF_COOKIE_NAME
from lexagent.db import Database
from lexagent.firestore_sync import FirestoreSync


def test_persistent_cookie_login_csrf_rotation_revocation_and_logout_all(tmp_settings):
    s = tmp_settings.__class__(**{**tmp_settings.__dict__, "allow_preview": False})
    app = create_app(s)
    client1 = TestClient(app, base_url="https://testserver")

    # 1. Invalid token rejected
    bad = client1.post("/api/auth/login", json={"token": "wrong_owner_token_value_123456"})
    assert bad.status_code == 401

    # 2. Remember-device login sets HttpOnly, Secure (under HTTPS proto), SameSite=Lax, Max-Age=180d
    login1 = client1.post(
        "/api/auth/login",
        headers={"X-Forwarded-Proto": "https", "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Safari/604.1"},
        json={"token": s.owner_token, "remember_device": True},
    )
    assert login1.status_code == 200
    body1 = login1.json()
    assert body1["role"] == "owner"
    assert body1["session"]["device_label"] == "iPhone Safari"
    assert body1["session"]["remember_device"] is True
    assert "token_hash" not in body1["session"]
    assert "csrf_token" not in body1["session"]

    set_cookies = login1.headers.get_list("set-cookie")
    sess_cookie_hdr = next(c for c in set_cookies if c.startswith(f"{SESSION_COOKIE_NAME}="))
    assert "HttpOnly" in sess_cookie_hdr
    assert "Secure" in sess_cookie_hdr
    assert "SameSite=lax" in sess_cookie_hdr
    assert "Max-Age=15552000" in sess_cookie_hdr

    raw_cookie1 = client1.cookies.get(SESSION_COOKIE_NAME)
    csrf1 = body1["csrf_token"]
    assert raw_cookie1 and csrf1

    # Confirm DB stores ONLY hash (never raw Owner token or raw cookie value)
    stored = app.state.rt["db"].query_one("SELECT token_hash, csrf_token FROM owner_sessions WHERE id = ?", (body1["session"]["id"],))
    assert stored["token_hash"] != raw_cookie1
    assert s.owner_token not in str(stored)

    # 3. Protected GET works via cookie alone (simulates Safari / PWA reopen)
    assert client1.get("/api/overview").status_code == 200
    assert client1.get("/api/auth/session").json()["role"] == "owner"

    # 4. CSRF protection blocks mutating cookie requests without valid token or with foreign Origin
    assert client1.post("/api/control", json={"mode": "paused", "reason": "no csrf"}).status_code == 403
    assert client1.post("/api/control", headers={"X-CSRF-Token": "wrong_csrf"}, json={"mode": "paused"}).status_code == 403
    assert client1.post(
        "/api/control",
        headers={"X-CSRF-Token": csrf1, "Origin": "https://evil.example.com"},
        json={"mode": "paused"},
    ).status_code == 403
    assert client1.post("/api/control", headers={"X-CSRF-Token": csrf1}, json={"mode": "running", "reason": "csrf ok"}).status_code == 200

    # 5. Explicit session rotation immediately kills old cookie & issues new cookie
    old_raw = raw_cookie1
    rot = client1.post("/api/auth/rotate", headers={"X-CSRF-Token": csrf1})
    assert rot.status_code == 200
    new_csrf1 = rot.json()["csrf_token"]
    assert new_csrf1 != csrf1
    new_raw = client1.cookies.get(SESSION_COOKIE_NAME)
    assert new_raw != old_raw

    old_client = TestClient(app, base_url="https://testserver")
    old_client.cookies.set(SESSION_COOKIE_NAME, old_raw)
    assert old_client.get("/api/auth/session").json()["authenticated"] is False

    # 6. Sliding renewal + automatic passive rotation triggers when timestamps aged
    old_dt = (datetime.now(timezone.utc) - timedelta(days=10)).isoformat()
    recent_dt = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
    app.state.rt["db"].execute(
        "UPDATE owner_sessions SET last_seen_at = ?, last_rotated_at = ? WHERE id = ?",
        (recent_dt, old_dt, body1["session"]["id"]),
    )
    auto_rot = client1.get("/api/auth/session")
    assert auto_rot.status_code == 200
    assert auto_rot.json()["role"] == "owner"
    rotated_cookie_after_10d = client1.cookies.get(SESSION_COOKIE_NAME)
    assert rotated_cookie_after_10d != new_raw
    csrf1 = auto_rot.json()["csrf_token"]

    # 7. Second device logs in; revoking device 2 leaves device 1 signed in
    client2 = TestClient(app, base_url="https://testserver")
    login2 = client2.post("/api/auth/login", json={"token": s.owner_token, "remember_device": False})
    assert login2.status_code == 200
    sid2 = login2.json()["session"]["id"]

    devs = client1.get("/api/auth/sessions").json()["sessions"]
    assert len(devs) == 2
    assert all("token_hash" not in d and "csrf_token" not in d for d in devs)

    rev = client1.post(f"/api/auth/sessions/{sid2}/revoke", headers={"X-CSRF-Token": csrf1})
    assert rev.status_code == 200
    assert client2.get("/api/overview").status_code == 401
    assert client1.get("/api/overview").status_code == 200

    # 8. Logout all devices invalidates device 1 too
    la = client1.post("/api/auth/logout-all", headers={"X-CSRF-Token": csrf1})
    assert la.status_code == 200 and la.json()["revoked_count"] == 1
    assert client1.get("/api/overview").status_code == 401

    # 9. Bearer token still works for CLI / GitHub Actions with no CSRF header
    assert client1.post("/api/control", headers={"Authorization": f"Bearer {s.owner_token}"}, json={"mode": "running"}).status_code == 200


def test_session_never_syncs_to_firestore_or_resurrects_on_hydration(tmp_path):
    class _FakeFS:
        def __init__(self):
            self.docs: dict[str, dict] = {}

        class _Resp:
            def __init__(self, code, body):
                self.status_code = code
                self._body = body

            def json(self):
                return self._body

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise RuntimeError(self.status_code)

        def post(self, url, headers=None, json=None):
            for w in (json or {}).get("writes", []):
                upd = w["update"]
                self.docs[upd["name"]] = upd
            return self._Resp(200, {})

        def get(self, url, headers=None, params=None):
            col = url.rstrip("/").split("/")[-1]
            matches = [v for k, v in self.docs.items() if f"/documents/{col}/" in k]
            return self._Resp(200, {"documents": matches})

    fake = _FakeFS()
    fs = FirestoreSync("test-proj", "lexagent-ai-db", token_provider=lambda: "tok", http_client=fake)  # type: ignore[arg-type]

    db1 = Database(tmp_path / "c1.db")
    from lexagent.auth_sessions import create_session, resolve_session
    raw_tok, _ = create_session(db1, owner_email="owner@example.com", remember_device=True, device_label="iPhone 16 Pro")
    fs.push_all(db1)

    # Fresh container DB simulates Cloud Run restart / scale-to-zero
    db2 = Database(tmp_path / "c2.db")
    assert resolve_session(db2, raw_tok) is None
    fs.hydrate_db(db2)
    # Security repair: sessions/CSRF never sync; hydration cannot resurrect them.
    assert resolve_session(db2, raw_tok) is None
    assert not any("owner_sessions" in k for k in fake.docs)


def test_frontend_never_persists_raw_owner_token():
    root = Path(__file__).resolve().parent.parent / "frontend"
    app_js = (root / "app.js").read_text(encoding="utf-8")
    idx_html = (root / "index.html").read_text(encoding="utf-8")
    sw_js = (root / "sw.js").read_text(encoding="utf-8")
    i18n_js = (root / "i18n.js").read_text(encoding="utf-8")
    assert "localStorage.setItem('lex_owner_token'" not in app_js
    assert "sessionStorage.setItem('lex_owner_token'" not in app_js
    assert "indexedDB" not in app_js
    assert "indexedDB" not in idx_html
    assert "lex_owner_token" not in idx_html
    assert "lex_owner_token" not in sw_js
    assert "url.pathname.startsWith('/api/')" in sw_js
    assert "Remember this device for 180 days" in idx_html
    assert "180 days" in i18n_js
    assert "180 ਦਿਨ" in i18n_js
    assert "180 दिन" in i18n_js
    assert "72-hour idle" not in idx_html
    assert "72-hour idle" not in i18n_js
    assert "Trusted device (180-day max)" in app_js
    assert "180d sliding" not in app_js
