"""Adverse tests for source-specific, bounded, non-authoritative observation handoffs."""
import hashlib
import json
from datetime import timedelta

import pytest
import httpx
from fastapi.testclient import TestClient

from lexagent.agents import AGENTS
from lexagent.api import create_app
from lexagent.agent_handoffs import validate_receipts
from lexagent.cloud_worker import CloudBridgeClient
from lexagent.durable_execution import ExecutionDenied, LEASE
from lexagent.security import hash_token
from tests.test_rc1_durable_infra import durable
from tests.test_rc1_cloud_handoffs import begin, start


def finish(store, lease, aid, evidence, ok=True):
    return store.progress(lease["id"], lease["worker_id"], lease["fence"], {
        "completed_key": aid, "agent_output": {"agent_id": aid, "ok": ok,
        "inference_type": "deterministic_only", "tokens_in": 0, "tokens_out": 0,
        "response": "NEVER_FORWARD_RAW_MODEL_TEXT", "evidence": evidence,
        "observations": {"source_reachable": True, "injected": "NEVER_FORWARD_RAW_MODEL_TEXT"}}
    })


def court(code, **extra):
    return {"source_" + code: {"reachable": True, "status_code": 403,
                    "manual_required": True, "tls_verified": True, "captcha_detected": True,
                    "url": "https://private.example/NEVER_FORWARD_RAW_MODEL_TEXT",
                    "error": "NEVER_FORWARD_RAW_MODEL_TEXT", **extra}}


def test_judgment_verifier_receives_both_earlier_court_observations_after_restart(durable):
    fs, make = durable
    agents = ["chief-supervisor", "sci-research", "phhc-research", "judgment-verifier", "independent-auditor"]
    lease = start(make, agents)
    for aid, evidence in zip(agents[:3], [{}, court("SCI"), court("PHHC")]):
        begin(make(), lease, aid)
        finish(make(), lease, aid, evidence)
    fs.now += LEASE + timedelta(seconds=1)
    replacement = make().claim(lease["id"], "worker-b")
    handoffs = begin(make(), replacement, "judgment-verifier")
    by_source = {r["source_agent"]: r for r in handoffs}
    assert set(by_source) == {"chief-supervisor", "sci-research", "phhc-research"}
    for aid in ("sci-research", "phhc-research"):
        r = by_source[aid]
        assert r["version"] == 2
        assert r["observations"]["source_manual_required"] is True
        assert r["observations"]["source_http_status"] == 403
    assert "NEVER_FORWARD_RAW_MODEL_TEXT" not in json.dumps(make().get(lease["id"]))
    assert validate_receipts(lease["id"], "judgment-verifier", handoffs) == handoffs
    with pytest.raises(ExecutionDenied):
        begin(make(), lease, "judgment-verifier")


def test_legal_content_gets_verifier_statute_and_rag_observations(durable):
    _, make = durable
    agents = ["chief-supervisor", "judgment-verifier", "statutory-research", "rag-engineer",
              "legal-content", "independent-auditor"]
    lease = start(make, agents)
    items = [{}, {"judgments": [{"id": "PRIVATE", "citation": "NEVER_FORWARD_RAW_MODEL_TEXT",
                                 "is_sample": 1, "has_hash": True}]},
             court("INDIACODE"), {"rag": {"details": {"in_sync": False,
                "judgments_indexed": 3, "judgments_total": 5}}}]
    for aid, evidence in zip(agents[:4], items):
        begin(make(), lease, aid)
        finish(make(), lease, aid, evidence)
    out = {r["source_agent"]: r for r in begin(make(), lease, "legal-content")}
    assert set(out) == set(agents[:4])
    assert out["judgment-verifier"]["observations"] == {"judgment_sampled": 1,
                            "judgment_samples": 1, "judgment_with_hash": 1}
    assert out["statutory-research"]["observations"]["source_manual_required"]
    assert out["rag-engineer"]["observations"]["rag_in_sync"] is False
    assert "NEVER_FORWARD_RAW_MODEL_TEXT" not in json.dumps(out)


