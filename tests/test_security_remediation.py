"""Phase 2 security remediation regression tests (27 Dec 2026)."""
from __future__ import annotations

import asyncio
import json
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.auth_sessions import create_session, resolve_session
from lexagent.cloud_worker import execute_cloud_run, validate_app_url
from lexagent.config import Settings, load_settings
from lexagent.db import Database
from lexagent.dev_tools import DevWorkspace
from lexagent.firestore_sync import SYNC_TABLES, FirestoreSync
from lexagent.model_router import ModelRouter
from lexagent.queue import TaskQueue
from lexagent.security import SecurityError, hash_token, validate_command


def _variant(tmp_settings, **kw):
    return tmp_settings.__class__(**{**tmp_settings.__dict__, **kw})


def test_preview_fail_closed_by_default(tmp_settings, monkeypatch):
    assert Settings().allow_preview is False
    monkeypatch.delenv("LEXAGENT_ALLOW_PREVIEW", raising=False)
    assert load_settings(tmp_settings.data_dir).allow_preview is False
    s = _variant(tmp_settings, allow_preview=False)
    client = TestClient(create_app(s))
    for path in ("/api/overview", "/api/agents", "/docs", "/redoc", "/openapi.json",
                 "/api/repo/file?path=README.md", "/api/memory", "/api/events",
                 "/api/cloud/runs", "/api/system/persistence-status"):
        assert client.get(path).status_code in (401, 404), path
    hdr = {"Authorization": f"Bearer {s.owner_token}"}
    assert client.get("/api/overview", headers=hdr).status_code == 200
    assert client.get("/api/events", headers=hdr).status_code == 200


def test_preview_explicit_on_is_sanitized_and_sensitive_blocked(tmp_settings):
    s = _variant(tmp_settings, allow_preview=True)
    client = TestClient(create_app(s))
    assert client.get("/api/overview").status_code == 200
    agents = client.get("/api/agents").json()["agents"]
    assert agents and all("system_prompt" not in a for a in agents)
    for path in ("/api/repo/tree", "/api/repo/file?path=x", "/api/memory", "/api/events",
                 "/api/approvals", "/api/tasks", "/api/cloud/runs", "/api/cloud/runs/x",
                 "/api/system/persistence-status", "/api/register", "/api/models"):
        assert client.get(path).status_code == 401, path


def test_session_idle_and_absolute_expiry(tmp_settings, tmp_db):
    raw, row = create_session(tmp_db, owner_email="o@example.com", remember_device=True)
    assert resolve_session(tmp_db, raw) is not None
    # Trusted device survives >72h inactivity and up to 179 days
    old_100h = (datetime.now(timezone.utc) - timedelta(hours=100)).isoformat()
    tmp_db.execute("UPDATE owner_sessions SET last_seen_at=? WHERE id=?", (old_100h, row["id"]))
    assert resolve_session(tmp_db, raw) is not None
    old_179d = (datetime.now(timezone.utc) - timedelta(days=179)).isoformat()
    tmp_db.execute("UPDATE owner_sessions SET created_at=?, last_seen_at=?, last_rotated_at=? WHERE id=?",
                   (old_179d, old_179d, old_179d, row["id"]))
    assert resolve_session(tmp_db, raw) is not None
    # Trusted device hard-expires at 180 days
    raw2, row2 = create_session(tmp_db, owner_email="o@example.com", remember_device=True)
    created = (datetime.now(timezone.utc) - timedelta(days=181)).isoformat()
    tmp_db.execute("UPDATE owner_sessions SET created_at=? WHERE id=?", (created, row2["id"]))
    assert resolve_session(tmp_db, raw2) is None  # absolute 180d cap
    # Non-trusted (remember_device=False) session still enforces idle timeout
    raw3, row3 = create_session(tmp_db, owner_email="o@example.com", remember_device=False)
    tmp_db.execute("UPDATE owner_sessions SET last_seen_at=? WHERE id=?", (old_100h, row3["id"]))
    assert resolve_session(tmp_db, raw3) is None


def test_owner_sessions_never_synced_or_resurrected(tmp_path):
    assert "owner_sessions" not in {t for t, _ in SYNC_TABLES}

    class Fake:
        def __init__(self):
            self.docs = {}

        class R:
            status_code = 200

            def __init__(self, body):
                self._b = body

            def json(self):
                return self._b

            def raise_for_status(self):
                pass

        def post(self, url, headers=None, json=None):
            for w in (json or {}).get("writes", []):
                self.docs[w["update"]["name"]] = w["update"]
            return self.R({})

        def get(self, url, headers=None, params=None, timeout=None):
            col = url.rstrip("/").split("/")[-1]
            return self.R({"documents": [v for k, v in self.docs.items() if f"/documents/{col}/" in k]})

    fake = Fake()
    fs = FirestoreSync("p", "d", token_provider=lambda: "tok", http_client=fake)  # type: ignore[arg-type]
    db1 = Database(tmp_path / "a.db")
    raw, _ = create_session(db1, owner_email="o@example.com")
    counts = fs.push_all(db1)
    assert "owner_sessions" not in counts
    assert not any("owner_sessions" in k for k in fake.docs)
    db2 = Database(tmp_path / "b.db")
    fs.hydrate_db(db2)
    assert resolve_session(db2, raw) is None


