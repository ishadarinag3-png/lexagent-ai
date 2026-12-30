"""Actual offline regression harness and fenced repair lifecycle with Firestore mocks."""
from pathlib import Path
import subprocess
from unittest.mock import Mock

import httpx
import pytest

from lexagent import cloud_worker as worker
from lexagent.cli import build_runtime
from lexagent.repair_candidate import (prepare_candidate, prepare_checkout, RepairDenied,
                                      REPAIR_GOAL, REPAIR_PATH, REPAIR_ID)
from test_durable_execution import durable
from test_durable_service_tasks import install, submit, mint, approve, git_fixture
from test_service_tasks import READ, WORKER, SUBMIT, APPROVE, _h

SOURCE = (Path(__file__).parent / "fixtures" / "v5-origin-source.ts").read_bytes()


def test_actual_regression_and_reproducible_candidate():
    candidate = prepare_candidate(SOURCE)
    assert candidate.evidence["baseline_failed"] == 6
    assert candidate.evidence["tests_passed"] == 12
    assert candidate.evidence["tests_failed"] == 0
    assert candidate.evidence["recipe"] == REPAIR_ID
    assert candidate.patch.startswith("--- a/" + REPAIR_PATH + "\n+++ b/" + REPAIR_PATH + "\n")
    assert prepare_candidate(SOURCE) == candidate
    with pytest.raises(RepairDenied):
        prepare_candidate(candidate.content)
    with pytest.raises(RepairDenied):
        prepare_candidate(SOURCE + b"\n")


def test_missing_runtime_fails_closed(monkeypatch):
    monkeypatch.setattr("lexagent.repair_candidate.shutil.which", lambda _: None)
    with pytest.raises(RepairDenied):
        prepare_candidate(SOURCE)


def real_fixture(path):
    repo = git_fixture(path)
    dest = repo / REPAIR_PATH
    dest.parent.mkdir(parents=True)
    dest.write_bytes(SOURCE)
    subprocess.run(["git", "add", REPAIR_PATH], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "reviewed V5 source fixture"], cwd=repo, check=True, capture_output=True)
    return repo


def test_checkout_and_artifact_apply_without_source_change(tmp_path):
    repo = real_fixture(tmp_path / "v5")
    head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
    c = prepare_checkout(repo, head)
    assert (repo / REPAIR_PATH).read_bytes() == SOURCE
    assert subprocess.check_output(["git", "status", "--porcelain"], cwd=repo) == b""
    subprocess.run(["git", "apply", "--check", "-"], cwd=repo, input=c.patch, text=True, check=True)
    assert subprocess.check_output(["git", "status", "--porcelain"], cwd=repo) == b""
    with pytest.raises(RepairDenied):
        prepare_checkout(repo, "HEAD")


def test_no_repair_without_explicit_mode(tmp_settings, durable):
    c, *_ = install(tmp_settings, durable, execution_mode="audit", real_dispatch_enabled=True)
    assert submit(c, instruction=REPAIR_GOAL).status_code == 422
    c, *_ = install(tmp_settings, durable, execution_mode="repair", real_dispatch_enabled=False)
    q = submit(c, instruction=REPAIR_GOAL)
    assert q.status_code == 201
    task = q.json()["id"]
    assert approve(c, task, mint(c, task).json()).status_code == 409


@pytest.mark.asyncio
async def test_fenced_worker_prepares_candidate_no_provider_or_repo_write(tmp_settings, durable, tmp_path, monkeypatch):
    repo = real_fixture(tmp_path / "v5")
    c, s, _ = install(tmp_settings, durable, execution_mode="repair", real_dispatch_enabled=True,
                        target_repo_path=repo, gemini_api_key="synthetic-not-a-key")
    caps = c.get("/api/service/task-capabilities", headers=_h(READ)).json()
    assert caps["deterministic_repair_candidate_enabled"] and not caps["repository_writes_enabled"]
    q = submit(c, instruction=REPAIR_GOAL)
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
    blocked = Mock(side_effect=AssertionError("Provider forbidden"))
    rt["router"].discover_gemini_models = blocked
    rt["router"].complete = blocked
    monkeypatch.setattr(worker, "build_runtime", lambda _: rt)
    result = await worker.execute_cloud_run(run_id=rid, settings=s, bridge=bridge, pace_seconds=0)
    assert result["ok"], result
    blocked.assert_not_called()
    report = c.get(f"/api/service/tasks/{tid}", headers=_h(READ)).json()["report"]
    assert report["executor"] == "deterministic_cloud_repair"
    assert report["repair"]["baseline_failed"] == 6
    assert report["test_results"] == {"mocked":False, "passed":12, "failed":0}
    assert report["repair"]["patch_sha256"] == prepare_candidate(SOURCE).evidence["patch_sha256"]
    assert (repo / REPAIR_PATH).read_bytes() == SOURCE
    assert subprocess.check_output(["git", "status", "--porcelain"], cwd=repo) == b""


def test_provider_and_forged_evidence_rejected(tmp_settings, durable):
    c, s, _ = install(tmp_settings, durable, execution_mode="repair", real_dispatch_enabled=True)
    tid = submit(c, instruction=REPAIR_GOAL).json()["id"]
    rid = approve(c, tid, mint(c, tid).json()).json()["report"]["run_id"]
    fs, make = durable
    from lexagent.durable_execution import DurableExecution, ExecutionDenied
    with pytest.raises(ExecutionDenied):
        make().claim(rid, "worker-disabled")
    store = DurableExecution(fs.make(), s, clock=lambda: fs.now)
    lease = store.claim(rid, "worker-qa")
    fence = lease["fence"]
    with pytest.raises(ExecutionDenied):
        store.reservation_guards(rid, "worker-qa", fence, 0)
    store.begin_step(rid, "worker-qa", fence, "debugging-repair")
    payload = {"completed_key":"debugging-repair", "agent_output":{
        "agent_id":"debugging-repair", "ok":True, "model":"none", "provider":"none",
        "tokens_in":0, "tokens_out":0, "inference_type":"deterministic_only", "revision":"a"*40,
        "evidence":{"repair":{**prepare_candidate(SOURCE).evidence,"patch_sha256":"f"*64}}}}
    with pytest.raises(ExecutionDenied):
        store.progress(rid,"worker-qa",fence,payload)
    assert store.get(rid)["completed_keys"] == []
    assert store.get(rid)["inflight"] == "debugging-repair"
