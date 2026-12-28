"""Run the real specialist tool handlers against a throwaway git repository; only HTTP is substituted."""

import subprocess
from dataclasses import replace

import httpx
import pytest

import lexagent.legal_research as legal_research
from lexagent.api import build_runtime


@pytest.fixture
def chief(tmp_settings, tmp_path):
    repo = tmp_path / "academy"
    (repo / "tests" / "unit").mkdir(parents=True)
    (repo / "package.json").write_text('{"name": "synthetic", "scripts": {}}')
    (repo / "tests" / "unit" / "a.test.ts").write_text("export {};\n")
    (repo / "app.ts").write_text("export const answer = 42;\n")
    for args in (["init", "-q", "-b", "main"], ["add", "."],
                 ["-c", "user.email=t@example.com", "-c", "user.name=t", "commit", "-qm", "init"]):
        subprocess.run(["git", *args], cwd=repo, check=True)
    return build_runtime(replace(tmp_settings, target_repo_path=repo))["chief"]


async def run(chief, kind, **extra):
    return await chief._dispatch_tool({"id": "t", "parent_id": "p", "assigned_agent": "a",
                                       "input": {"kind": kind, **extra}})


@pytest.mark.asyncio
async def test_repository_tools_read_the_real_repository(chief):
    mapped = await run(chief, "map_repo")
    assert mapped["ok"] and mapped["branch"] == "main"
    assert (await run(chief, "perf_check"))["total_bytes"] > 0
    scan = await run(chief, "security_scan")
    assert scan["files_scanned"] >= 2
    qa = await run(chief, "qa_check")
    assert qa["ok"] is False and qa["files"] == ["a.test.ts"]


@pytest.mark.asyncio
async def test_local_state_tools_report_structured_results(chief):
    assert (await run(chief, "db_integrity"))["ok"]
    assert (await run(chief, "cost_audit"))["ok"]
    assert isinstance((await run(chief, "rag_status"))["ok"], bool)
    checks = await run(chief, "check_integrations")
    assert checks["count"] > 0 and checks["statuses"]


@pytest.mark.asyncio
@pytest.mark.parametrize("status,ok", [(200, True), (302, False), (503, False)])
async def test_court_source_tools(chief, monkeypatch, status, ok):
    page = ('<a href="/view-pdf/?diary_no=12342026&order_date=2026-12-18&type=j'
            '&from=latest_judgements_order">Synthetic A v. B</a>')
    real = httpx.Client
    transport = httpx.MockTransport(lambda r: httpx.Response(status, text=page, headers={"location": "/login"}))
    monkeypatch.setattr(legal_research.httpx, "Client", lambda **kw: real(transport=transport, **kw))
    monkeypatch.setattr(legal_research, "validate_outbound_url", lambda *a, **k: None)
    probed = await run(chief, "probe_source", source_code="SCI")
    assert probed["ok"] is ok
    assert probed["reachable"] is (status == 200)
    assert (await run(chief, "discover_sci"))["ok"] is ok


@pytest.mark.parametrize("location,reachable", [
    ("search/index.php", True), ("/login", False),
    ("https://accounts.google.com/signin", False), ("https://unapproved.example/", False)])
def test_probe_follows_only_approved_non_sign_in_redirects(tmp_settings, tmp_db, monkeypatch, location, reachable):
    first = legal_research.OFFICIAL_SOURCES[0].portal_url
    real = httpx.Client
    transport = httpx.MockTransport(lambda r: httpx.Response(302, headers={"location": location})
                                    if str(r.url) == first else httpx.Response(200, text="ok"))
    monkeypatch.setattr(legal_research.httpx, "Client", lambda **kw: real(transport=transport, **kw))
    checked = legal_research.validate_outbound_url
    monkeypatch.setattr(legal_research, "validate_outbound_url",
                        lambda url, hosts, resolve_dns: checked(url, hosts, resolve_dns=False))
    result = legal_research.LegalResearchEngine(tmp_settings, tmp_db).probe_source("SCI")
    assert result["reachable"] is reachable, result
