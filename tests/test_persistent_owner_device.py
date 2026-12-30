"""Offline actual FastAPI/Firestore REST adapter tests; all cloud transport mocked."""
from datetime import timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.auth_sessions import SESSION_COOKIE_NAME, _utcnow
from lexagent.config import Settings
from lexagent.firestore_sync import FirestoreSync
from lexagent.durable_owner_sessions import DurableOwnerSessions, TABLE
from lexagent.durable_execution import ExecutionDenied

OWNER = "fixture-owner-token-long-enough-1234567890"


class FakeAuthority:
    def __init__(self):
        self.doc = None
        self.serial = 0
        self.fail = False
        self.conflict = False

    def respond(self, req):
        if self.fail:
            return httpx.Response(503)
        if req.method == "GET" and req.url.path.endswith("/lex_" + TABLE + "/v1"):
            return httpx.Response(200, json=self.doc) if self.doc else httpx.Response(404)
        if req.method == "POST" and req.url.path.endswith("/documents:commit"):
            writes = json.loads(req.content)["writes"]
            assert len(writes) == 1 and writes[0]["update"]["name"].endswith("/lex_" + TABLE + "/v1")
            w = writes[0]
            pre = w["currentDocument"]
            if self.conflict or (self.doc and pre.get("updateTime") != self.doc["updateTime"]) or (not self.doc and pre != {"exists": False}):
                return httpx.Response(409)
            self.serial += 1
            stamp = f"2026-12-29T00:00:{self.serial:02d}Z"
            self.doc = {**w["update"], "updateTime": stamp}
            return httpx.Response(200, json={"commitTime": stamp, "writeResults": [{}]})
        raise AssertionError("unexpected network path")

    def sync(self):
        fs = FirestoreSync("test-project", "test-database", token_provider=lambda: "fixture",
                           http_client=httpx.Client(transport=httpx.MockTransport(self.respond)))
        # Existing asynchronous audit/mirror flush is not the canonical session store.
        fs.push_all = lambda db: {}
        return fs

    def rows(self):
        return json.loads(self.doc["fields"]["state"]["stringValue"])["devices"]

    def age(self, *, created_days, seen_hours=1, rotated_days=1, ttl_days=180, idx=0):
        state = json.loads(self.doc["fields"]["state"]["stringValue"])
        now = _utcnow()
        row = state["devices"][idx]
        row["created_at"] = (now - timedelta(days=created_days)).isoformat()
        row["last_seen_at"] = (now - timedelta(hours=seen_hours)).isoformat()
        row["last_rotated_at"] = (now - timedelta(days=rotated_days)).isoformat()
        row["expires_at"] = (now - timedelta(days=created_days) + timedelta(days=ttl_days)).isoformat()
        self.doc["fields"]["state"]["stringValue"] = json.dumps(state)


class PersistentOwnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fs = FakeAuthority()
        self.n = 0

    def app(self, shared=True, owner=OWNER, url="https://testserver"):
        self.n += 1
        s = Settings(data_dir=Path(self.tmp.name) / str(self.n), owner_token=owner, allow_preview=False)
        app = create_app(s)
        if shared:
            app.state.rt["firestore_sync"] = self.fs.sync()
        return TestClient(app, base_url=url)

    def login(self, c, remember=True):
        response = c.post("/api/auth/login", json={"token": OWNER, "remember_device": remember},
                          headers={"User-Agent": "iPhone Safari"})
        self.assertEqual(response.status_code, 200, response.text)
        return response

    def reopen(self, c, owner=OWNER, cookie_value=None):
        new = self.app(owner=owner)
        val = cookie_value or c.cookies.get(SESSION_COOKIE_NAME, domain="testserver.local") or c.cookies.get(SESSION_COOKIE_NAME, domain="")
        new.cookies.set(SESSION_COOKIE_NAME, val, domain="testserver.local")
        return new

    def test_remembered_login_survives_fresh_instance_and_hash_only_storage(self):
        c = self.app()
        login = self.login(c)
        cookie = next(x for x in login.headers.get_list("set-cookie") if x.startswith("lex_session="))
        self.assertIn("HttpOnly", cookie)
        self.assertIn("Secure", cookie)
        self.assertIn("SameSite=lax", cookie)
        self.assertIn("Max-Age=", cookie)
        self.assertNotIn(OWNER, json.dumps(self.fs.doc))
        self.assertNotIn(c.cookies[SESSION_COOKIE_NAME], json.dumps(self.fs.doc))
        self.assertNotIn(login.json()["csrf_token"], json.dumps(self.fs.doc))
        self.assertNotIn("csrf_token", self.fs.rows()[0])
        self.assertIsNone(c.app.state.rt["db"].query_one("SELECT * FROM owner_sessions"))
        reopened = self.reopen(c)
        self.assertTrue(reopened.get("/api/auth/session").json()["authenticated"])
        self.assertEqual(reopened.get("/api/overview").status_code, 200)

    def test_revocation_and_logout_apply_across_instances(self):
        first, second = self.app(), self.app()
        a, b = self.login(first), self.login(second)
        self.assertEqual(first.post("/api/auth/sessions/" + b.json()["session"]["id"] + "/revoke",
                                   headers={"X-CSRF-Token": a.json()["csrf_token"]}).status_code, 200)
        self.assertFalse(second.get("/api/auth/session").json()["authenticated"])
        reopened = self.reopen(first)
        self.assertEqual(reopened.post("/api/auth/logout", headers={"X-CSRF-Token": a.json()["csrf_token"]}).status_code, 200)
        self.assertFalse(first.get("/api/auth/session").json()["authenticated"])

    def test_logout_all_and_ephemeral_cookie(self):
        a,b = self.app(),self.app()
        la,lb = self.login(a),self.login(b,False)
        cookie = next(x for x in lb.headers.get_list("set-cookie") if x.startswith("lex_session="))
        self.assertNotIn("Max-Age", cookie)
        self.assertEqual(a.post("/api/auth/logout-all", headers={"X-CSRF-Token":la.json()["csrf_token"]}).json()["revoked_count"],2)
        self.assertFalse(b.get("/api/auth/session").json()["authenticated"])

    def test_cookie_rotation_does_not_grant_step_up_and_old_cookie_cannot_mutate(self):
        c = self.app()
        login = self.login(c)
        old = self.reopen(c)
        self.fs.age(created_days=10, rotated_days=8)
        rotated = c.get("/api/auth/session")
        self.assertEqual(rotated.status_code,200,rotated.text)
        self.assertNotEqual(old.cookies[SESSION_COOKIE_NAME],c.cookies[SESSION_COOKIE_NAME])
        self.assertEqual(old.post("/api/auth/logout", headers={"X-CSRF-Token":login.json()["csrf_token"]}).status_code,403)
        denied = c.post("/api/service/tasks/fixture/approval-authorization",headers={"X-CSRF-Token":rotated.json()["csrf_token"]})
        self.assertEqual(denied.status_code,403)
        self.assertIn("Fresh owner", denied.text)
        renewed = self.login(c)
        # Fresh owner passed auth gate; nonexistent service task is not approved.
        retry = c.post("/api/approvals/fixture/decide", headers={"X-CSRF-Token":renewed.json()["csrf_token"]}, json={"decision":"approved"})
        self.assertEqual(retry.status_code,404)
        self.assertFalse(old.get("/api/auth/session").json()["authenticated"])

    def test_idle_absolute_expiry_and_key_rotation(self):
        c = self.app()
        login = self.login(c)
        sess_cookie = next(x for x in login.headers.get_list("set-cookie") if x.startswith("lex_session="))
        self.assertIn("Max-Age=15552000", sess_cookie)

        # Trusted device survives >72h inactivity (e.g. 10 days idle)
        self.fs.age(created_days=10, seen_hours=240, rotated_days=10)
        reopened_10d = self.reopen(c)
        r10 = reopened_10d.get("/api/auth/session")
        self.assertEqual(r10.status_code, 200)
        self.assertTrue(r10.json()["authenticated"])

        # Trusted device survives 179 days without activity (no idle timeout),
        # rotates token in place, keeps expires_at locked to 180d (Max-Age <= 1d),
        # and still requires fresh auth for sensitive operations.
        orig_exp = r10.json()["session"]["expires_at"]
        c_179 = self.reopen(reopened_10d)
        self.fs.age(created_days=179, seen_hours=179 * 24, rotated_days=179)
        aged_exp = self.fs.rows()[0]["expires_at"]
        r179 = c_179.get("/api/auth/session")
        self.assertEqual(r179.status_code, 200)
        self.assertTrue(r179.json()["authenticated"])
        self.assertEqual(r179.json()["session"]["expires_at"], aged_exp)
        self.assertNotEqual(r179.json()["session"]["expires_at"], orig_exp)
        rot_hdr = next(x for x in r179.headers.get_list("set-cookie") if x.startswith("lex_session="))
        max_age_val = int(rot_hdr.split("Max-Age=", 1)[1].split(";", 1)[0])
        self.assertLessEqual(max_age_val, 86400 + 60)
        self.assertGreater(max_age_val, 0)
        denied = c_179.post("/api/approvals/fixture/decide",
                            headers={"X-CSRF-Token": r179.json()["csrf_token"]},
                            json={"decision": "approved"})
        self.assertEqual(denied.status_code, 403)
        self.assertIn("Fresh owner", denied.text)

        # Expires strictly after 180 days even after Day-179 rotation
        self.fs.age(created_days=180, seen_hours=1, rotated_days=1)
        self.assertFalse(self.reopen(c_179).get("/api/auth/session").json()["authenticated"])
        self.assertEqual(self.reopen(c_179).get("/api/overview").status_code, 401)

        # Non-trusted ephemeral login (remember_device=False) still enforces 24h TTL / 72h idle
        ephem = self.app()
        self.login(ephem, remember=False)
        self.fs.age(created_days=2, seen_hours=48, rotated_days=1, ttl_days=1, idx=-1)
        self.assertFalse(ephem.get("/api/auth/session").json()["authenticated"])

        # Owner-token rotation immediately invalidates trusted devices across instances
        fresh = self.app()
        self.login(fresh)
        rotated_owner_app = self.reopen(fresh, owner="new-fixture-owner-token-123456789012345678")
        self.assertFalse(rotated_owner_app.get("/api/auth/session").json()["authenticated"])
        self.assertEqual(rotated_owner_app.get("/api/overview").status_code, 401)

    def test_safari_chrome_pwa_persistence_and_revoked_cannot_restore(self):
        clients = []
        for ua, expected in (
            ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 Version/18.2 Mobile/15E148 Safari/604.1", "iPhone Safari"),
            ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 CriOS/131.0 Mobile/15E148 Safari/604.1", "iPhone Chrome"),
            ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_2 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148", "iPhone App"),
        ):
            c = self.app()
            r = c.post("/api/auth/login", json={"token": OWNER, "remember_device": True}, headers={"User-Agent": ua})
            self.assertEqual(r.status_code, 200)
            self.assertEqual(r.json()["session"]["device_label"], expected)
            reopened = self.reopen(c)
            self.assertTrue(reopened.get("/api/auth/session").json()["authenticated"])
            self.assertEqual(reopened.get("/api/overview").status_code, 200)
            clients.append((c, r.json()))

        # Revoke the iPhone Chrome session from iPhone Safari; revoked cookie cannot be restored
        safari_c, safari_login = clients[0]
        chrome_c, chrome_login = clients[1]
        chrome_sid = chrome_login["session"]["id"]
        self.assertEqual(
            safari_c.post(f"/api/auth/sessions/{chrome_sid}/revoke",
                          headers={"X-CSRF-Token": safari_login["csrf_token"]}).status_code,
            200,
        )
        chrome_reopen = self.reopen(chrome_c)
        self.assertFalse(chrome_reopen.get("/api/auth/session").json()["authenticated"])
        self.assertEqual(chrome_reopen.get("/api/overview").status_code, 401)
        # Other trusted devices (Safari & installed PWA) remain authenticated
        self.assertTrue(self.reopen(safari_c).get("/api/auth/session").json()["authenticated"])
        self.assertTrue(self.reopen(clients[2][0]).get("/api/auth/session").json()["authenticated"])

    def test_store_failure_is_unavailable_not_local_fallback_and_csrf(self):
        c = self.app()
        a = self.login(c)
        self.assertEqual(c.post("/api/auth/logout").status_code,403)
        self.assertEqual(c.post("/api/auth/logout",headers={"X-CSRF-Token":a.json()["csrf_token"],"Origin":"https://evil.invalid"}).status_code,403)
        self.fs.fail=True
        self.assertEqual(c.get("/api/auth/session").status_code,503)
        self.assertEqual(c.post("/api/auth/login",json={"token":OWNER}).status_code,503)
        self.fs.fail=False
        self.assertTrue(c.get("/api/auth/session").json()["authenticated"])

    def test_cas_conflict_does_not_issue_cookie_or_claim_logout(self):
        c = self.app()
        a = self.login(c)
        self.fs.conflict=True
        response=c.post("/api/auth/logout",headers={"X-CSRF-Token":a.json()["csrf_token"]})
        self.assertEqual(response.status_code,503)
        self.assertFalse(response.headers.get_list("set-cookie"))
        self.fs.conflict=False
        self.assertTrue(c.get("/api/auth/session").json()["authenticated"])

    def test_cloud_run_without_shared_store_fails_closed(self):
        c = self.app(shared=False)
        with patch.dict("os.environ", {"K_SERVICE": "fixture"}):
            self.assertEqual(c.post("/api/auth/login", json={"token": OWNER}).status_code, 503)
            self.assertIsNone(c.cookies.get(SESSION_COOKIE_NAME))

    def test_shared_login_requires_https(self):
        c=self.app(url="http://testserver")
        self.assertEqual(c.post("/api/auth/login",json={"token":OWNER}).status_code,403)

    def test_manual_local_rotation_cannot_make_old_login_fresh(self):
        c=self.app(shared=False)
        a=self.login(c)
        c.app.state.rt["db"].execute("UPDATE owner_sessions SET created_at=?",((_utcnow()-timedelta(hours=2)).isoformat(),))
        rotated=c.post("/api/auth/rotate",headers={"X-CSRF-Token":a.json()["csrf_token"]})
        self.assertEqual(rotated.status_code,200)
        denied=c.post("/api/service/tasks/fixture/approval-authorization",headers={"X-CSRF-Token":rotated.json()["csrf_token"]})
        self.assertEqual(denied.status_code,403)
        self.assertIn("Fresh owner",denied.text)
