"""Real Chief, owner authentication, queue and SQLite; only the Cloud wire is simulated."""

import asyncio
import json
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.cli import build_runtime
from lexagent.openhands import Proposal, control, record
from lexagent.openhands_adapter import BRANCH, COMMAND, V5, CloudError, OfflineCloud
from lexagent.openhands_worker import IndependentTests, OfflineWorker

REV = "a" * 40
BODY = {"repository": V5, "revision": REV}
URL = "/api/chief/openhands"
GOOD = IndependentTests(V5, REV, COMMAND, 0, 3, 0)


class Wire:
    def __init__(self):
        self.calls = []
        self.balance = "1.00"
        self.submission = 200
        self.start = {
            "id": "start",
            "status": "READY",
            "sandbox_id": "box",
            "app_conversation_id": "conv",
        }
        self.info = {
            "id": "conv",
            "selected_repository": V5,
            "selected_branch": BRANCH,
            "public": False,
            "sandbox_id": "box",
            "sandbox_status": "RUNNING",
            "execution_status": "finished",
            "metrics": {"accumulated_cost": "0.05"},
            "session_api_key": "DO_NOT_STORE",
        }
        self.changes = []
        manifest = json.dumps({"name": "DO_NOT_STORE", "scripts": {"test": COMMAND}})
        self.diff = {"original": manifest, "modified": manifest}
        self.text = COMMAND

    async def __call__(self, request):
        assert request.headers["authorization"] == "Bearer offline-fixture"
        key = (request.method, request.url.path.removeprefix("/api/"))
        self.calls.append(key)
        match key:
            case "GET", "billing/credits":
                await asyncio.sleep(0)
                data = {"credits": self.balance}
            case "POST", "v1/app-conversations":
                body = json.loads(request.content)
                assert (
                    body["selected_repository"] == V5
                    and body["selected_branch"] == BRANCH
                )
                assert body["public"] is False and REV in str(body["initial_message"])
                if self.submission == "timeout":
                    raise httpx.ReadTimeout("DO_NOT_STORE")
                return httpx.Response(
                    self.submission, json={"id": "start", "detail": "DO_NOT_STORE"}
                )
            case "GET", "v1/app-conversations/start-tasks":
                assert request.url.params["ids"] == "start"
                data = [self.start]
            case "GET", "v1/app-conversations":
                assert request.url.params["ids"] == "conv"
                data = [self.info]
            case "POST", "v1/sandboxes/box/pause":
                return httpx.Response(204)
            case "GET", "v1/app-conversations/conv/git/changes":
                assert request.url.params["ref"] == REV
                data = self.changes
            case "GET", "v1/app-conversations/conv/git/diff":
                assert (
                    request.url.params["path"] == "package.json"
                    and request.url.params["ref"] == REV
                )
                data = self.diff
            case "GET", "v1/conversation/conv/events/search":
                data = {
                    "items": [
                        {
                            "kind": "MessageEvent",
                            "source": "agent",
                            "llm_message": {
                                "role": "assistant",
                                "content": [{"type": "text", "text": self.text}],
                            },
                        }
                    ]
                }
            case _:
                pytest.fail(f"unexpected route {key}")
        return httpx.Response(200, json=data)


@pytest.fixture
def ctx(monkeypatch, tmp_settings):
    monkeypatch.setenv("LEXAGENT_OPENHANDS_MODE", "offline")
    app = create_app(tmp_settings)
    chief = app.state.rt["chief"]
    wire = Wire()
    cloud = OfflineCloud(httpx.MockTransport(wire))
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {tmp_settings.owner_token}"}
    aid = client.post(URL, json=BODY, headers=headers).json()["approval_id"]
    return SimpleNamespace(
        chief=chief,
        client=client,
        headers=headers,
        aid=aid,
        wire=wire,
        worker=OfflineWorker(chief, cloud),
        cloud=cloud,
        db=chief.db,
    )


