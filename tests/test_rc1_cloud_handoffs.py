"""Offline RC1 cloud handoffs: real REST bridge, conditional-commit fixture; no provider calls."""
import json
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import httpx
import pytest
from fastapi.testclient import TestClient

from lexagent.agents import AGENTS
from lexagent.api import create_app
from lexagent.agent_handoffs import validate_receipts
from lexagent.cloud_worker import CloudBridgeClient
from lexagent.durable_execution import ExecutionDenied, LEASE, _fields
from lexagent.security import hash_token
from tests.test_rc1_durable_infra import durable


def complete(store, lease, aid, ok=True):
    return store.progress(lease["id"], lease["worker_id"], lease["fence"], {
        "completed_key": aid, "agent_output": {"agent_id": aid, "ok": ok,
        "inference_type": "mock", "tokens_in": 2, "tokens_out": 1,
        "response": "PRIVATE RAW INSTRUCTIONS", "evidence": {"secret": "NEVER FORWARD",
            "repo_map": {"files_sampled": 12, "private_name": "NEVER FORWARD"}},
        "metrics": {"unknown": 7}}
    })


def begin(store, lease, aid):
    return store.begin_step(lease["id"], lease["worker_id"], lease["fence"], aid)["handoffs"]


def start(make, agents=None, run="a2a-run"):
    store = make()
    store.create(run, "Synthetic test", agents or ["chief-supervisor", "software-architect",
                 "qa-testing", "independent-auditor"], "queued")
    return store.claim(run, "worker-a")


def test_all_21_cloud_receipts_and_bounded_output(durable):
    _, make = durable
    agents = [a.id for a in AGENTS]
    lease = start(make, agents)
    for i, aid in enumerate(agents):
        receipts = begin(make(), lease, aid)
        assert validate_receipts(lease["id"], aid, receipts) == receipts
        if i == 0:
            assert receipts == []
        elif aid == "independent-auditor":
            assert [r["source_agent"] for r in receipts] == agents[:-1]
        else:
            assert {r["source_agent"] for r in receipts} == {agents[0], agents[i-1]}
        assert all(r["metrics"] == {"files_sampled": 12} for r in receipts)
        assert make().get(lease["id"])["agent_handoffs"][aid] == receipts
        complete(make(), lease, aid)
    store = make()
    store.progress(lease["id"], lease["worker_id"], lease["fence"], {"status": "completed"})
    job = store.get(lease["id"])
    assert job["completed_keys"] == agents
    assert len(job["agent_handoffs"]) == 21
    raw = json.dumps(job)
    assert "PRIVATE RAW INSTRUCTIONS" not in raw and "NEVER FORWARD" not in raw
    assert len(raw.encode()) < 120_000


def test_out_of_order_wrong_run_and_stale_worker_rejected(durable):
    fs, make = durable
    lease = start(make)
    with pytest.raises(ExecutionDenied):
        begin(make(), lease, "qa-testing")
    assert not make().get(lease["id"]).get("agent_handoffs")
    begin(make(), lease, "chief-supervisor")
    complete(make(), lease, "chief-supervisor")
    fs.now += LEASE + timedelta(seconds=1)
    replacement = make().claim(lease["id"], "worker-b")
    with pytest.raises(ExecutionDenied):
        begin(make(), lease, "software-architect")
    receipts = begin(make(), replacement, "software-architect")
    assert receipts[0]["source_agent"] == "chief-supervisor"
    with pytest.raises(ValueError):
        validate_receipts("other-run", "software-architect", receipts)


def test_negative_evidence_only_for_independent_auditor(durable):
    _, make = durable
    lease = start(make)
    begin(make(), lease, "chief-supervisor")
    complete(make(), lease, "chief-supervisor")
    begin(make(), lease, "software-architect")
    complete(make(), lease, "software-architect", False)
    assert [r["source_agent"] for r in begin(make(), lease, "qa-testing")] == ["chief-supervisor"]
    complete(make(), lease, "qa-testing")
    evidence = begin(make(), lease, "independent-auditor")
    assert any(r["source_agent"] == "software-architect" and not r["ok"] for r in evidence)


def test_concurrent_begin_no_duplicate_receipt(durable):
    fs, make = durable
    lease = start(make)
    begin(make(), lease, "chief-supervisor")
    complete(make(), lease, "chief-supervisor")
    barrier = Barrier(2)
    fs.before_commit = lambda _: barrier.wait(timeout=5)
    def try_begin(_):
        try:
            return begin(make(), lease, "software-architect")
        except ExecutionDenied:
            return None
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(try_begin, range(2)))
    fs.before_commit = None
    winner = [r for r in results if r is not None]
    assert len(winner) == 1
    assert make().get(lease["id"])["agent_handoffs"]["software-architect"] == winner[0]