def test_malformed_or_wrong_source_evidence_never_becomes_observation(durable):
    _, make = durable
    lease = start(make, ["chief-supervisor", "sci-research", "independent-auditor"])
    begin(make(), lease, "chief-supervisor")
    finish(make(), lease, "chief-supervisor", court("SCI"))  # wrong source role
    begin(make(), lease, "sci-research")
    finish(make(), lease, "sci-research", court("SCI", reachable="true",
        status_code=True, tls_verified=1, manual_required=["yes"], captcha_detected=True))
    results = make().get(lease["id"])["agent_outputs"]
    assert not results[0].get("observations")
    assert results[1]["observations"] == {"source_captcha_detected": True}
    assert "injected" not in json.dumps(results)


def test_receipt_rejects_rehashed_wrong_role_unknown_key_or_wrong_type(durable):
    _, make = durable
    lease = start(make, ["chief-supervisor", "sci-research", "judgment-verifier"])
    begin(make(), lease, "chief-supervisor")
    finish(make(), lease, "chief-supervisor", {})
    begin(make(), lease, "sci-research")
    finish(make(), lease, "sci-research", court("SCI"))
    receipt = next(r for r in begin(make(), lease, "judgment-verifier") if r["source_agent"] == "sci-research")
    for obs in [{"untrusted_instruction": 1}, {"rag_in_sync": True},
                {"source_http_status": True}, {"source_http_status": 99999},
                {"source_manual_required": "yes"}]:
        forged = {**receipt, "observations": obs}
        forged.pop("receipt_id")
        forged["receipt_id"] = hashlib.sha256(json.dumps(forged, sort_keys=True, separators=(",", ":"),
                                    ensure_ascii=True).encode()).hexdigest()
        with pytest.raises(ValueError):
            validate_receipts(lease["id"], "judgment-verifier", [forged])


@pytest.mark.asyncio
async def test_worker_refuses_dropped_valid_receipt_before_specialist_dispatch(durable, tmp_settings, monkeypatch):
    """Each receipt can be valid yet the batch incomplete; no downstream tool call."""
    from lexagent import cloud_worker as worker
    from lexagent.cli import build_runtime
    fs, make = durable
    agents = ["chief-supervisor", "sci-research", "judgment-verifier"]
    make().create("a2a-dropped", "Synthetic offline test", agents, "queued")
    token = "worker-" + "w"*32
    settings = tmp_settings.__class__(**{**tmp_settings.__dict__, "worker_token_hash": hash_token(token),
                                        "gemini_api_key": ""})
    app = create_app(settings)
    app.state.rt["firestore_sync"] = fs.make()
    client = TestClient(app)
    def adapter(req):
        r = client.request(req.method, req.url.raw_path.decode(), headers=dict(req.headers), content=req.content)
        if req.url.path.endswith("/begin-step") and json.loads(req.content)["agent_id"] == "judgment-verifier":
            data = r.json()
            data["handoffs"] = [x for x in data["handoffs"] if x["source_agent"] != "sci-research"]
            return httpx.Response(r.status_code, json=data)
        return httpx.Response(r.status_code, content=r.content, headers=dict(r.headers))
    bridge = CloudBridgeClient("https://synthetic.run.app", token,
                               http_client=httpx.Client(transport=httpx.MockTransport(adapter)))
    rt = build_runtime(settings)
    seen = []
    async def tools(_, aid, goal):
        seen.append(aid)
        return {"tool_calls": [{"tool": "fixture", "ok": True}],
                "evidence": court("SCI") if aid == "sci-research" else {}}
    monkeypatch.setattr(worker, "_gather_specialist_context", tools)
    monkeypatch.setattr(worker, "build_runtime", lambda _: rt)
    outcome = await worker.execute_cloud_run(run_id="a2a-dropped", settings=settings, bridge=bridge, pace_seconds=0)
    assert outcome["status"] == "blocked_lease_unverified"
    assert seen == agents[:2]
    assert make().get("a2a-dropped")["inflight"] == "judgment-verifier"


