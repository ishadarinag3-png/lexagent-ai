"""Canonical statute candidate pilot: offline REST fixture, no live provider/portal.

The independent Firestore fixture enforces real commit preconditions and can
simulate lost responses, concurrent requests and new process instances.
"""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import threading

import pytest

from lexagent.durable_execution import ExecutionDenied, _fields
from lexagent.durable_provisions import DurableProvisions, TABLE, source_manifest
from lexagent.service_tasks import ServiceTaskError
from test_durable_execution import durable
from test_durable_service_tasks import install
from test_service_tasks import READ, SUBMIT, APPROVE, WORKER, _h, _client

BASE = "/api/service/provisions"


def candidate(index=0, **extra):
    source = source_manifest()[index]
    return {"act": source["act"], "source_url": source["source_url"], **extra}


def test_manifest_staging_duplicate_and_owner_review(tmp_settings, durable):
    fs, _ = durable
    c, s, _ = install(tmp_settings, durable)
    sources = c.get("/api/service/provision-sources", headers=_h(READ))
    assert sources.status_code == 200
    assert sources.json()["count"] == 3
    assert all(x["source_as_of"] == "2025-10-06" for x in sources.json()["items"])
    assert c.get(BASE, headers=_h(READ)).json() == {"items": [], "count": 0}
    body = candidate(source_sha256="a" * 64)
    staged = c.post(BASE, headers=_h(SUBMIT), json=body)
    assert staged.status_code == 201, staged.text
    row = staged.json()
    assert row["created"] is True and row["status"] == "pending_review"
    assert row["source_sha256_asserted"] is True and row["source_sha256"] == "a" * 64
    assert row["id"] == "prov_" + sha256(body["source_url"].encode()).hexdigest()
    assert c.post(BASE, headers=_h(SUBMIT), json=body).status_code == 200
    # Replacement app uses the same canonical Firestore rather than SQLite.
    new, _, _ = install(tmp_settings, durable)
    listed = new.get(BASE, headers=_h(READ)).json()
    assert listed["count"] == 1 and listed["items"][0] == {k:v for k,v in row.items() if k != "created"}
    review_path = BASE + "/" + row["id"] + "/review"
    for token in (APPROVE, SUBMIT, READ, WORKER):
        assert new.post(review_path, headers=_h(token), json={"decision": "approved"}).status_code == 401
    # Owner approval is terminal metadata review, not authentication of bytes or law.
    done = new.post(review_path, headers=_h(s.owner_token), json={"decision": "approved"})
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "approved_metadata_only"
    assert done.json()["source_sha256_asserted"] is True
    assert new.post(review_path, headers=_h(s.owner_token), json={"decision": "rejected"}).status_code == 409
    replay = new.post(BASE, headers=_h(SUBMIT), json=body)
    assert replay.status_code == 200 and replay.json()["status"] == "approved_metadata_only"
    assert replay.json()["created"] is False
    assert new.post(BASE, headers=_h(SUBMIT), json=candidate(source_sha256="b" * 64)).status_code == 409
    assert new.post(BASE, headers=_h(SUBMIT), json=candidate()).status_code == 409
    canonical = [x for name, x in fs.docs.items() if f"/lex_{TABLE}/" in name]
    assert len(canonical) == 1
    assert "published" not in json.dumps(canonical) and "source_sha256_asserted" in json.dumps(canonical)


def test_reject_scope_privacy_and_strict_manifest(tmp_settings, durable):
    fs, _ = durable
    c, s, _ = install(tmp_settings, durable)
    valid = candidate()
    for token in (READ, WORKER, APPROVE):
        assert c.post(BASE, headers=_h(token), json=valid).status_code == 401
    assert c.get(BASE).status_code == 401
    assert c.get(BASE, headers=_h(SUBMIT)).status_code == 401
    assert c.get("/api/service/provision-sources", headers=_h(WORKER)).status_code == 401
    private = "raw-client-data-do-not-persist"
    bad = [
        {**valid, "source_url": valid["source_url"] + "?x=" + private},
        {**valid, "source_url": valid["source_url"] + "#page=1"},
        {**valid, "source_url": "https://www.indiacode.nic.in/bitstream/123456789/20062/1/a202345.pdf"},
        {**valid, "source_url": "https://indiacode.gov.in.evil.invalid/content"},
        {**valid, "source_url": "https://indiacode.gov.in@evil.invalid/content"},
        {**valid, "act": "BNS"}, {**valid, "act": source_manifest()[1]["act"]},
        {**valid, "act": private}, {**valid, "source_sha256": private},
        {**valid, "source_sha256": "A" * 64}, {**valid, "source_sha256": None},
        {**valid, "text": private}, {**valid, "status": "published"},
        {**valid, "source_sha256_asserted": False}, [],
    ]
    for payload in bad:
        res = c.post(BASE, headers=_h(SUBMIT), json=payload)
        assert res.status_code == 422, res.text
        assert private not in res.text
    duplicate_json = json.dumps(valid)[:-1] + ',"act": "' + private + '"}'
    for raw in (duplicate_json, 'not-json-' + private, private * 100):
        response = c.post(BASE, headers=_h(SUBMIT), content=raw)
        assert response.status_code == 422 and private not in response.text
    assert c.get(BASE, headers=_h(READ)).json()["count"] == 0
    assert private not in json.dumps(fs.docs)
    # Owner can stage without a hash, and its absent/unverified state is preserved.
    out = c.post(BASE, headers=_h(s.owner_token), json=valid)
    assert out.status_code == 201 and "source_sha256" not in out.json()
    path = BASE + "/" + out.json()["id"] + "/review"
    assert c.post(path, headers=_h(s.owner_token), json={"decision": "published"}).status_code == 422
    assert c.post(path, headers=_h(s.owner_token), json={"decision": "approved", "text": private}).status_code == 422
    assert c.post(path, headers=_h(s.owner_token), json={"decision": "rejected"}).json()["status"] == "rejected"
    assert private not in json.dumps(fs.docs)


