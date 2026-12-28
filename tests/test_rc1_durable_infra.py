"""RC1 Lane A: durable infra regression evidence (offline, mocked Firestore)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json
import threading

import pytest
from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.cli import build_runtime
from lexagent.durable_budget import DurableBudget
from lexagent.durable_execution import ATTEMPT_MINUTES, DurableExecution, ExecutionDenied, LEASE, _fields
from lexagent.durable_service_tasks import DurableServiceTasks
from lexagent.security import hash_token
from tests.test_durable_execution import FirestoreFixture, queue, finish


@pytest.fixture
def durable(tmp_settings):
    fs = FirestoreFixture()
    month, day = fs.now.strftime("%Y-%m"), fs.now.strftime("%Y-%m-%d")
    fs.put("execution_monthly", month, _fields({"month": month, "enabled": True,
           "free_tier_verified": True, "cap": tmp_settings.monthly_actions_minute_cap,
           "reserved_minutes": 0, "actual_minutes": 0}))
    fs.put("budget_authority", day, {"date": {"stringValue": day}, "enabled": {"booleanValue": True},
           "free_tier_verified": {"booleanValue": True}, "verified_by": {"stringValue": tmp_settings.owner_email}, "provider": {"stringValue": "test-provider"}, "authority_version": {"integerValue": "1"}, "verified_at": {"stringValue": datetime.now(timezone.utc).isoformat()}, "calls": {"integerValue": "0"},
           "tokens": {"integerValue": "0"}, "actual_tokens": {"integerValue": "0"},
           "request_cap": {"integerValue": str(tmp_settings.daily_request_cap)},
           "token_cap": {"integerValue": str(tmp_settings.daily_token_cap)}})
    make = lambda: DurableExecution(fs.make(), tmp_settings, clock=lambda: fs.now)
    store = make(); store.set_control("emergency_stop"); store.set_control("running")
    return fs, make


def test_production_fails_closed_without_firestore(tmp_settings, monkeypatch):
    monkeypatch.setenv("LEXAGENT_ENVIRONMENT", "production")
    monkeypatch.setattr("lexagent.cli.FirestoreSync.from_settings", staticmethod(lambda s: None))
    with pytest.raises(RuntimeError, match="silent SQLite"):
        build_runtime(tmp_settings)


def test_append_only_audit_trail_and_heartbeat(durable):
    fs, make = durable; store = make(); queue(store)
    lease = store.claim("run-1", "worker-a")
    fs.now += timedelta(minutes=2)
    out = make().heartbeat("run-1", "worker-a", lease["fence"])
    assert out["lease_expires_at"] > lease["expires"]
    with pytest.raises(ExecutionDenied):  # stale fence cannot heartbeat
        make().heartbeat("run-1", "worker-a", lease["fence"] + 9)
    events = [e["event"] for e in make().audit_events("run-1")]
    assert events == ["job_created", "job_claimed", "lease_heartbeat"]
    assert all(e["hash"] for e in make().audit_events("run-1"))
    # Emergency stop fences heartbeat immediately.
    make().set_control("emergency_stop")
    with pytest.raises(ExecutionDenied):
        make().heartbeat("run-1", "worker-a", lease["fence"])


def test_worker_bound_to_assigned_job(durable):
    fs, make = durable
    make().create("run-1", "Audit application", ["chief-supervisor"], "queued",
                  assigned_worker="worker-a")
    with pytest.raises(ExecutionDenied, match="not bound"):
        make().claim("run-1", "worker-b")
    assert make().claim("run-1", "worker-a")["ok"]


def test_concurrent_workers_single_lease(durable):
    fs, make = durable; queue(make())
    barrier = threading.Barrier(2)
    fs.before_commit = lambda w: barrier.wait(timeout=5) if len(w) >= 5 else None
    def attempt(worker):
        try: return make().claim("run-1", worker)["ok"]
        except ExecutionDenied: return False
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt, ["worker-a", "worker-b"])) == [False, True]


def test_interrupted_inflight_quarantined_not_replayed(durable):
    fs, make = durable; queue(make())
    lease = make().claim("run-1", "worker-a")
    make().begin_step("run-1", "worker-a", lease["fence"], "chief-supervisor")
    fs.now += LEASE + timedelta(seconds=1)  # container replacement simulation
    with pytest.raises(ExecutionDenied, match="reconciliation"):
        make().claim("run-1", "worker-b")
    assert make().get("run-1")["status"] == "needs_review"
    assert "job_quarantined_interrupted" in [e["event"] for e in make().audit_events("run-1")]


def test_duplicate_create_and_submit_reconcile_ambiguous(durable, tmp_settings):
    fs, make = durable
    assert queue(make())["created"] is True
    assert queue(make())["created"] is False  # duplicate returns original
    svc = DurableServiceTasks(fs.make(), tmp_settings, clock=lambda: fs.now)
    planner = lambda i: {"selected_agents": ["chief-supervisor"],
                         "tasks": [{"key": "a", "agent": "chief-supervisor", "title": "t", "kind": "k"}]}
    fs.ambiguous = True  # commit lands, response lost
    out = svc.submit("Audit the repository structure", "idem-key-12345", "service:task_submit", planner)
    assert out["created"] is False
    again = svc.submit("Audit the repository structure", "idem-key-12345", "service:task_submit", planner)
    assert again["id"] == out["id"] and again["created"] is False
    assert "proposal_submitted" in [e["event"] for e in svc.audit_events(out["id"])]


def test_monthly_reserved_vs_actual_reconciliation(durable):
    fs, make = durable; queue(make())
    lease = make().claim("run-1", "worker-a")
    fs.now += timedelta(minutes=2)
    make().heartbeat("run-1", "worker-a", lease["fence"])
    fs.now += timedelta(minutes=2)
    make().begin_step("run-1", "worker-a", lease["fence"], "chief-supervisor")
    finish(make(), lease, "chief-supervisor")
    make().begin_step("run-1", "worker-a", lease["fence"], "independent-auditor")
    finish(make(), lease, "independent-auditor")
    make().progress("run-1", "worker-a", lease["fence"], {"status": "completed"})
    budget = make().budget()
    assert budget["estimated_billed_minutes"] == ATTEMPT_MINUTES  # never refunded
    assert budget["actual_minutes"] == 4
    assert budget["reserved_vs_actual_variance"] == ATTEMPT_MINUTES - 4
    job = make().get("run-1")
    assert job["reserved_minutes"] == ATTEMPT_MINUTES and job["actual_minutes"] == 4


def test_budget_reserve_idempotent_and_actual_reconcile(durable, tmp_settings):
    fs, make = durable
    budget = DurableBudget(fs.make(), tmp_settings)
    rid = "a" * 32
    assert budget.reserve(100, receipt_id=rid) is True
    assert budget.reserve(100, receipt_id=rid) is True   # duplicate: no re-charge
    assert budget.reserve(101, receipt_id=rid) is False  # payload conflict
    assert budget.snapshot()["reserved_tokens"] == 100
    assert budget.reconcile_actual(rid, 80) is True
    assert budget.reconcile_actual(rid, 80) is True
    assert budget.reconcile_actual(rid, 81) is False


def test_server_time_anchor_ignores_client_skew(durable, tmp_settings):
    fs, make = durable
    store = make()
    from datetime import datetime, timezone
    store._server_anchor = (datetime(2026, 12, 28, tzinfo=timezone.utc), 0.0)
    import time as _t
    store._server_anchor = (datetime(2026, 12, 28, tzinfo=timezone.utc), _t.monotonic())
    assert store.now().year == 2026 and store.now().month == 12


def test_worker_credential_binding_api(tmp_settings, monkeypatch):
    token = "worker-token-bound-1234567890"
    settings = tmp_settings.model_copy(update={}) if hasattr(tmp_settings, "model_copy") else tmp_settings
    object.__setattr__(settings, "worker_token_hash", hash_token(token))
    monkeypatch.setenv("LEXAGENT_WORKER_CREDENTIAL_BINDINGS",
                       json.dumps({hash_token(token): "worker-a"}))
    client = TestClient(create_app(settings), raise_server_exceptions=False)
    headers = {"Authorization": f"Bearer {token}"}
    bad = client.post("/api/cloud/runs/run-1/claim", json={"worker_id": "worker-b"}, headers=headers)
    assert bad.status_code == 403
    good = client.post("/api/cloud/runs/run-1/claim", json={"worker_id": "worker-a"}, headers=headers)
    assert good.status_code != 403
