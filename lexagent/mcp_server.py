"""Restricted MCP stdio server for LexAgent AI (sanitized, read-only).

Security boundary (Phase 3, 27 Dec 2026): this server exposes ONLY
sanitized read-only projections — health, the public agent registry,
sanitized task status, and sanitized execution summaries.

It deliberately does NOT expose:
- task dispatch / ask-chief (no unrestricted instruction execution),
- judgment or memory search (no legal/client content),
- security scanning, terminal execution, or filesystem access,
- owner/worker/read credentials, goals, logs, checkpoints, agent
  outputs, file paths, or raw database rows.

Stdio transport is local-only: the process inherits the trust of the
local user who launches it. It is NOT a remote connector. Remote access
must go through the authenticated HTTPS service endpoints
(``/api/service/*``) with the scoped read token; see
``docs/SECURE-INTEGRATION.md``.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional

from mcp.server.mcpserver import MCPServer

from lexagent.agents import AGENTS
from lexagent.config import Settings, load_settings
from lexagent.db import Database

#: The complete, exact default tool surface. Tests assert this set.
TOOL_NAMES = (
    "lexagent_health",
    "lexagent_agent_registry",
    "lexagent_task_status",
    "lexagent_execution_summaries",
)


def _health(settings: Settings, db: Database) -> Dict[str, Any]:
    return {
        "ok": True,
        "name": settings.app_name,
        "version": settings.version,
        "mode": db.get_control_mode()["mode"],
    }


def _agent_registry(department: str = "") -> Dict[str, Any]:
    agents = [
        {
            "id": a.id,
            "number": a.number,
            "name": a.name,
            "department": a.department,
            "role": a.role,
        }
        for a in AGENTS
        if not department or a.department == department
    ]
    return {"count": len(agents), "agents": agents}


def _task_status(db: Database, limit: int = 20) -> Dict[str, Any]:
    rows = db.query_all(
        "SELECT id, assigned_agent, status, created_at, updated_at, completed_at "
        "FROM tasks ORDER BY created_at DESC LIMIT ?",
        (min(50, max(1, int(limit))),),
    )
    return {"tasks": rows}


def _execution_summaries(db: Database, limit: int = 10) -> Dict[str, Any]:
    rows = db.query_all(
        "SELECT id, status, created_at, completed_at "
        "FROM runs ORDER BY created_at DESC LIMIT ?",
        (min(25, max(1, int(limit))),),
    )
    return {"runs": rows}


def build_mcp_server(
    settings: Optional[Settings] = None,
    db: Optional[Database] = None,
) -> MCPServer:
    """Build the restricted MCP server. Settings/DB injectable for tests."""
    s = settings or load_settings()
    s.ensure_dirs()
    database = db or Database(s.db_path)

    mcp = MCPServer(
        "lexagent-ai",
        instructions=(
            "Sanitized read-only LexAgent status tools only. No task "
            "dispatch, filesystem, terminal, credential, memory, or "
            "judgment-content access is available through this server."
        ),
    )

    @mcp.tool()
    def lexagent_health() -> str:
        """Sanitized health: ok, app name, version, control mode."""
        return json.dumps(_health(s, database), ensure_ascii=False, indent=2)

    @mcp.tool()
    def lexagent_agent_registry(department: str = "") -> str:
        """Public agent registry (id/number/name/department/role only)."""
        return json.dumps(_agent_registry(department), ensure_ascii=False, indent=2)

    @mcp.tool()
    def lexagent_task_status(limit: int = 20) -> str:
        """Sanitized task status (id/agent/status/timestamps only)."""
        return json.dumps(_task_status(database, limit), ensure_ascii=False, indent=2)

    @mcp.tool()
    def lexagent_execution_summaries(limit: int = 10) -> str:
        """Sanitized run summaries (id/status/timestamps only)."""
        return json.dumps(_execution_summaries(database, limit), ensure_ascii=False, indent=2)

    return mcp


def main() -> None:
    server = build_mcp_server()
    server.run()


if __name__ == "__main__":
    main()