def test_canonical_unavailable_and_control_stops_writes(tmp_settings, durable):
    c, s = _client(tmp_settings)
    assert c.get(BASE, headers=_h(READ)).status_code == 409
    assert c.post(BASE, headers=_h(SUBMIT), json=candidate()).status_code == 409
    c, s, _ = install(tmp_settings, durable)
    row = c.post(BASE, headers=_h(SUBMIT), json=candidate()).json()
    owner = _h(s.owner_token)
    assert c.post("/api/control", headers=owner, json={"mode": "emergency_stop"}).status_code == 200
    assert c.post(BASE, headers=_h(SUBMIT), json=candidate(1)).status_code == 409
    assert c.post(BASE + "/" + row["id"] + "/review", headers=owner, json={"decision": "approved"}).status_code == 409
    assert c.get(BASE, headers=_h(READ)).json()["items"][0]["status"] == "pending_review"
    assert c.post(BASE, headers=_h(SUBMIT), json=candidate()).status_code == 200  # read-only replay
    assert c.post("/api/control", headers=owner, json={"mode": "running"}).status_code == 200
    assert c.post(BASE + "/" + row["id"] + "/review", headers=owner, json={"decision": "approved"}).status_code == 200


def test_concurrent_submissions_and_reviews_commit_once(tmp_settings, durable):
    fs, _ = durable
    def store():
        return DurableProvisions(fs.make(), tmp_settings, clock=lambda: fs.now)
    def race(fn):
        barrier = threading.Barrier(2)
        fs.before_commit = lambda writes: barrier.wait(timeout=5) if len(writes) == 2 else None
        try:
            with ThreadPoolExecutor(2) as pool:
                return list(pool.map(fn, [0,1]))
        finally:
            fs.before_commit = None
    def submit(i):
        try:
            return store().submit(candidate(source_sha256=str(i) * 64), "service:task_submit")["status"]
        except (ServiceTaskError, ExecutionDenied):
            return "denied"
    assert sorted(race(submit)) == ["denied", "pending_review"]
    items = store().list_metadata()
    assert len(items) == 1
    cid = items[0]["id"]
    def review(i):
        try:
            return store().review(cid, {"decision": "approved" if i == 0 else "rejected"}, tmp_settings.owner_email)["status"]
        except (ServiceTaskError, ExecutionDenied):
            return "denied"
    outcomes = race(review)
    assert outcomes.count("denied") == 1
    assert store().list_metadata()[0]["status"] in {"approved_metadata_only", "rejected"}
    assert len([n for n in fs.docs if f"/lex_{TABLE}/" in n]) == 1
    with pytest.raises(ServiceTaskError):
        store().review(cid, {"decision": "approved"}, tmp_settings.owner_email)


def test_ambiguous_commit_and_corruption_fail_closed(tmp_settings, durable):
    fs, _ = durable
    c, _, _ = install(tmp_settings, durable)
    fs.ambiguous = True
    assert c.post(BASE, headers=_h(SUBMIT), json=candidate()).status_code == 409
    rows = c.get(BASE, headers=_h(READ)).json()["items"]
    assert len(rows) == 1
    assert c.post(BASE, headers=_h(SUBMIT), json=candidate()).status_code == 200
    # Any corrupted state (including arbitrary text) is denied, not re-exposed.
    corrupt = {**rows[0], "private": "untrusted-existing-data"}
    fs.put(TABLE, rows[0]["id"], _fields(corrupt))
    response = c.get(BASE, headers=_h(READ))
    assert response.status_code == 409 and "untrusted-existing-data" not in response.text
