from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import threading
import httpx
from lexagent.firestore_sync import FirestoreSync
from lexagent.durable_budget import DurableBudget


def test_shared_atomic_budget_two_clients_and_restart(tmp_settings):
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    fields = {"date": {"stringValue": day}, "enabled": {"booleanValue": True},
              "free_tier_verified": {"booleanValue": True}, "verified_by": {"stringValue": tmp_settings.owner_email}, "provider": {"stringValue": "test-provider"}, "authority_version": {"integerValue": "1"}, "verified_at": {"stringValue": datetime.now(timezone.utc).isoformat()},
              "calls": {"integerValue": str(tmp_settings.daily_request_cap - 1)},
              "tokens": {"integerValue": "0"},
              "request_cap": {"integerValue": str(tmp_settings.daily_request_cap)},
              "token_cap": {"integerValue": str(tmp_settings.daily_token_cap)}}
    lock = threading.Lock()
    barrier = threading.Barrier(2)
    state = {"version": 1, "fields": fields, "receipts": set(), "reads": 0}
    def handler(request):
        import json
        if request.method == "GET":
            with lock:
                snapshot = {"updateTime": str(state["version"]), "fields": dict(state["fields"])}
                state["reads"] += 1
                wait = state["reads"] <= 2
            if wait:
                barrier.wait(timeout=5)
            return httpx.Response(200, json=snapshot)
        writes = json.loads(request.content)["writes"]
        with lock:
            receipt = writes[1]["update"]["name"]
            if (writes[0]["currentDocument"]["updateTime"] != str(state["version"])
                    or receipt in state["receipts"]):
                return httpx.Response(409, json={"error": "precondition"})
            state["fields"] = writes[0]["update"]["fields"]
            state["version"] += 1
            state["receipts"].add(receipt)
            return httpx.Response(200, json={"commitTime": "now", "writeResults": [{}, {}]})
    def make():
        sync = FirestoreSync("synthetic", "isolated", token_provider=lambda: "fake",
                             http_client=httpx.Client(transport=httpx.MockTransport(handler)))
        return DurableBudget(sync, tmp_settings)
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda _: make().reserve(100), range(2)))
    assert sorted(results) == [False, True]
    assert len(state["receipts"]) == 1
    assert not make().reserve(100)  # replacement process shares exhausted ledger
    assert int(state["fields"]["calls"]["integerValue"]) == tmp_settings.daily_request_cap


def test_missing_and_ambiguous_fail_closed(tmp_settings):
    for status in (404, 403, 503):
        fs = FirestoreSync("synthetic", "isolated", token_provider=lambda: "fake",
             http_client=httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(status))))
        assert not DurableBudget(fs, tmp_settings).reserve(1)


def test_scoped_budget_route_fail_closed(tmp_settings):
    from fastapi.testclient import TestClient
    from lexagent.api import create_app
    from lexagent.security import hash_token
    read, worker = "read-" + "r" * 32, "worker-" + "w" * 32
    s = tmp_settings.__class__(**{**tmp_settings.__dict__, "read_token_hash": hash_token(read),
                                   "worker_token_hash": hash_token(worker)})
    client = TestClient(create_app(s))
    path = "/api/cloud/budget/reserve"
    assert client.post(path, json={"tokens": 1}).status_code == 401
    assert client.post(path, headers={"Authorization": "Bearer " + read}, json={"tokens": 1}).status_code == 401
    assert client.post(path, headers={"Authorization": "Bearer " + worker}, json={"tokens": 1}).status_code == 503


async def test_real_router_path_denies_before_http(tmp_settings, tmp_db, monkeypatch):
    from lexagent.model_router import ModelRouter
    from unittest.mock import Mock
    s = tmp_settings.__class__(**{**tmp_settings.__dict__, "gemini_api_key": "synthetic-no-provider"})
    router = ModelRouter(s, tmp_db)
    client = Mock(side_effect=AssertionError("provider transport must not initialize"))
    monkeypatch.setattr(httpx, "AsyncClient", client)
    monkeypatch.setattr(httpx, "Client", client)
    assert not router.discover_gemini_models()["ok"]
    result = await router.complete(capability="fast", agent_id="chief-supervisor",
        system_prompt="test", user_prompt="synthetic", max_tokens=20)
    assert result.inference_type == "blocked_quota"
    client.assert_not_called()
