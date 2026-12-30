"""Durable V5 approval and real local repository tool tests; REST is mocked."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
import json
import subprocess
import threading
import httpx
import pytest
from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.durable_execution import ExecutionDenied
from lexagent.durable_service_tasks import DurableServiceTasks, AUDIT_GOAL, AUDIT_AGENTS
from lexagent.service_tasks import ServiceTaskError
from lexagent.security import hash_token
from lexagent.openhands_adapter import V5
from test_durable_execution import durable
from test_service_tasks import READ, WORKER, SUBMIT, APPROVE, OWNER, STAT, _h


def install(tmp_settings, durable, **kwargs):
    fs, _ = durable
    config = dict(read_token_hash=hash_token(READ), worker_token_hash=hash_token(WORKER),
                  task_submit_token_hash=hash_token(SUBMIT), task_approve_token_hash=hash_token(APPROVE),
                  task_approve_token_expires_at="2099-01-01T00:00:00+00:00", statutory_read_token_hash=hash_token(STAT), execution_mode="mock")
    config.update(kwargs)
    s = tmp_settings.__class__(**{**tmp_settings.__dict__, **config})
    app = create_app(s)
    app.state.rt["firestore_sync"] = fs.make()
    return TestClient(app), s, app


def submit(c, key="idem-key-0001", instruction="Audit repository"):
    return c.post("/api/service/tasks", headers=_h(SUBMIT),
                  json={"instruction": instruction, "idempotency_key": key})


def mint(c, task):
    return c.post(f"/api/service/tasks/{task}/approval-authorization", headers=_h(OWNER))


def approve(c, task, receipt):
    return c.post(f"/api/service/tasks/{task}/approve", headers=_h(APPROVE), json={
        "expected_content_hash": receipt["content_hash"], "approval_authorization": receipt["approval_authorization"]})


def test_replacement_approval_and_hash_only_storage(tmp_settings, durable):
    fs, _ = durable
    c, s, _ = install(tmp_settings, durable)
    q = submit(c)
    assert q.status_code == 201, q.text
    tid = q.json()["id"]
    auth = mint(c, tid).json()
    assert auth["approval_authorization"]
    # No original instruction or raw authorization persisted.
    raw = json.dumps(fs.docs)
    assert "Audit repository" not in raw and auth["approval_authorization"] not in raw
    new, _, _ = install(tmp_settings, durable)
    assert submit(new).status_code == 200
    assert submit(new, instruction="Different audit").status_code == 409
    assert new.get(f"/api/service/tasks/{tid}", headers=_h(READ)).json()["instruction"] is None
    listed = new.get("/api/service/tasks", headers=_h(READ)).json()["tasks"]
    assert any(x["id"] == tid and "instruction" not in x and "nonce" not in x for x in listed)
    done = approve(new, tid, auth)
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "completed"
    assert done.json()["report"]["executor"] == "mock"
    assert approve(c, tid, auth).status_code == 409
    assert submit(new, "pii-key-0001", "Contact client raj@myfirm.in").status_code == 422


def test_stop_fences_nonce_and_pause_invalidates(tmp_settings, durable):
    c, s, _ = install(tmp_settings, durable)
    tid = submit(c).json()["id"]
    auth = mint(c, tid).json()
    owner = _h(s.owner_token)
    assert c.post("/api/control", headers=owner, json={"mode": "emergency_stop"}).status_code == 200
    assert c.post("/api/control", headers=owner, json={"mode": "running"}).status_code == 200
    assert approve(c, tid, auth).status_code == 403
    auth = mint(c, tid).json()
    assert c.post(f"/api/service/tasks/{tid}/pause", headers=_h(APPROVE)).status_code == 200
    assert approve(c, tid, auth).status_code == 403


def test_concurrent_approval_atomic_and_expiry(tmp_settings, durable):
    fs, _ = durable
    c, s, app = install(tmp_settings, durable)
    store = DurableServiceTasks(fs.make(), s, clock=lambda: fs.now)
    tid = store.submit("Audit repository", "idem-key-0001", "service:task_submit", app.state.rt["chief"].plan_instruction)["id"]
    nonce = store.mint(tid, s.owner_email)
    fs.now += timedelta(minutes=6)
    with pytest.raises(ServiceTaskError):
        store.approve(tid, "service:task_approve", nonce["content_hash"], nonce["approval_authorization"])
    nonce = store.mint(tid, s.owner_email)
    barrier = threading.Barrier(2)
    fs.before_commit = lambda writes: barrier.wait(timeout=5) if len(writes) == 3 else None
    def go(_):
        try:
            return DurableServiceTasks(fs.make(), s, clock=lambda: fs.now).approve(
                tid, "service:task_approve", nonce["content_hash"], nonce["approval_authorization"])["status"]
        except (ExecutionDenied, ServiceTaskError):
            return "denied"
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(go, [0,1])) == ["completed", "denied"]


def test_real_mode_disabled_and_exact_template(tmp_settings, durable):
    c, s, _ = install(tmp_settings, durable, execution_mode="audit", real_dispatch_enabled=False)
    assert submit(c).status_code == 422
    tid = submit(c, instruction=AUDIT_GOAL).json()["id"]
    assert approve(c, tid, mint(c, tid).json()).status_code == 409
    assert c.get("/api/service/task-capabilities", headers=_h(READ)).json()["deterministic_cloud_audit_enabled"] is False


def test_linked_cancel_and_provider_reservation_denied(tmp_settings, durable):
    c, s, _ = install(tmp_settings, durable, execution_mode="audit", real_dispatch_enabled=True)
    tid = submit(c, instruction=AUDIT_GOAL).json()["id"]
    approved = approve(c, tid, mint(c, tid).json())
    assert approved.status_code == 200, approved.text
    rid = approved.json()["report"]["run_id"]
    assert approved.json()["status"] == "queued_cloud"
    claim = c.post(f"/api/cloud/runs/{rid}/claim", headers=_h(WORKER), json={"worker_id": "worker-a"})
    assert claim.status_code == 200, claim.text
    payload = {"run_id": rid, "worker_id": "worker-a", "fence": claim.json()["fence"], "tokens": 0}
    assert c.post("/api/cloud/budget/reserve", headers=_h(WORKER), json=payload).status_code == 409
    assert c.post(f"/api/service/tasks/{tid}/cancel", headers=_h(APPROVE)).json()["status"] == "cancelled"


def git_fixture(path: Path, remote=V5):
    path.mkdir()
    def git(*args):
        subprocess.run(["git", *args], cwd=path, check=True, capture_output=True)
    git("init")
    git("config", "user.name", "Synthetic Test")
    git("config", "user.email", "synthetic@example.invalid")
    git("remote", "add", "origin", "https://github.com/" + remote)
    (path / "package.json").write_text('{"name":"fixture","scripts":{"test":"node --test"}}')
    (path / "tests" / "unit").mkdir(parents=True)
    (path / "tests" / "unit" / "one.ts").write_text("export const x = 1;")
    git("add", ".")
    git("commit", "-m", "synthetic fixture")
    return path


@pytest.mark.asyncio
async def test_actual_deterministic_worker_with_local_git_fixture(tmp_settings, durable, tmp_path, monkeypatch):
    from lexagent import cloud_worker as worker
    from lexagent.cli import build_runtime
    from unittest.mock import Mock
    repo = git_fixture(tmp_path / "fixture-v5")
    c, s, app = install(tmp_settings, durable, execution_mode="audit", real_dispatch_enabled=True,
                        target_repo_path=repo, gemini_api_key="synthetic-not-a-key")
    q = submit(c, instruction=AUDIT_GOAL)
    assert q.status_code == 201, q.text
    tid = q.json()["id"]
    approved = approve(c, tid, mint(c, tid).json())
    assert approved.status_code == 200, approved.text
    rid = approved.json()["report"]["run_id"]
    def adapter(req):
        r = c.request(req.method, req.url.raw_path.decode(), headers=dict(req.headers), content=req.content)
        return httpx.Response(r.status_code, content=r.content, headers=dict(r.headers))
    bridge = worker.CloudBridgeClient("https://synthetic.run.app", WORKER,
                    http_client=httpx.Client(transport=httpx.MockTransport(adapter)))
    rt = build_runtime(s)
    block = Mock(side_effect=AssertionError("No provider calls allowed"))
    rt["router"].discover_gemini_models = block
    rt["router"].complete = block
    monkeypatch.setattr(worker, "build_runtime", lambda _: rt)
    outcome = await worker.execute_cloud_run(run_id=rid, settings=s, bridge=bridge, pace_seconds=0)
    assert outcome["ok"], outcome
    block.assert_not_called()
    done = c.get(f"/api/service/tasks/{tid}", headers=_h(READ)).json()
    assert done["status"] == "completed"
    assert done["report"]["executor"] == "deterministic_cloud_audit"
    assert len(done["report"]["steps"]) == len(AUDIT_AGENTS)
    assert len(done["report"]["revision"]) == 40
    assert any(m.get("unit_test_files") == 1 for m in done["report"]["metrics"])
    assert done["report"]["test_results"]["passed"] == 0  # inventories tests, does not run them
    assert worker.verify_audit_checkout(rt) == done["report"]["revision"]


def test_wrong_or_dirty_checkout_denied(tmp_settings, tmp_path):
    from lexagent.cloud_worker import verify_audit_checkout
    from lexagent.cli import build_runtime
    repo = git_fixture(tmp_path / "wrong", "example/wrong")
    s = tmp_settings.__class__(**{**tmp_settings.__dict__, "target_repo_path": repo})
    assert verify_audit_checkout(build_runtime(s)) is None
    subprocess.run(["git", "remote", "set-url", "origin", "https://github.com/" + V5], cwd=repo, check=True)
    (repo / "unexpected").write_text("untracked")
    assert verify_audit_checkout(build_runtime(s)) is None

def test_invalid_mode_denied(tmp_settings, durable):
    c, _, _ = install(tmp_settings, durable, execution_mode="unknown", real_dispatch_enabled=True)
    assert submit(c, instruction=AUDIT_GOAL).status_code == 409
    assert c.get("/api/service/task-capabilities", headers=_h(READ)).json()["deterministic_cloud_audit_enabled"] is False


def test_pending_cap_and_ambiguous_submit(tmp_settings, durable):
    from lexagent.service_tasks import PENDING_CAP
    fs, _ = durable
    c, _, _ = install(tmp_settings, durable)
    fs.ambiguous = True
    assert submit(c).status_code == 200  # ambiguous commit reconciled idempotently
    new, _, _ = install(tmp_settings, durable)
    assert submit(new).status_code == 200
    for i in range(PENDING_CAP - 1):
        assert submit(new, key=f"proposal-key-{i}").status_code == 201
    assert submit(new, key="proposal-over-cap").status_code == 429