def fixture_evidence(aid):
    repo = {"repo_map": {"ok": True, "files_sampled": 12, "branch": "PRIVATE"}}
    fixtures = {
        "chief-supervisor": {"quota_snapshot": {"calls": 2, "total_tokens": 30}},
        "database-engineer": {"db": {"integrity": {"sqlite_ok": True}, "chain": {"ok": True, "checked": 7}}},
        "qa-testing": {"tests": {"repo_available": True, "unit_test_files": 44}},
        "sci-research": court("SCI"), "phhc-research": court("PHHC"),
        "statutory-research": court("INDIACODE"),
        "judgment-verifier": {"judgments": [{"is_sample": False, "has_hash": True, "citation": "PRIVATE"}]},
        "rag-engineer": {"rag": {"details": {"in_sync": True, "judgments_indexed": 5, "judgments_total": 5}}},
        "legal-content": {"rag": {"details": {"in_sync": True, "judgments_indexed": 5, "judgments_total": 5}}},
        "cybersecurity": {"security_scan": {"counts_by_severity": {"high": 1, "low": 3},
                                            "files_scanned": 40, "findings_count": 4}},
        "devops-deployment": {"integrations": {"github": "connected", "firestore": "needs_review"}},
        "website-monitor": {"integrations": {"hosting": "degraded", "health_monitor": "connected"}},
        "performance-optimizer": {"perf": {"ok": True, "total_bytes": 200_000}},
        "resource-cost-manager": {"daily_usage": {"requests_remaining": 3, "cap_remaining": 80, "free_tier_only": True},
                                  "monthly_cloud_budget": {"minutes_remaining_before_stop": 40}},
        "independent-auditor": {"audit_chain": {"ok": True, "checked": 9}},
    }
    return fixtures.get(aid, repo)


def test_all_21_roles_emit_typed_observations_and_receipts_remain_bounded(durable):
    _, make = durable
    agents = [a.id for a in AGENTS]
    lease = start(make, agents)
    for aid in agents:
        receipts = begin(make(), lease, aid)
        assert validate_receipts(lease["id"], aid, receipts) == receipts
        assert len(receipts) <= (20 if aid == "independent-auditor" else 5)
        assert all(r["version"] == 2 and r["observations"] for r in receipts)
        finish(make(), lease, aid, fixture_evidence(aid))
    job = make().get(lease["id"])
    assert len(job["agent_outputs"]) == 21
    assert all(o["observations"] for o in job["agent_outputs"])
    assert len(job["agent_handoffs"]["independent-auditor"]) == 20
    assert len(json.dumps(job).encode()) < 120_000
    assert "PRIVATE" not in json.dumps(job)
    make().progress(lease["id"], lease["worker_id"], lease["fence"], {"status": "completed"})


@pytest.mark.asyncio
async def test_verified_receipts_reach_actual_prompt_builder_as_advisory_data(durable, monkeypatch):
    from lexagent import cloud_worker as worker
    from lexagent.model_router import ModelResult
    _, make = durable
    lease = start(make, ["chief-supervisor", "sci-research", "phhc-research", "judgment-verifier"])
    for aid in ("chief-supervisor", "sci-research", "phhc-research"):
        begin(make(), lease, aid)
        finish(make(), lease, aid, fixture_evidence(aid))
    receipts = begin(make(), lease, "judgment-verifier")
    captured = {}
    class FakeRouter:
        async def complete(self, **kwargs):
            captured.update(kwargs)
            return ModelResult(ok=True, provider="none", model="none", text="fixture reasoning",
                               inference_type="mock")
    async def tools(*args):
        return {"tool_calls": [], "evidence": {}}
    monkeypatch.setattr(worker, "_gather_specialist_context", tools)
    output = await worker.run_agent_step({"router": FakeRouter()}, "judgment-verifier",
        "Inspect source availability", run_id=lease["id"], extra_context={"handoffs": receipts}, use_llm=True)
    prompt = captured["user_prompt"]
    assert "sci-research" in prompt and "phhc-research" in prompt
    assert "source_manual_required" in prompt and "source_http_status" in prompt
    assert "not legal authenticity, budget or tool authority" in prompt
    assert "NEVER_FORWARD_RAW_MODEL_TEXT" not in prompt and captured["enforce_pii_guard"] is True
    assert output["inference_type"] == "mock"