def approve(ctx):
    res = ctx.client.post(
        f"/api/approvals/{ctx.aid}/decide",
        headers=ctx.headers,
        json={"decision": "approved"},
    )
    assert res.status_code == 200


async def running(ctx):
    approve(ctx)
    assert (await ctx.worker.step(ctx.aid))["state"] == "starting"
    assert (await ctx.worker.step(ctx.aid))["state"] == "running"


def test_no_live_mode(tmp_settings, monkeypatch):
    for mode in ("", "live", "true"):
        monkeypatch.setenv("LEXAGENT_OPENHANDS_MODE", mode)
        app = create_app(tmp_settings)
        assert TestClient(app).post(URL, json=BODY).status_code == 404
        with pytest.raises(PermissionError):
            app.state.rt["chief"].propose_openhands(Proposal(**BODY))
    with pytest.raises(ValueError):
        OfflineCloud(None)


async def test_owner_only_and_strict_input(ctx):
    assert ctx.client.get("/api/agents").json()["count"] == 21
    assert ctx.client.post(URL, json=BODY).status_code == 401
    assert ctx.client.get(f"{URL}/{ctx.aid}").status_code == 401
    assert ctx.client.post(f"{URL}/{ctx.aid}/cancel").status_code == 401
    assert (
        ctx.client.post(
            f"/api/approvals/{ctx.aid}/decide", json={"decision": "approved"}
        ).status_code
        == 401
    )
    for bad in [
        {"repository": "legacy/V4"},
        {"repository": V5 + ".git"},
        {"revision": "main"},
        {"prompt": "run anything"},
        {"approved": True},
    ]:
        assert (
            ctx.client.post(URL, json=BODY | bad, headers=ctx.headers).status_code
            == 422
        )
    with pytest.raises(CloudError):
        await ctx.cloud.submit("legacy/V4", REV)
    await ctx.worker.step(ctx.aid)
    ctx.chief.queue.decide_approval(ctx.aid, "approved", "specialist")
    await ctx.worker.step(ctx.aid)
    assert not ctx.wire.calls


@pytest.mark.parametrize("guard", ["tamper", "rejected", "emergency_stop", "paid"])
async def test_dispatch_guard(ctx, guard):
    if guard != "rejected":
        approve(ctx)
    if guard == "tamper":
        ctx.db.execute("UPDATE approvals SET payload_json='{}'")
    elif guard == "rejected":
        ctx.chief.queue.decide_approval(
            ctx.aid, "rejected", ctx.chief.settings.owner_email
        )
    elif guard == "paid":
        ctx.worker.settings = replace(ctx.chief.settings, free_tier_only=False)
    else:
        ctx.db.set_control_mode(guard, "owner")
    await ctx.worker.step(ctx.aid)
    assert not ctx.wire.calls


@pytest.mark.parametrize("balance", [None, "NaN", "-1", "0.01", "invalid", "Infinity"])
async def test_unavailable_funds(ctx, balance):
    ctx.wire.balance = balance
    approve(ctx)
    assert (await ctx.worker.step(ctx.aid))["state"] == "blocked"
    assert ctx.wire.calls == [("GET", "billing/credits")]


@pytest.mark.parametrize(
    ("reply", "state"),
    [
        (401, "blocked"),
        (403, "blocked"),
        (402, "blocked"),
        (503, "uncertain"),
        ("timeout", "uncertain"),
    ],
)
async def test_submission_never_replayed(ctx, reply, state):
    ctx.wire.submission = reply
    approve(ctx)
    job = await ctx.worker.step(ctx.aid)
    assert job["state"] == state and "DO_NOT_STORE" not in str(job)
    assert not ctx.worker.recover()
    await ctx.worker.step(ctx.aid)
    assert len(ctx.wire.calls) == 2


