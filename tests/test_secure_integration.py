"""Phase 3 secure-integration tests: restricted MCP + scoped read token.

All tokens here are fake test values. No real credential is used or printed.
"""
from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.cli import main as cli_main
from lexagent.mcp_server import TOOL_NAMES, build_mcp_server
from lexagent.security import hash_token

READER = "read-token-" + "r" * 32
WORKER = "worker-token-" + "w" * 32
FORBIDDEN_TOOLS = {
    "lexagent_ask_chief",
    "lexagent_search_judgments",
    "lexagent_memory_search",
    "lexagent_security_scan",
}


def _variant(tmp_settings, **kw):
    return tmp_settings.__class__(**{**tmp_settings.__dict__, **kw})


def _seed_sensitive_rows(db):
    db.execute(
        "INSERT INTO tasks (id, goal, title, description, assigned_agent, status, "
        "input_json, checkpoint_json, result_json, error_message, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        ("task-secret-1", "CONFIDENTIAL GOAL TEXT", "t", "private description",
         "chief-supervisor", "running", '{"k":"v"}', '{"cursor":1}',
         '{"output":"raw agent output"}', "raw error detail",
         "2026-12-27T00:00:00+00:00", "2026-12-27T00:01:00+00:00"),
    )
    db.execute(
        "INSERT INTO runs (id, goal, initiated_by, source, status, summary, "
        "report_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
        ("run-secret-1", "CONFIDENTIAL RUN GOAL", "owner", "api", "running",
         "private summary", '{"log":"raw log"}',
         "2026-12-27T00:00:00+00:00", "2026-12-27T00:01:00+00:00"),
    )


def test_mcp_tool_surface_exact_and_sanitized(tmp_settings, tmp_db):
    _seed_sensitive_rows(tmp_db)
    server = build_mcp_server(settings=tmp_settings, db=tmp_db)

    async def exercise():
        tools = await server.list_tools()
        names = {t.name for t in tools}
        assert names == set(TOOL_NAMES)
        assert not (names & FORBIDDEN_TOOLS)
        outputs = {}
        for name in TOOL_NAMES:
            result = await server.call_tool(name, {})
            assert not result.is_error, name
            outputs[name] = result.content[0].text
        return outputs

    outputs = asyncio.run(exercise())
    blob = "\n".join(outputs.values())
    for leaked in ("CONFIDENTIAL GOAL TEXT", "CONFIDENTIAL RUN GOAL",
                   "private description", "private summary", "raw agent output",
                   "raw error detail", "raw log", "system_prompt",
                   "allowed_tools", "kpis", "checkpoint", "goal"):
        assert leaked not in blob, leaked
    registry = json.loads(outputs["lexagent_agent_registry"])
    assert registry["count"] == 21
    assert all(set(a) == {"id", "number", "name", "department", "role"}
               for a in registry["agents"])



def test_service_read_token_auth_matrix(tmp_settings, tmp_db):
    _seed_sensitive_rows(tmp_db)
    s = _variant(tmp_settings, allow_preview=False,
                 worker_token_hash=hash_token(WORKER),
                 read_token_hash=hash_token(READER))
    client = TestClient(create_app(s))
    rh = {"Authorization": f"Bearer {READER}"}
    wh = {"Authorization": f"Bearer {WORKER}"}

    # Authorized read scope: 200 on all four sanitized surfaces.
    for path in ("/api/service/health", "/api/service/agents",
                 "/api/service/tasks", "/api/service/runs"):
        assert client.get(path, headers=rh).status_code == 200, path
    tasks = client.get("/api/service/tasks", headers=rh).text
    runs = client.get("/api/service/runs", headers=rh).text
    assert "CONFIDENTIAL" not in tasks and "CONFIDENTIAL" not in runs
    assert "goal" not in tasks and "summary" not in runs

    # Unauthorized: no token, garbage token, wrong scope (worker).
    assert client.get("/api/service/health").status_code == 401
    assert client.get("/api/service/health",
                      headers={"Authorization": "Bearer " + "x" * 40}).status_code == 401
    assert client.get("/api/service/health", headers=wh).status_code == 401
    assert client.get("/api/service/agents", headers=wh).status_code == 401

    # Read token grants nothing beyond the sanitized surfaces.
    assert client.post("/api/chief/ask", headers=rh,
                       json={"instruction": "run"}).status_code == 401
    assert client.get("/api/overview", headers=rh).status_code == 401
    assert client.get("/api/cloud/queue/next", headers=rh).status_code == 401


def test_service_read_token_rate_limit(tmp_settings):
    s = _variant(tmp_settings, allow_preview=False,
                 read_token_hash=hash_token(READER))
    client = TestClient(create_app(s))
    rh = {"Authorization": f"Bearer {READER}"}
    codes = [client.get("/api/service/health", headers=rh).status_code
             for _ in range(121)]
    assert codes[:120] == [200] * 120
    assert codes[120] == 429


def test_generate_service_token_cli_hash_only_storage(capsys):
    assert cli_main(["generate-service-token", "--scope", "read"]) == 0
    out = capsys.readouterr().out
    lines = [ln.strip() for ln in out.splitlines() if ln.strip()]
    token = next(ln for ln in lines if ln.startswith("lex_read_"))
    hash_line = next(ln for ln in lines if ln.startswith("LEXAGENT_READ_TOKEN_HASH="))
    assert hash_line.split("=", 1)[1] == hash_token(token)
    assert "Rotate:" in out and "Revoke:" in out
