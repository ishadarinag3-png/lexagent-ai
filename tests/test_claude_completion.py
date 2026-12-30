"""Regressions found by driving the real Chief, worker, API and router end to end."""
from dataclasses import replace
import subprocess
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from lexagent import cli, cloud_worker, legal_research, model_router
from lexagent.api import create_app
from lexagent.durable_budget import DurableBudget
from lexagent.cli import build_runtime
from lexagent.durable_execution import DurableExecution, ExecutionDenied
from lexagent.website_mission import mission_plan, route_inventory

from test_durable_execution import FirestoreFixture, durable, queue  # noqa: F401  (fixture)
from test_website_mission import mission_chief  # noqa: F401  (fixture)


def _tools(ok):
    async def gather(rt, agent_id, goal):
        return {"tool_calls": [{"tool": "map_repository", "ok": ok}], "evidence": {}}
    return gather


@pytest.mark.asyncio
async def test_a_failed_tool_is_never_reported_as_live_success(monkeypatch):
    class Router:
        async def complete(self, **kwargs):
            raise AssertionError("quota must not be spent after a failed tool")

    monkeypatch.setattr(cloud_worker, "_gather_specialist_context", _tools(False))
    out = await cloud_worker.run_agent_step({"router": Router()}, "software-architect", "Inspect the website",
                                            run_id="r1", use_llm=True)
    assert out["ok"] is False and out["inference_type"] == "deterministic_only"
    assert out["tokens_in"] == 0 and "map_repository" in out["error"]


def test_durable_record_keeps_the_model_used_and_the_failed_tool(durable):  # noqa: F811
    _, make = durable
    store = make()
    queue(store)
    lease = store.claim("run-1", "worker-a")
    store.begin_step("run-1", "worker-a", lease["fence"], "chief-supervisor")
    store.progress("run-1", "worker-a", lease["fence"], {"completed_key": "chief-supervisor", "agent_output": {
        "agent_id": "chief-supervisor", "ok": False, "inference_type": "live_llm", "tokens_in": 5, "tokens_out": 1,
        "model": "gemini-3.8-flash", "provider": "gemini-flash",  # the router's provider id
        "tool_calls": [{"tool": "map_repository", "ok": False, "error": "private detail"},
                       {"tool": "chief_context_snapshot", "ok": True}]}})
    saved = make().get("run-1")["agent_outputs"][0]
    assert (saved["model"], saved["provider"]) == ("gemini-3.8-flash", "gemini")
    assert saved["tool_calls"] == [{"tool": "map_repository", "ok": False}]
    assert DurableExecution.view(make().get("run-1"))["report"]["models_used"] == ["gemini-3.8-flash"]


@pytest.mark.asyncio
async def test_small_gemini_requests_limit_thinking(tmp_settings, tmp_db, monkeypatch):
    sent = []

    def handler(request):
        sent.append(request.read())
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "ok"}]},
                                                         "finishReason": "STOP"}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(model_router.httpx, "AsyncClient",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    router = model_router.ModelRouter(replace(tmp_settings, gemini_api_key="synthetic"), tmp_db)
    router.shared_reserve = lambda tokens: True
    result = await router.complete(capability="complex", system_prompt="s", user_prompt="u",
                                   agent_id="chief-supervisor", max_tokens=120)
    assert result.ok and b'"thinkingLevel":"LOW"' in sent[0].replace(b" ", b"")


def test_ordinary_words_do_not_wake_unrelated_agents(tmp_settings):
    chief = build_runtime(tmp_settings)["chief"]
    agents = chief.plan_instruction("Prepare a specific report on court decisions")["selected_agents"]
    assert "judgment-verifier" in agents
    assert not {"software-architect", "devops-deployment", "frontend-dev", "qa-testing"} & set(agents)


@pytest.mark.parametrize("text", ["ताज़ा जमानत फैसले खोजें", "ਤਾਜ਼ਾ ਜ਼ਮਾਨਤ ਫੈਸਲੇ ਲੱਭੋ", "Find recent bail rulings"])
def test_bail_requests_reach_legal_agents_in_three_languages(tmp_settings, text):
    plan = build_runtime(tmp_settings)["chief"].plan_instruction(text)
    tasks = {t["agent"]: t for t in plan["tasks"]}
    assert tasks["sci-research"]["input"] == {"stage": 4, "criminal_only": True}
    assert tasks["judgment-verifier"]["depends_on"] == ["sci"]
    assert "phhc" not in tasks["rag-engineer"]["depends_on"]  # an unreachable court must not block the index


def _pdf(body):
    stream = f"BT /F1 10 Tf 40 700 Td ({body}) Tj ET".encode()
    objects = [b"<</Type/Catalog/Pages 2 0 R>>", b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
               b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 600 800]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
               b"<</Length %d>>stream\n%s\nendstream" % (len(stream), stream),
               b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>"]
    out, offsets = b"%PDF-1.4\n", []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj%s endobj\n" % (number, obj)
    xref = len(out)
    out += b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in offsets)
    return out + b"trailer<</Size 6/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % xref