@pytest.mark.parametrize("bad", [
    ["git", "push", "origin", "HEAD:main"],
    ["git", "push", "origin", "+HEAD:main"],
    ["git", "push", "origin", "feature:refs/heads/main"],
    ["git", "push", "origin", ":main"],
    ["git", "-C", "/tmp/x", "push", "origin", "main"],
    ["git", "-c", "x=y", "push", "origin", "master"],
    ["git", "--git-dir=/tmp/x/.git", "push", "origin", "main"],
    ["git", "push"],
    ["git", "push", "origin"],
    ["git", "push", "--force-with-lease=main", "origin", "feat"],
    ["/tmp/x/git", "status"],
    ["python3", "-c", "id"],
    ["node", "-e", "1"],
    ["npx", "evil"],
    ["pytest", "-q"],
])
def test_command_bypasses_blocked(bad):
    with pytest.raises(SecurityError):
        validate_command(bad)


def test_command_legitimate_allowed():
    assert validate_command(["git", "status", "--short"])
    assert validate_command(["git", "push", "-u", "origin", "fix/security-1"])
    assert validate_command(["gh", "pr", "view", "1"])
    assert validate_command(["python3", "-m", "pytest"], allow_interpreters=True)


def test_approval_replay_rejected(tmp_db):
    q = TaskQueue(tmp_db)
    t = q.enqueue(goal="g", title="t", assigned_agent="cybersecurity", requires_approval=True)
    a = q.request_approval(action_type="x", title="t", requested_by="chief", task_id=t["id"])
    assert q.decide_approval(a["id"], "approved", decided_by="owner")["status"] == "approved"
    with pytest.raises(ValueError):
        q.decide_approval(a["id"], "rejected", decided_by="owner")
    assert q.get(t["id"])["status"] == "queued"  # not cancelled by replay


def test_worker_url_validation():
    assert validate_app_url("https://lexagent-abc.run.app") == "https://lexagent-abc.run.app"
    assert validate_app_url("https://app.example.com", "app.example.com")
    for bad in ("http://x.run.app", "https://evil.example.com", "https://user:pass@x.run.app",
                "https://x.run.app/?q=1", "not-a-url", ""):
        with pytest.raises(ValueError):
            validate_app_url(bad)


def test_scoped_service_tokens(tmp_settings):
    worker = "worker-token-" + "w" * 32
    reader = "read-token-" + "r" * 32
    s = _variant(tmp_settings, allow_preview=False,
                 worker_token_hash=hash_token(worker), read_token_hash=hash_token(reader))
    client = TestClient(create_app(s))
    wh = {"Authorization": f"Bearer {worker}"}
    rh = {"Authorization": f"Bearer {reader}"}
    # read scope: sanitized surfaces only
    assert client.get("/api/service/health", headers=rh).status_code == 200
    agents = client.get("/api/service/agents", headers=rh).json()
    assert agents["count"] == 21 and "system_prompt" not in json.dumps(agents)
    assert client.get("/api/service/tasks", headers=rh).status_code == 200
    assert client.get("/api/service/runs", headers=rh).status_code == 200
    assert client.post("/api/chief/ask", headers=rh, json={"instruction": "run audit"}).status_code == 401
    assert client.get("/api/cloud/queue/next", headers=rh).status_code == 401
    # worker scope: claim/ingest surface, not owner
    assert client.get("/api/cloud/queue/next", headers=wh).status_code == 200
    assert client.post("/api/schedules/ingest", headers=wh,
                       json={"schedule_id": "x", "status": "ok", "summary": "s"}).status_code == 200
    assert client.post("/api/control", headers=wh, json={"mode": "paused"}).status_code == 401
    assert client.get("/api/service/health", headers={"Authorization": "Bearer wrong-token-value-123456"}).status_code == 401
    assert client.get("/api/service/health").status_code == 401


@pytest.mark.asyncio
async def test_budget_check_failure_aborts_without_model_calls(tmp_settings):
    class BadBridge:
        def get_budget(self):
            raise RuntimeError("budget endpoint down")

    out = await execute_cloud_run(mode="queued", settings=tmp_settings, bridge=BadBridge(), pace_seconds=0)  # type: ignore[arg-type]
    assert out["ok"] is False and out["status"] == "blocked_budget_unverified"


