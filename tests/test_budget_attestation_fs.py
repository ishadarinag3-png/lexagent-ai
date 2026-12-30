"""Firestore REST v1 compatibility and fail-closed tests for provision_authority()."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
import json

from copy import deepcopy
import threading

import httpx
import pytest

from lexagent.durable_budget import DurableBudget
from lexagent.durable_execution import DurableExecution, ExecutionDenied, _fields
from lexagent.firestore_sync import FirestoreSync


class _FirestoreFixture:
    def __init__(self):
        self.docs = {}
        self.version = 0
        self.lock = threading.RLock()
        self.now = datetime.now(timezone.utc)

    def put(self, table, key, fields):
        name = FirestoreSync("synthetic", "isolated", token_provider=lambda: "fake")._doc_path(table, key)
        self.version += 1
        self.docs[name] = {"name": name, "fields": deepcopy(fields), "updateTime": str(self.version)}

    def handle(self, req):
        name = req.url.path.removeprefix("/v1/")
        if req.method == "GET":
            with self.lock:
                if name in self.docs:
                    return httpx.Response(200, json=deepcopy(self.docs[name]))
                return httpx.Response(404)
        writes = json.loads(req.content)["writes"]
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
            return httpx.Response(200, json={"commitTime": str(self.version), "writeResults": [{} for _ in writes]})


def _make_tracked_store(tmp_settings, *, clock=None, get_override=None, commit_override=None):
    fs = _FirestoreFixture()
    if clock is not None:
        fs.now = clock
    commits = []
    gets = []

    def handle(req):
        if req.method == "GET":
            gets.append(str(req.url))
            if get_override is not None:
                resp = get_override(req)
                if resp is not None:
                    return resp
            return fs.handle(req)
        writes = json.loads(req.content)["writes"]
        commits.append(writes)
        if commit_override is not None:
            resp = commit_override(req, writes)
            if resp is not None:
                return resp
        return fs.handle(req)

    from lexagent.firestore_sync import FirestoreSync
    sync = FirestoreSync(
        "synthetic",
        "isolated",
        token_provider=lambda: "fake",
        http_client=httpx.Client(transport=httpx.MockTransport(handle)),
    )
    return fs, sync, DurableExecution(sync, tmp_settings, clock=lambda: fs.now), gets, commits


@pytest.mark.parametrize("bad_minutes", [True, False, 1.5, 0.0, "10", None, -1])
def test_provision_authority_rejects_non_int_and_negative_minutes(tmp_settings, bad_minutes):
    _, _, store, gets, commits = _make_tracked_store(tmp_settings)
    with pytest.raises(ExecutionDenied):
        store.provision_authority(bad_minutes)
    assert gets == [] and commits == []


def test_provision_authority_rejects_over_cap_bad_cap_and_non_free_tier(tmp_settings):
    cap = tmp_settings.monthly_actions_minute_cap
    _, _, store, gets, commits = _make_tracked_store(tmp_settings)
    with pytest.raises(ExecutionDenied):
        store.provision_authority(cap + 1)
    assert gets == [] and commits == []

    for bad_settings in (
        replace(tmp_settings, free_tier_only=False),
        replace(tmp_settings, monthly_actions_minute_cap=True),
        replace(tmp_settings, monthly_actions_minute_cap=100.5),
        replace(tmp_settings, monthly_actions_minute_cap=2001),
    ):
        _, _, bad_store, bad_gets, bad_commits = _make_tracked_store(bad_settings)
        with pytest.raises(ExecutionDenied):
            bad_store.provision_authority(0)
        assert bad_gets == [] and bad_commits == []


@pytest.mark.parametrize("status", [401, 403, 429, 500, 503])
def test_budget_authority_http_error_fails_closed_without_half_provision(tmp_settings, status):
    def get_override(req):
        if "budget_authority" in str(req.url):
            return httpx.Response(status, request=req)
        return None

    fs, _, store, _, commits = _make_tracked_store(tmp_settings, get_override=get_override)
    with pytest.raises(ExecutionDenied):
        store.provision_authority(10)
    assert commits == []
    assert fs.docs == {}


@pytest.mark.parametrize(
    "exc_factory",
    [
        lambda req: httpx.ConnectError("network down", request=req),
        lambda req: httpx.ReadTimeout("timeout", request=req),
        lambda req: RuntimeError("auth failed"),
    ],
)
def test_budget_authority_transport_and_runtime_errors_fail_closed(tmp_settings, exc_factory):
    def get_override(req):
        if "budget_authority" in str(req.url):
            raise exc_factory(req)
        return None

    fs, _, store, _, commits = _make_tracked_store(tmp_settings, get_override=get_override)
    with pytest.raises(ExecutionDenied):
        store.provision_authority(10)
    assert commits == []
    assert fs.docs == {}


def test_budget_authority_headers_runtime_error_fails_closed(tmp_settings, monkeypatch):
    fs, sync, store, _, commits = _make_tracked_store(tmp_settings)
    real_headers = sync._headers
    calls = {"n": 0}

    def flaky_headers():
        calls["n"] += 1
        if calls["n"] == 2:
            raise RuntimeError("token refresh failed")
        return real_headers()

    monkeypatch.setattr(sync, "_headers", flaky_headers)
    with pytest.raises(ExecutionDenied):
        store.provision_authority(10)
    assert commits == []
    assert fs.docs == {}


@pytest.mark.parametrize("status", [200, 404])
def test_observes_server_date_header_from_budget_authority_get(tmp_settings, status):
    local_now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    server_now = local_now + timedelta(minutes=5)
    date_header = format_datetime(server_now, usegmt=True)
    day = local_now.strftime("%Y-%m-%d")

    def get_override(req):
        if "budget_authority" in str(req.url):
            body = {"name": "x", "fields": {}, "updateTime": "1"} if status == 200 else None
            return httpx.Response(status, json=body, headers={"Date": date_header}, request=req)
        return None

    fs, sync, store, _, commits = _make_tracked_store(tmp_settings, clock=local_now, get_override=get_override)
    result = store.provision_authority(15)
    assert result["day"] == day
    assert store.now() >= server_now
    assert store.now() < server_now + timedelta(seconds=10)
    if status == 404:
        assert len(commits) == 1
        day_doc = fs.docs[sync._doc_path("budget_authority", day)]
        verified_at = datetime.fromisoformat(day_doc["fields"]["verified_at"]["stringValue"])
        assert verified_at >= server_now


def test_error_response_date_header_does_not_advance_anchor(tmp_settings):
    local_now = datetime(2026, 12, 30, 12, 0, 0, tzinfo=timezone.utc)
    server_now = local_now + timedelta(hours=2)
    date_header = format_datetime(server_now, usegmt=True)

    def get_override(req):
        if "budget_authority" in str(req.url):
            return httpx.Response(500, headers={"Date": date_header}, request=req)
        return None

    _, _, store, _, commits = _make_tracked_store(tmp_settings, clock=local_now, get_override=get_override)
    with pytest.raises(ExecutionDenied):
        store.provision_authority(10)
    assert store.now() == local_now
    assert commits == []


def test_both_missing_committed_atomically_with_firestore_v1_types(tmp_settings):
    now = datetime.now(timezone.utc)
    month, day = now.strftime("%Y-%m"), now.strftime("%Y-%m-%d")
    fs, sync, store, _, commits = _make_tracked_store(tmp_settings, clock=now)

    result = store.provision_authority(42)
    assert result == {"created": ["month", "day"], "month": month, "day": day}
    assert len(commits) == 1
    assert len(commits[0]) == 4
    assert all(w["currentDocument"] == {"exists": False} for w in commits[0])

    month_doc = json.loads(fs.docs[sync._doc_path("execution_monthly", month)]["fields"]["state"]["stringValue"])
    assert month_doc == {
        "month": month,
        "enabled": True,
        "free_tier_verified": True,
        "cap": tmp_settings.monthly_actions_minute_cap,
        "reserved_minutes": 42,
        "actual_minutes": 42,
    }

    fields = fs.docs[sync._doc_path("budget_authority", day)]["fields"]
    assert set(fields) == {
        "date",
        "enabled",
        "free_tier_verified",
        "verified_by",
        "provider",
        "authority_version",
        "verified_at",
        "calls",
        "tokens",
        "request_cap",
        "token_cap",
    }
    for key in ("date", "verified_by", "provider", "verified_at"):
        assert list(fields[key]) == ["stringValue"] and type(fields[key]["stringValue"]) is str
    for key in ("enabled", "free_tier_verified"):
        assert fields[key] == {"booleanValue": True} and type(fields[key]["booleanValue"]) is bool
    for key, expected in (
        ("authority_version", "1"),
        ("calls", "0"),
        ("tokens", "0"),
        ("request_cap", str(tmp_settings.daily_request_cap)),
        ("token_cap", str(tmp_settings.daily_token_cap)),
    ):
        assert fields[key] == {"integerValue": expected} and type(fields[key]["integerValue"]) is str

    budget = DurableBudget(sync, tmp_settings)
    snap = budget.snapshot()
    assert snap is not None and snap["calls"] == 0 and snap["total_tokens"] == 0
    assert budget.reserve(100) is True
    assert budget.snapshot()["total_tokens"] == 100


def test_atomic_commit_failure_leaves_neither_document_created(tmp_settings):
    def commit_override(req, writes):
        return httpx.Response(409, json={"error": {"status": "ABORTED"}}, request=req)

    fs, _, store, _, commits = _make_tracked_store(tmp_settings, commit_override=commit_override)
    with pytest.raises(ExecutionDenied):
        store.provision_authority(10)
    assert len(commits) == 1
    assert fs.docs == {}


def test_partial_provision_and_idempotency_never_overwrite_existing_counters(tmp_settings):
    now = datetime.now(timezone.utc)
    month, day = now.strftime("%Y-%m"), now.strftime("%Y-%m-%d")

    # Case 1: day exists, month missing -> creates only month in 1 commit
    fs1, sync1, store1, _, commits1 = _make_tracked_store(tmp_settings, clock=now)
    day_fields = {
        "date": {"stringValue": day},
        "enabled": {"booleanValue": True},
        "free_tier_verified": {"booleanValue": True},
        "verified_by": {"stringValue": tmp_settings.owner_email},
        "provider": {"stringValue": "test-provider"},
        "authority_version": {"integerValue": "1"},
        "verified_at": {"stringValue": now.isoformat()},
        "calls": {"integerValue": "7"},
        "tokens": {"integerValue": "345"},
        "request_cap": {"integerValue": str(tmp_settings.daily_request_cap)},
        "token_cap": {"integerValue": str(tmp_settings.daily_token_cap)},
    }
    fs1.put("budget_authority", day, day_fields)
    day_ver_before = fs1.docs[sync1._doc_path("budget_authority", day)]["updateTime"]
    assert store1.provision_authority(12) == {"created": ["month"], "month": month, "day": day}
    assert len(commits1) == 1 and len(commits1[0]) == 2
    assert fs1.docs[sync1._doc_path("budget_authority", day)]["updateTime"] == day_ver_before
    assert fs1.docs[sync1._doc_path("budget_authority", day)]["fields"]["calls"] == {"integerValue": "7"}
    assert fs1.docs[sync1._doc_path("budget_authority", day)]["fields"]["tokens"] == {"integerValue": "345"}

    # Re-run when both exist -> 0 commits, nothing overwritten
    month_ver_before = fs1.docs[sync1._doc_path("execution_monthly", month)]["updateTime"]
    assert store1.provision_authority(0) == {"created": [], "month": month, "day": day}
    assert len(commits1) == 1
    assert fs1.docs[sync1._doc_path("execution_monthly", month)]["updateTime"] == month_ver_before
    assert fs1.docs[sync1._doc_path("budget_authority", day)]["updateTime"] == day_ver_before

    # Case 2: month exists, day missing -> creates only day in 1 commit
    fs2, sync2, store2, _, commits2 = _make_tracked_store(tmp_settings, clock=now)
    fs2.put(
        "execution_monthly",
        month,
        _fields({
            "month": month,
            "enabled": True,
            "free_tier_verified": True,
            "cap": tmp_settings.monthly_actions_minute_cap,
            "reserved_minutes": 50,
            "actual_minutes": 20,
        }),
    )
    month_ver2 = fs2.docs[sync2._doc_path("execution_monthly", month)]["updateTime"]
    assert store2.provision_authority(0) == {"created": ["day"], "month": month, "day": day}
    assert len(commits2) == 1 and len(commits2[0]) == 2
    assert fs2.docs[sync2._doc_path("execution_monthly", month)]["updateTime"] == month_ver2
    month_state = json.loads(fs2.docs[sync2._doc_path("execution_monthly", month)]["fields"]["state"]["stringValue"])
    assert month_state["reserved_minutes"] == 50 and month_state["actual_minutes"] == 20