def test_listed_judgments_are_staged_with_the_courts_date_and_deduplicated(tmp_settings, tmp_db, monkeypatch):
    pdf = _pdf("The order dated 12th July, 2024 refusing bail is set aside. NEW DELHI DECEMBER 18, 2026.")
    requested = []

    def handler(request):
        requested.append(str(request.url))
        return httpx.Response(200, content=pdf)

    real = httpx.Client
    monkeypatch.setattr(legal_research.httpx, "Client",
                        lambda **kw: real(transport=httpx.MockTransport(handler), **kw))
    monkeypatch.setattr(legal_research, "validate_outbound_url", lambda url, *a, **k: url)
    engine = legal_research.LegalResearchEngine(tmp_settings, tmp_db)
    listed = [{"official_viewer_url": "https://www.sci.gov.in/view-pdf/?diary_no=12342026",
               "decision_date": "2026-12-18", "listing": "A SYNTHETIC VS. B SYNTHETIC - Crl.A. No. 1/2026"}]
    first, again = engine.stage_listed(listed, 4, True)[0], engine.stage_listed(listed, 4, True)[0]
    assert requested[0].startswith("https://www.sci.gov.in/sci-get-pdf/?")
    assert first["ok"] and first["mentions_bail"] and again["duplicate"] and again["sha256"] == first["sha256"]
    record = engine.provenance(first["id"])
    assert record["decision_date"] == "2026-12-18" and record["authenticity_confirmed"] is False
    assert engine.get_judgment(first["id"])["case_title"] == "A SYNTHETIC VS. B SYNTHETIC"
    uploaded = legal_research.extract_metadata_from_text(
        "Appeal against order dated 12th July, 2024. NEW DELHI; DECEMBER 18, 2026.")
    assert uploaded["decision_date"] == "DECEMBER 18, 2026"


@pytest.mark.asyncio
async def test_phone_reply_says_what_failed_instead_of_completed(tmp_settings, monkeypatch):
    chief = build_runtime(tmp_settings)["chief"]
    monkeypatch.setattr(chief.legal, "probe_source",
                        lambda code: {"reachable": False, "manual_required": True, "error": "Connection refused"})
    monkeypatch.setattr(chief.legal, "discover_sci_recent", lambda limit=10: {"ok": False, "error": "offline"})
    out = await chief.execute_instruction("Find recent bail rulings")
    assert out["reply"].startswith("Mission completed with issues:")
    assert "Connection refused" in out["reply"]


def test_owner_attestation_unblocks_an_empty_store_without_resetting_counters(tmp_settings):
    store = FirestoreFixture()
    app = create_app(tmp_settings)
    app.state.rt["firestore_sync"] = store.make()
    client = TestClient(app)
    owner = {"Authorization": "Bearer " + tmp_settings.owner_token}
    client.post("/api/control", headers=owner, json={"mode": "emergency_stop"})
    client.post("/api/control", headers=owner, json={"mode": "running"})
    mission = {"mode": "queued", "instruction": "Check website security"}
    assert client.post("/api/chief/cloud/dispatch", headers=owner, json=mission).status_code == 409

    attest = {"gemini_billing_disabled": True, "actions_minutes_used_this_month": 124}
    assert client.post("/api/cloud/budget/attest", json=attest).status_code == 401
    unticked = {**attest, "gemini_billing_disabled": False}
    assert client.post("/api/cloud/budget/attest", headers=owner, json=unticked).status_code == 400
    assert client.post("/api/cloud/budget/attest", headers=owner, json=attest).json()["created"] == ["month", "day"]
    queued = client.post("/api/chief/cloud/dispatch", headers=owner, json=mission).json()
    assert queued["status"] == "queued_cloud" and queued["budget"]["actions"]["estimated_billed_minutes"] == 124

    budget = DurableBudget(store.make(), tmp_settings)
    assert budget.reserve(500)
    again = client.post("/api/cloud/budget/attest", headers=owner,
                        json={**attest, "actions_minutes_used_this_month": 0}).json()
    assert again["created"] == [] and budget.snapshot()["total_tokens"] == 500
    month = DurableExecution(store.make(), tmp_settings).budget()
    assert month["estimated_billed_minutes"] == 124