@pytest.mark.asyncio
async def test_atomic_reservation_parallel_and_zero_usage_charged(tmp_settings, tmp_db):
    s = _variant(tmp_settings, gemini_api_key="fake", daily_token_cap=1000, daily_request_cap=250)

    async def slow(spec, _sys, _usr, _max):
        await asyncio.sleep(0.05)
        return {"text": "ok", "tokens_in": 0, "tokens_out": 0}  # missing usage

    router = ModelRouter(s, tmp_db, custom_transport=slow)
    results = await asyncio.gather(*[
        router.complete(capability="fast", system_prompt="s", user_prompt="u",
                        agent_id="chief-supervisor", max_tokens=400)
        for _ in range(5)
    ])
    ok = [r for r in results if r.ok]
    assert 1 <= len(ok) <= 2  # reservations prevent all 5 overshooting 1000 cap
    assert all(r.tokens_out == 400 for r in ok)  # zero usage charged at reserved estimate
    assert router.daily_usage()["total_tokens"] <= 1000


def test_unknown_openai_compat_not_assumed_free(tmp_settings, tmp_db):
    s = _variant(tmp_settings, openai_compat_base_url="https://paid.example/v1",
                 openai_compat_api_key="k", openai_compat_model="m")
    router = ModelRouter(s, tmp_db)
    spec = next(p for p in router.providers if p.id == "openai-compat")
    assert spec.tier == "unverified"
    assert all(p.id != "openai-compat" for p in router._select_candidates("fast"))


def test_judgment_quarantine_filter(tmp_settings):
    s = _variant(tmp_settings, allow_preview=True)
    app = create_app(s)
    client = TestClient(app)
    db = app.state.rt["db"]
    base = ("INSERT INTO judgments (id, canonical_key, court_code, court_name, case_title, citation, "
            "summary, extracted_text, lifecycle_status, is_sample, verification_json, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,datetime('now'),datetime('now'))")
    db.execute(base, ("j1", "k1", "SCI", "SC", "Verified Case", "2026 INSC 1", "s", "text", "verified", 0, json.dumps({"authenticity_confirmed": True, "injection_safe": True})))
    db.execute(base, ("j2", "k2", "SCI", "SC", "Pending Case", "2026 INSC 2", "s", "text", "pending_verification", 0, "{}"))
    db.execute(base, ("j3", "k3", "SCI", "SC", "Injected Case", "2026 INSC 3", "s", "text", "verified", 0,
                      json.dumps({"injection_safe": False})))
    ids = {r["id"] for r in client.get("/api/judgments").json()["judgments"]}
    assert ids == {"j1"}
    assert client.get("/api/judgments?include_unverified=true").status_code == 403
    hdr = {"Authorization": f"Bearer {s.owner_token}"}
    owner_ids = {r["id"] for r in client.get("/api/judgments?include_unverified=true", headers=hdr).json()["judgments"]}
    assert {"j1", "j2", "j3"} <= owner_ids


def test_secret_scan_blocks_commit(tmp_settings, tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "t"], cwd=repo, check=True)
    (repo / "a.txt").write_text("hello\n")
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "init"], cwd=repo, check=True)
    subprocess.run(["git", "checkout", "-qb", "fix/test"], cwd=repo, check=True)
    (repo / "leak.txt").write_text("token = '" + "ghp_" + "A" * 30 + "'\n")
    dev = DevWorkspace(_variant(tmp_settings, target_repo_path=repo))
    out = dev.commit_and_open_pr(repo, "fix/test", "msg", "title", "body")
    assert out["ok"] is False and out["step"] == "secret_scan"
    log = subprocess.run(["git", "log", "--oneline"], cwd=repo, capture_output=True, text=True).stdout
    assert len(log.strip().splitlines()) == 1  # no new commit
    with pytest.raises(SecurityError):
        dev.commit_and_open_pr(repo, "main", "m", "t", "b")
    with pytest.raises(SecurityError):
        dev.commit_and_open_pr(repo, "fix/x:main", "m", "t", "b")


def test_headers_and_forwarded_for_spoof_throttle(tmp_settings):
    s = _variant(tmp_settings, allow_preview=False, trust_proxy=False)
    client = TestClient(create_app(s), base_url="https://testserver")
    r = client.get("/api/health")
    assert "object-src 'none'" in r.headers["content-security-policy"]
    assert r.headers.get("strict-transport-security")
    assert r.headers.get("permissions-policy")
    sess = client.get("/api/auth/session")
    assert sess.headers.get("cache-control") == "no-store"
    codes = []
    for i in range(11):
        codes.append(client.post(
            "/api/auth/login",
            headers={"X-Forwarded-For": f"203.0.113.{i}"},  # rotating spoof must not reset bucket
            json={"token": "wrong-token-value-123456"},
        ).status_code)
    assert codes[-1] == 429