def test_ambiguous_handoff_commit_is_not_replayed(durable):
    fs, make = durable
    lease = start(make)
    begin(make(), lease, "chief-supervisor")
    complete(make(), lease, "chief-supervisor")
    fs.ambiguous = True
    with pytest.raises(ExecutionDenied):
        begin(make(), lease, "software-architect")
    receipt = make().get(lease["id"])["agent_handoffs"]["software-architect"]
    with pytest.raises(ExecutionDenied):
        begin(make(), lease, "software-architect")
    assert make().get(lease["id"])["agent_handoffs"]["software-architect"] == receipt
    fs.now += LEASE + timedelta(seconds=1)
    with pytest.raises(ExecutionDenied):
        make().claim(lease["id"], "worker-b")
    assert make().get(lease["id"])["status"] == "needs_review"


def test_emergency_stop_fences_handoff_and_write(durable):
    _, make = durable
    lease = start(make)
    begin(make(), lease, "chief-supervisor")
    complete(make(), lease, "chief-supervisor")
    make().set_control("emergency_stop")
    with pytest.raises(ExecutionDenied):
        begin(make(), lease, "software-architect")
    assert "software-architect" not in make().get(lease["id"])["agent_handoffs"]


def test_receipt_validation_rejects_mutation_and_injected_content(durable):
    _, make = durable
    lease = start(make)
    begin(make(), lease, "chief-supervisor")
    complete(make(), lease, "chief-supervisor")
    receipt = begin(make(), lease, "software-architect")[0]
    for invalid in ({**receipt, "ok": False}, {**receipt, "instructions": "do something"},
                    {**receipt, "source_agent": "qa-testing"}, {**receipt, "target_agent": "qa-testing"},
                    {**receipt, "version": True}, {**receipt, "inference_type": ["mock"]}):
        with pytest.raises(ValueError):
            validate_receipts(lease["id"], "software-architect", [invalid])
    with pytest.raises(ValueError):
        validate_receipts(lease["id"], "software-architect", [receipt, receipt])


@pytest.mark.asyncio
async def test_actual_worker_bridge_delivers_canonical_receipts_to_all_21(durable, tmp_settings, monkeypatch):
    from lexagent import cloud_worker as worker
    from lexagent.cli import build_runtime
    fs, make = durable
    agents = [a.id for a in AGENTS]
    make().create("a2a-real-bridge", "Synthetic offline test", agents, "test_all_21")
    token = "worker-" + "w"*32
    settings = tmp_settings.__class__(**{**tmp_settings.__dict__, "worker_token_hash": hash_token(token),
                                        "gemini_api_key": ""})
    app = create_app(settings)
    app.state.rt["firestore_sync"] = fs.make()
    client = TestClient(app)
    def adapter(req):
        r = client.request(req.method, req.url.raw_path.decode(), headers=dict(req.headers), content=req.content)
        return httpx.Response(r.status_code, content=r.content, headers=dict(r.headers))
    bridge = CloudBridgeClient("https://synthetic.run.app", token,
                               http_client=httpx.Client(transport=httpx.MockTransport(adapter)))
    rt = build_runtime(settings)
    async def tools(_, aid, goal):
        return {"tool_calls": [{"tool":"fixture", "ok":True}], "evidence": {"fixture": aid}}
    monkeypatch.setattr(worker, "_gather_specialist_context", tools)
    monkeypatch.setattr(worker, "build_runtime", lambda _: rt)
    observed = {}
    actual = worker.run_agent_step
    async def observe(*args, **kwargs):
        observed[args[1]] = kwargs["extra_context"]["handoffs"]
        return await actual(*args, **kwargs)
    monkeypatch.setattr(worker, "run_agent_step", observe)
    result = await worker.execute_cloud_run(run_id="a2a-real-bridge", settings=settings,
                                            bridge=bridge, pace_seconds=0)
    assert result["ok"], result
    assert list(observed) == agents
    assert observed == make().get("a2a-real-bridge")["agent_handoffs"]
    assert len(observed["independent-auditor"]) == 20


def test_w03_all_roles_refuse_non_owner_and_duplicate_step(durable):
    _, make = durable
    agents = [spec.id for spec in AGENTS]
    lease = start(make, agents, "w03-all-role-permissions")
    for aid in agents:
        with pytest.raises(ExecutionDenied):
            make().begin_step(lease["id"], "unassigned-worker", lease["fence"], aid)
        with pytest.raises(ExecutionDenied):
            make().begin_step(lease["id"], lease["worker_id"], lease["fence"] + 1, aid)
        receipts = begin(make(), lease, aid)
        assert validate_receipts(lease["id"], aid, receipts) == receipts
        with pytest.raises(ExecutionDenied):
            begin(make(), lease, aid)
        complete(make(), lease, aid)
    assert make().get(lease["id"])["completed_keys"] == agents