def test_public_actions_report_carries_no_website_or_model_content(monkeypatch, capsys):
    async def fake_run(**kwargs):
        return {"ok": True, "status": "completed", "run_id": "cloud_1", "discovery": {"models": ["m"]},
                "agent_outputs": [{"agent_id": "software-architect", "ok": True, "model": "none",
                                   "response": "PRIVATE-RESPONSE", "evidence": {"branch": "PRIVATE-BRANCH"},
                                   "error": "PRIVATE-ERROR",
                                   "tool_calls": [{"tool": "map_repository", "ok": True, "error": "PRIVATE-TOOL"}]}]}

    monkeypatch.setattr(cloud_worker, "execute_cloud_run", fake_run)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    assert cli.main(["run-cloud"]) == 0
    printed = capsys.readouterr().out
    assert "PRIVATE" not in printed and "map_repository" in printed


@pytest.mark.asyncio
async def test_demo_module_recipe_edits_only_the_blocked_line(mission_chief):  # noqa: F811
    chief, repo = mission_chief
    (repo / "middleware.ts").write_text(
        "const BLOCKED_PATHS = [\n  /^\\/demo\\/vercel\\.json$/i,\n  /^\\/demo\\/data\\.mjs$/i,\n];\n")
    (repo / "public" / "demo").mkdir(parents=True)
    (repo / "public" / "demo" / "index.html").write_text("<p>demo</p>")
    (repo / "app" / "page.tsx").write_text('<a href="/demo/index.html">d</a><a href="/missing-page">m</a>')
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "demo"], cwd=repo, check=True)
    assert [b["target"] for b in route_inventory(repo)["broken_refs"]] == ["/missing-page"]

    plan = mission_plan("Repair the demo data module on my website")
    task = {"assigned_agent": "backend-dev", "input": plan["tasks"][1]["input"]}
    assert task["input"] == {"mission": "v5-demo-data-module-v1"}
    inspect = await chief._custom_handlers["mission_inspect"](task)
    assert inspect["ok"], inspect
    repair = await chief._custom_handlers["mission_repair"](task)
    assert repair["ok"], repair
    edited = (Path(repair["worktree"]) / "middleware.ts").read_text()
    assert "data\\.mjs" not in edited and "vercel\\.json" in edited


def test_an_unreadable_budget_record_is_not_reported_as_authorised(tmp_settings, monkeypatch):
    fs = FirestoreFixture().make()
    real = fs._client.get

    def get(url, **kwargs):
        if "budget_authority" in url:
            return httpx.Response(500, request=httpx.Request("GET", url))
        return real(url, **kwargs)

    monkeypatch.setattr(fs._client, "get", get)
    with pytest.raises(ExecutionDenied):
        DurableExecution(fs, tmp_settings).provision_authority(10)


def test_failed_budget_lookup_does_not_create_partial_authority(tmp_settings, monkeypatch):
    fixture = FirestoreFixture()
    fs = fixture.make()
    real = fs._client.get

    def get(url, **kwargs):
        if "budget_authority" in url:
            return httpx.Response(503, request=httpx.Request("GET", url))
        return real(url, **kwargs)

    monkeypatch.setattr(fs._client, "get", get)
    with pytest.raises(ExecutionDenied):
        DurableExecution(fs, tmp_settings).provision_authority(10)
    assert not fixture.docs


def test_budget_attestation_creates_both_authorities_in_one_commit(tmp_settings):
    fixture = FirestoreFixture()
    writes_seen = []
    fixture.before_commit = lambda writes: writes_seen.append(writes)
    result = DurableExecution(fixture.make(), tmp_settings).provision_authority(10)
    assert result["created"] == ["month", "day"]
    assert len(writes_seen) == 1 and len(writes_seen[0]) == 4
    assert all(write["currentDocument"] == {"exists": False} for write in writes_seen[0])
