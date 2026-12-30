"""Independent REST-level atomic commit simulation; no network or billed service."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.durable_budget import DurableBudget
from lexagent.durable_execution import ATTEMPT_MINUTES, DurableExecution, ExecutionDenied, LEASE, _fields
from lexagent.firestore_sync import FirestoreSync
from lexagent.security import hash_token


class FirestoreFixture:
    """Independent versioned REST store: all preconditions checked before any write."""
    def __init__(self):
        self.docs = {}
        self.version = 0
        self.lock = threading.RLock()
        self.before_commit = None
        self.ambiguous = False
        self.now = datetime.now(timezone.utc)

    def make(self):
        return FirestoreSync("synthetic", "isolated", token_provider=lambda: "fake",
                             http_client=httpx.Client(transport=httpx.MockTransport(self.handle)))

    def put(self, table, key, fields):
        name = self.make()._doc_path(table, key)
        self.version += 1
        self.docs[name] = {"name": name, "fields": deepcopy(fields), "updateTime": str(self.version)}

    def handle(self, req):
        name = req.url.path.removeprefix("/v1/")
        if req.method == "GET":
            with self.lock:
                if name in self.docs:
                    return httpx.Response(200, json=deepcopy(self.docs[name]))
                children = [d for n, d in self.docs.items() if n.rsplit("/", 1)[0] == name]
                if children or name.endswith("/lex_execution_jobs"):
                    return httpx.Response(200, json={"documents": deepcopy(children)})
                return httpx.Response(404)
        writes = json.loads(req.content)["writes"]
        if self.before_commit:
            self.before_commit(writes)
        with self.lock:
            for w in writes:
                current = self.docs.get(w["update"]["name"])
                pre = w["currentDocument"]
                if "updateTime" in pre and (not current or current["updateTime"] != pre["updateTime"]):
                    return httpx.Response(409)
                if pre.get("exists") is False and current is not None:
                    return httpx.Response(409)
            for w in writes:
                self.version += 1
                doc = deepcopy(w["update"])
                self.docs[doc["name"]] = {**doc, "updateTime": str(self.version)}
            if self.ambiguous:
                self.ambiguous = False
                raise httpx.ReadTimeout("commit result lost", request=req)
            return httpx.Response(200, json={"commitTime": str(self.version), "writeResults": [{} for _ in writes]})


@pytest.fixture
def durable(tmp_settings):
    fs = FirestoreFixture()
    month = fs.now.strftime("%Y-%m")
    day = fs.now.strftime("%Y-%m-%d")
    fs.put("execution_monthly", month, _fields({"month": month, "enabled": True,
           "free_tier_verified": True, "cap": tmp_settings.monthly_actions_minute_cap, "reserved_minutes": 0}))
    fs.put("budget_authority", day, {"date": {"stringValue": day}, "enabled": {"booleanValue": True},
           "free_tier_verified": {"booleanValue": True}, "verified_by": {"stringValue": tmp_settings.owner_email}, "provider": {"stringValue": "test-provider"}, "authority_version": {"integerValue": "1"}, "verified_at": {"stringValue": fs.now.isoformat()}, "calls": {"integerValue": "0"}, "tokens": {"integerValue": "0"},
           "request_cap": {"integerValue": str(tmp_settings.daily_request_cap)},
           "token_cap": {"integerValue": str(tmp_settings.daily_token_cap)}})
    def make():
        return DurableExecution(fs.make(), tmp_settings, clock=lambda: fs.now)
    store = make()
    store.set_control("emergency_stop")
    store.set_control("running")
    return fs, make


def queue(store, run="run-1"):
    return store.create(run, "Audit application", ["chief-supervisor", "independent-auditor"], "queued")


def finish(store, lease, agent):
    return store.progress(lease["id"], lease["worker_id"], lease["fence"],
        {"completed_key": agent, "agent_output": {"agent_id": agent, "ok": True,
          "response": "PRIVATE never persist", "tokens_in": 2, "tokens_out": 1,
          "inference_type": "mock"}})


def test_restart_fenced_checkpoint_and_no_terminal_replay(durable):
    fs, make = durable
    store = make()
    queue(store)
    one = store.claim("run-1", "worker-a")
    store.begin_step("run-1", "worker-a", one["fence"], "chief-supervisor")
    finish(store, one, "chief-supervisor")
    fs.now += LEASE + timedelta(seconds=1)
    two = make().claim("run-1", "worker-b")
    assert two["fence"] > one["fence"]
    assert two["completed_keys"] == ["chief-supervisor"]
    assert two["agent_outputs"][0]["response"] == ""
    with pytest.raises(ExecutionDenied):
        store.begin_step("run-1", "worker-a", one["fence"], "independent-auditor")
    with pytest.raises(ExecutionDenied):
        make().begin_step("run-1", "worker-b", two["fence"], "chief-supervisor")
    make().begin_step("run-1", "worker-b", two["fence"], "independent-auditor")
    finish(make(), two, "independent-auditor")
    make().progress("run-1", "worker-b", two["fence"], {"status": "completed"})
    assert make().get("run-1")["status"] == "completed"
    assert make().budget()["estimated_billed_minutes"] == 2 * ATTEMPT_MINUTES
    with pytest.raises(ExecutionDenied):
        make().claim("run-1", "worker-c")


def test_concurrent_leases_and_monthly_reservations(durable):
    fs, make = durable
    queue(make())
    barrier = threading.Barrier(2)
    fs.before_commit = lambda writes: barrier.wait(timeout=5) if len(writes) >= 4 else None
    def attempt(worker):
        try:
            return make().claim("run-1", worker)["ok"]
        except ExecutionDenied:
            return False
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt, ["worker-a", "worker-b"])) == [False, True]
    fs.before_commit = None
    assert make().budget()["estimated_billed_minutes"] == ATTEMPT_MINUTES


def test_concurrent_distinct_jobs_cannot_overspend_month(durable, tmp_settings):
    fs, make = durable
    queue(make(), "run-a")
    queue(make(), "run-b")
    month = fs.now.strftime("%Y-%m")
    cap = tmp_settings.monthly_actions_minute_cap
    fs.put("execution_monthly", month, _fields({"month": month, "enabled": True,
           "free_tier_verified": True, "cap": cap, "reserved_minutes": cap - ATTEMPT_MINUTES}))
    barrier = threading.Barrier(2)
    fs.before_commit = lambda writes: barrier.wait(timeout=5) if len(writes) >= 4 else None
    def attempt(run):
        try:
            return make().claim(run, "worker-a")["ok"]
        except ExecutionDenied:
            return False
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(attempt, ["run-a", "run-b"])) == [False, True]
    fs.before_commit = None
    assert make().budget()["allowed_to_dispatch"] is False


def test_expired_inflight_quarantined_no_replay(durable):
    fs, make = durable
    queue(make())
    lease = make().claim("run-1", "worker-a")
    make().begin_step("run-1", "worker-a", lease["fence"], "chief-supervisor")
    fs.now += LEASE + timedelta(seconds=1)
    assert make().next()["id"] == "run-1"
    with pytest.raises(ExecutionDenied):
        make().claim("run-1", "worker-b")
    assert make().get("run-1")["status"] == "needs_review"
    with pytest.raises(ExecutionDenied):
        make().resume("run-1")


def test_ambiguous_claim_never_replayed(durable):
    fs, make = durable
    queue(make())
    fs.ambiguous = True
    with pytest.raises(ExecutionDenied):
        make().claim("run-1", "worker-a")
    assert make().get("run-1")["status"] == "running_cloud"
    with pytest.raises(ExecutionDenied):
        make().claim("run-1", "worker-a")
    assert make().budget()["estimated_billed_minutes"] == ATTEMPT_MINUTES


def test_stop_fences_old_worker_even_after_resume_and_blocks_atomic_budget(durable, tmp_settings):
    fs, make = durable
    queue(make())
    lease = make().claim("run-1", "worker-a")
    make().begin_step("run-1", "worker-a", lease["fence"], "chief-supervisor")
    guards = make().reservation_guards("run-1", "worker-a", lease["fence"], 10)
    make().set_control("emergency_stop")
    assert not DurableBudget(fs.make(), tmp_settings).reserve(10, guard_writes=guards)
    assert DurableBudget(fs.make(), tmp_settings).snapshot()["calls"] == 0
    make().set_control("running")
    with pytest.raises(ExecutionDenied):
        finish(make(), lease, "chief-supervisor")
    with pytest.raises(ExecutionDenied):
        make().claim("run-1", "worker-b")
    assert make().get("run-1")["status"] == "needs_review"


def test_daily_reserve_atomic_with_lease_and_cancel(durable, tmp_settings):
    fs, make = durable
    queue(make())
    lease = make().claim("run-1", "worker-a")
    with pytest.raises(ExecutionDenied):
        make().reservation_guards("run-1", "worker-a", lease["fence"], 10)
    make().begin_step("run-1", "worker-a", lease["fence"], "chief-supervisor")
    guards = make().reservation_guards("run-1", "worker-a", lease["fence"], 10)
    budget = DurableBudget(fs.make(), tmp_settings)
    assert budget.reserve(10, guard_writes=guards)
    assert not budget.reserve(10, guard_writes=guards)  # replayed versions
    assert budget.snapshot()["total_tokens"] == 10
    make().cancel("run-1")
    assert make().get("run-1")["status"] == "needs_review"
    with pytest.raises(ExecutionDenied):
        finish(make(), lease, "chief-supervisor")


def test_month_rollover_rejects_old_lease(durable):
    fs, make = durable
    queue(make())
    lease = make().claim("run-1", "worker-a")
    fs.now = (fs.now.replace(day=28) + timedelta(days=5)).replace(day=1)
    with pytest.raises(ExecutionDenied):
        make().begin_step("run-1", "worker-a", lease["fence"], "chief-supervisor")
    with pytest.raises(ExecutionDenied):
        make().claim("run-1", "worker-b")  # no fresh monthly authority


def test_incomplete_and_invalid_steps_denied(durable):
    _, make = durable
    queue(make())
    lease = make().claim("run-1", "worker-a")
    with pytest.raises(ExecutionDenied):
        make().progress("run-1", "worker-a", lease["fence"], {"status": "completed"})
    with pytest.raises(ExecutionDenied):
        make().begin_step("run-1", "worker-a", lease["fence"], "frontend-dev")
    with pytest.raises(ExecutionDenied):
        finish(make(), lease, "chief-supervisor")


def test_v5_read_scope_and_worker_endpoints_on_replacement_runtime(durable, tmp_settings):
    fs, make = durable
    worker, read = "worker-" + "w"*32, "read-" + "r"*32
    settings = tmp_settings.__class__(**{**tmp_settings.__dict__,
                "worker_token_hash": hash_token(worker), "read_token_hash": hash_token(read)})
    app = create_app(settings)
    app.state.rt["firestore_sync"] = fs.make()
    client = TestClient(app)
    owner = {"Authorization": "Bearer " + settings.owner_token}
    wh, rh = {"Authorization": "Bearer " + worker}, {"Authorization": "Bearer " + read}
    dispatch = client.post("/api/chief/cloud/dispatch", headers=owner, json={"instruction": "Audit application"})
    assert dispatch.status_code == 200, dispatch.text
    run = dispatch.json()["run_id"]
    path = f"/api/cloud/runs/{run}"
    assert client.post(path+"/claim", headers=rh, json={"worker_id": "worker-a"}).status_code == 401
    claim = client.post(path+"/claim", headers=wh, json={"worker_id": "worker-a"})
    assert claim.status_code == 200, claim.text
    fence = claim.json()["fence"]
    ctx = {"run_id": run, "worker_id": "worker-a", "fence": fence}
    assert client.post(path+"/begin-step", headers=wh, json={**ctx, "agent_id": "chief-supervisor"}).status_code == 200
    assert client.post("/api/cloud/budget/reserve", headers=wh, json={"tokens": 10}).status_code == 409
    assert client.post("/api/cloud/budget/reserve", headers=wh, json={**ctx, "tokens": 10}).status_code == 200
    # Construct another API runtime with no dependency on the old in-memory execution state.
    replacement = create_app(settings)
    replacement.state.rt["firestore_sync"] = fs.make()
    new = TestClient(replacement)
    runs = new.get("/api/service/runs", headers=rh).json()["runs"]
    assert runs[0]["id"] == run and set(runs[0]) == {"id", "status", "created_at", "completed_at"}
    assert new.get("/api/service/agents", headers=rh).json()["count"] == 21
    assert new.get("/api/service/runs").status_code == 401
    assert new.post(path+"/progress", headers=wh, json={**ctx, "fence": fence-1}).status_code == 409
    assert new.post("/api/control", headers=owner, json={"mode": "emergency_stop"}).status_code == 200
    assert new.post("/api/cloud/budget/reserve", headers=wh, json={**ctx, "tokens": 10}).status_code == 409


def test_bootstrap_missing_or_invalid_authority_denies(tmp_settings):
    fs = FirestoreFixture()
    store = DurableExecution(fs.make(), tmp_settings)
    with pytest.raises(ExecutionDenied):
        queue(store)
    with pytest.raises(ExecutionDenied):
        store.set_control("running")
    store.set_control("paused")
    store.set_control("running")
    with pytest.raises(ExecutionDenied):
        queue(store)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["queued", "discover_models"])
async def test_real_bridge_protocol_offline(durable, tmp_settings, monkeypatch, mode):
    """Real bridge/client + FastAPI + atomic REST fixture, fake specialist/provider only."""
    from lexagent import cloud_worker as worker_module
    from unittest.mock import Mock
    fs, make = durable
    worker_token = "worker-" + "w"*32
    settings = tmp_settings.__class__(**{**tmp_settings.__dict__,
                "worker_token_hash": hash_token(worker_token)})
    app = create_app(settings)
    app.state.rt["firestore_sync"] = fs.make()
    client = TestClient(app)
    owner = {"Authorization": "Bearer " + settings.owner_token}
    d = client.post("/api/chief/cloud/dispatch", headers=owner,
                    json={"mode": mode, "instruction": "Audit application"})
    assert d.status_code == 200, d.text
    run = d.json()["run_id"]

    def adapter(req):
        response = client.request(req.method, req.url.raw_path.decode(), headers=dict(req.headers),
                                  content=req.content)
        return httpx.Response(response.status_code, content=response.content, headers=dict(response.headers))
    bridge = worker_module.CloudBridgeClient("https://synthetic.run.app", worker_token,
                http_client=httpx.Client(transport=httpx.MockTransport(adapter)))
    router = Mock()
    router.discover_gemini_models.return_value = {"ok": True, "free_eligible": [], "total_models_returned": 0}
    monkeypatch.setattr(worker_module, "build_runtime", lambda _: {"router": router})
    seen = []
    async def fake_step(rt, agent_id, *args, **kwargs):
        seen.append(agent_id)
        return {"agent_id": agent_id, "ok": True, "model": "none", "response": "synthetic",
                "tokens_in": 0, "tokens_out": 0, "provider": "none",
                "inference_type": "mock", "latency_ms": 0.0}
    monkeypatch.setattr(worker_module, "run_agent_step", fake_step)
    outcome = await worker_module.execute_cloud_run(run_id=run, mode=mode, settings=settings,
                                                    bridge=bridge, pace_seconds=0)
    assert outcome["ok"], outcome
    job = make().get(run)
    assert job["status"] == "completed"
    assert job["completed_keys"] == (["metadata-discovery"] if mode == "discover_models" else seen)
    assert make().budget()["estimated_billed_minutes"] == ATTEMPT_MINUTES


def test_guard_prevents_concurrent_stop_during_claim(durable):
    fs, make = durable
    queue(make())
    def interrupt(writes):
        if len(writes) >= 5:
            fs.before_commit = None
            make().set_control("emergency_stop")
    fs.before_commit = interrupt
    with pytest.raises(ExecutionDenied):
        make().claim("run-1", "worker-a")
    assert make().get("run-1")["status"] == "queued_cloud"
    make().set_control("running")
    assert make().budget()["estimated_billed_minutes"] == 0


def test_dispatch_reservation_precedes_http_and_is_fenced(durable, tmp_settings, monkeypatch):
    from unittest.mock import patch, MagicMock
    fs, make = durable
    settings = tmp_settings.__class__(**{**tmp_settings.__dict__, "real_dispatch_enabled": True})
    monkeypatch.setenv("LEXAGENT_GITHUB_DISPATCH_TOKEN", "synthetic-token-only")
    app = create_app(settings)
    app.state.rt["firestore_sync"] = fs.make()
    client = TestClient(app)
    owner = {"Authorization": "Bearer " + settings.owner_token}

    def outbound(*args, **kwargs):
        job = make().get(kwargs["json"]["inputs"]["run_id"])
        assert job["dispatch_fence"] == job["fence"]
        assert make().budget()["estimated_billed_minutes"] == ATTEMPT_MINUTES
        return MagicMock(status_code=204)

    with patch("lexagent.github_dispatch.httpx.post", side_effect=outbound) as post:
        r = client.post("/api/chief/cloud/dispatch", headers=owner,
                        json={"instruction": "Audit application"})
        assert r.status_code == 200 and r.json()["dispatched"], r.text
        assert post.call_count == 1
    run = r.json()["run_id"]
    with pytest.raises(ExecutionDenied):
        make().reserve_dispatch(run)
    make().claim(run, "worker-a")
    assert make().budget()["estimated_billed_minutes"] == 2 * ATTEMPT_MINUTES


def test_dispatch_reservation_denies_ambiguous_commit_and_stopped_control(durable):
    fs, make = durable
    queue(make())
    fs.ambiguous = True
    with pytest.raises(ExecutionDenied):
        make().reserve_dispatch("run-1")
    with pytest.raises(ExecutionDenied):
        make().reserve_dispatch("run-1")
    assert make().budget()["estimated_billed_minutes"] == ATTEMPT_MINUTES
    queue(make(), "run-2")
    make().set_control("paused")
    with pytest.raises(ExecutionDenied):
        make().reserve_dispatch("run-2")


def test_dispatch_reservation_leaves_room_for_claim(durable, tmp_settings):
    fs, make = durable
    queue(make())
    month = fs.now.strftime("%Y-%m")
    fs.put("execution_monthly", month, _fields({"month": month, "enabled": True,
           "free_tier_verified": True, "cap": tmp_settings.monthly_actions_minute_cap,
           "reserved_minutes": tmp_settings.monthly_actions_minute_cap - ATTEMPT_MINUTES}))
    with pytest.raises(ExecutionDenied):
        make().reserve_dispatch("run-1")
    assert make().budget()["estimated_billed_minutes"] == tmp_settings.monthly_actions_minute_cap - ATTEMPT_MINUTES
