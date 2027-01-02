from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from multiprocessing import get_context
import sqlite3
from threading import Barrier

from fastapi.testclient import TestClient
import pytest

from lexagent.api import create_app
from lexagent.auth_rate_limits import AuthRateLimits
from lexagent.auth_sessions import SESSION_COOKIE_NAME
from lexagent.db import Database
from lexagent.passkey_store import Passkey, PasskeyStore
from lexagent.security import hash_token


def _consume_login(db_path):
    return AuthRateLimits(Database(db_path)).allow("login", "concurrent-fixture")


def test_rate_limit_across_processes_and_restart(tmp_path):
    db_path = tmp_path / "auth.sqlite"
    AuthRateLimits(Database(db_path))
    with ProcessPoolExecutor(max_workers=4, mp_context=get_context("spawn")) as pool:
        assert sum(pool.map(_consume_login, [db_path] * 24)) == 10
    assert not _consume_login(db_path)
    with Database(db_path).transaction() as conn:
        conn.execute("UPDATE auth_rate_events SET expires=0")
    assert _consume_login(db_path)


def test_login_quota_across_api_instances(tmp_settings, monkeypatch):
    clients = [TestClient(create_app(tmp_settings)) for _ in range(2)]
    valid = {"token": tmp_settings.owner_token}
    invalid = {"token": "invalid" * 5}
    path = "/api/auth/login"
    for attempt in range(10):
        assert clients[attempt % 2].post(path, json=invalid).status_code == 401
    assert clients[1].post(path, json=valid).status_code == 429
    with monkeypatch.context() as patch:
        patch.setattr(clients[0].app.state.rt["db"], "transaction", _broken_store)
        assert clients[0].post(path, json=invalid).status_code == 503
    with clients[1].app.state.rt["db"].transaction() as conn:
        conn.execute("DELETE FROM auth_rate_events WHERE rowid != (SELECT MAX(rowid) FROM auth_rate_events)")
    assert clients[1].post(path, json=valid).status_code == 200
    assert clients[1].app.state.rt["db"].query_one(
        "SELECT COUNT(*) AS count FROM auth_rate_events"
    )["count"] == 0


def _broken_store():
    raise sqlite3.OperationalError("synthetic unavailable store")


def test_service_quota_shared_across_addresses_and_owner_scope_denied(tmp_settings):
    token = "w02-read-" + "x" * 32
    settings = replace(tmp_settings, read_token_hash=hash_token(token))
    headers = {"Authorization": f"Bearer {token}"}
    clients = [TestClient(create_app(settings), client=(ip, 1234)) for ip in ("192.0.2.1", "192.0.2.2")]
    assert clients[0].post("/api/control", json={"mode": "paused"}, headers=headers).status_code == 401
    path = "/api/service/health"
    for i in range(120):
        assert clients[i % 2].get(path, headers=headers).status_code == 200
    assert clients[1].get(path, headers=headers).status_code == 429


@pytest.mark.parametrize("mode", ["expiry", "rotation"])
def test_session_mutation_denies_old_cookie(tmp_settings, mode):
    app = create_app(tmp_settings)
    client = TestClient(app, base_url="https://testserver")
    old_client = TestClient(app, base_url="https://testserver")
    login = client.post("/api/auth/login", json={"token": tmp_settings.owner_token}).json()
    old_client.cookies.set(SESSION_COOKIE_NAME, client.cookies.get(SESSION_COOKIE_NAME))
    headers = {"X-CSRF-Token": login["csrf_token"], "Origin": "https://testserver"}
    if mode == "expiry":
        old = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        app.state.rt["db"].execute("UPDATE owner_sessions SET expires_at = ?", (old,))
    else:
        assert client.post("/api/auth/rotate", headers=headers).status_code == 200
    assert old_client.post("/api/control", headers=headers, json={"mode": "paused"}).status_code == 401
    assert app.state.rt["db"].get_control_mode()["mode"] == "running"


def test_passkey_recovery_revocation_and_counter_concurrency(tmp_settings):
    app = create_app(tmp_settings)
    client = TestClient(app, base_url="https://testserver")

    def new_store():
        return PasskeyStore(Database(tmp_settings.db_path), owner=tmp_settings.owner_email, rp_id="test.example")
    first = new_store()
    active = Passkey(b"device-1", b"fixture-public-key-1", 0)
    backup = Passkey(b"device-2", b"fixture-public-key-2", 0)
    first.enroll_verified(active)
    first.enroll_verified(backup)
    stores = [new_store(), new_store()]
    gate = Barrier(2)

    def record(store):
        gate.wait(timeout=5)
        return store.record_verified_assertion(active, 1)

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(record, stores)) == 1
    second = new_store()
    verified = second.get_active(active.credential_id)
    assert verified.sign_count == 1
    assert not second.record_verified_assertion(verified, 1)
    assert PasskeyStore(second.db, owner="other@example.test", rp_id="test.example").get_active(active.credential_id) is None
    assert PasskeyStore(second.db, owner=tmp_settings.owner_email, rp_id="other.example").get_active(active.credential_id) is None
    assert client.post("/api/auth/login", json={"token": tmp_settings.owner_token}).status_code == 200
    assert first.revoke_after_recovery(active.credential_id)
    assert not second.revoke_after_recovery(active.credential_id)
    assert not second.record_verified_assertion(verified, 2)
    assert new_store().get_active(active.credential_id) is None
    assert new_store().get_active(backup.credential_id) == backup
    with pytest.raises(sqlite3.IntegrityError):
        second.enroll_verified(active)
    assert second.db.verify_event_chain()["ok"]