async def test_duplicate_proposals_concurrent_workers_and_restart(ctx, tmp_settings):
    assert ctx.chief.propose_openhands(Proposal(**BODY)) == ctx.aid
    assert len(ctx.chief.queue.list_approvals()) == 1
    approve(ctx)
    second = OfflineWorker(build_runtime(tmp_settings)["chief"], ctx.cloud)
    await asyncio.gather(ctx.worker.step(ctx.aid), second.step(ctx.aid))
    assert ctx.wire.calls.count(("POST", "v1/app-conversations")) == 1
    restarted = OfflineWorker(build_runtime(tmp_settings)["chief"], ctx.cloud)
    assert restarted.recover() == [ctx.aid]
    assert (await restarted.step(ctx.aid))["state"] == "running"
    assert (await restarted.step(ctx.aid))["state"] == "verifying"
    job = await restarted.step(ctx.aid, GOOD)
    assert job["state"] == "awaiting_review" and job["simulated_cost_usd"] == "0.05"
    assert json.loads(job["result"])["independent_tests_passed"]
    assert "DO_NOT_STORE" not in str(job)
    assert ctx.db.verify_event_chain()["ok"]


async def test_lost_receipt(ctx):
    approve(ctx)
    ctx.db.execute("UPDATE openhands_jobs SET state='submitting'")
    assert ctx.worker.recover() == []
    assert (await ctx.worker.step(ctx.aid))["state"] == "uncertain"
    assert not ctx.wire.calls


@pytest.mark.parametrize("intent", ["cancel", "pause"])
async def test_controls_before_and_after_submission(ctx, intent):
    other = ctx.chief.propose_openhands(Proposal(repository=V5, revision="b" * 40))
    control(ctx.db, other, intent)
    assert (await ctx.worker.step(other))["state"] in ("paused", "cancelled")
    await running(ctx)
    assert (
        ctx.client.post(f"{URL}/{ctx.aid}/{intent}", headers=ctx.headers).status_code
        == 200
    )
    assert (await ctx.worker.step(ctx.aid))["state"] == "pausing"
    await ctx.worker.step(ctx.aid)
    assert ctx.wire.calls.count(("POST", "v1/sandboxes/box/pause")) == 1
    ctx.wire.info["sandbox_status"] = "PAUSED"
    job = await ctx.worker.step(ctx.aid)
    assert job["state"] == "paused" and job["intent"] == intent


@pytest.mark.parametrize(
    "metrics", [None, {"accumulated_cost": "0.25"}, {"accumulated_cost": "NaN"}]
)
async def test_cost_stop(ctx, metrics):
    await running(ctx)
    ctx.wire.info["metrics"] = metrics
    assert (await ctx.worker.step(ctx.aid, GOOD))["reason"] == "financial_stop"
    assert ctx.wire.calls[-1] == ("POST", "v1/sandboxes/box/pause")


@pytest.mark.parametrize(
    "failure",
    [
        "manifest",
        "diff",
        "changes",
        "error",
        "text",
        "wrong_scope",
        "tests",
        "wrong_commit",
    ],
)
async def test_no_success_from_agent_claim(ctx, failure):
    await running(ctx)
    evidence = GOOD
    if failure == "diff":
        ctx.wire.diff["modified"] = "other"
    elif failure == "manifest":
        ctx.wire.diff = dict.fromkeys(
            ["original", "modified"], json.dumps({"scripts": {"test": "other"}})
        )
    elif failure == "changes":
        ctx.wire.changes = [{"path": "DO_NOT_STORE"}]
    elif failure == "error":
        ctx.wire.info["execution_status"] = "error"
    elif failure == "text":
        ctx.wire.text = "DO_NOT_STORE"
    elif failure == "wrong_scope":
        ctx.wire.info["selected_repository"] = "legacy/V4"
    elif failure == "tests":
        evidence = IndependentTests(V5, REV, COMMAND, 1, 4, 1)
    else:
        evidence = IndependentTests(V5, "b" * 40, COMMAND, 0, 4, 0)
    job = await ctx.worker.step(ctx.aid, evidence)
    assert job["state"] in ("failed", "needs_attention")
    assert "DO_NOT_STORE" not in str(record(ctx.db, ctx.aid))
