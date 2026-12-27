"""Native MCP stdio server exposing LexAgent AI tools to Antigravity App/CLI/Mobile."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Dict

from mcp.server.mcpserver import MCPServer

from lexagent.agents import list_agents_dict
from lexagent.chief import ChiefSupervisor
from lexagent.config import load_settings
from lexagent.db import Database
from lexagent.dev_tools import DevWorkspace
from lexagent.integrations import IntegrationManager
from lexagent.legal_research import LegalResearchEngine
from lexagent.memory import MemoryStore
from lexagent.model_router import ModelRouter
from lexagent.queue import TaskQueue


def build_mcp_server() -> MCPServer:
    settings = load_settings()
    settings.ensure_dirs()
    db = Database(settings.db_path)
    memory = MemoryStore(db)
    queue = TaskQueue(db)
    router = ModelRouter(settings, db)
    dev = DevWorkspace(settings)
    legal = LegalResearchEngine(settings, db)
    integrations = IntegrationManager(settings, db, dev)
    chief = ChiefSupervisor(settings, db, memory, queue, router, dev, legal, integrations)

    mcp = MCPServer("lexagent-ai")

    @mcp.tool()
    def lexagent_status() -> str:
        """Return live LexAgent AI control mode, task summary, audit chain, and ₹0 budget usage."""
        return json.dumps(chief.run_dev_summary_report(), ensure_ascii=False, indent=2)

    @mcp.tool()
    def lexagent_list_agents(department: str = "") -> str:
        """List all 21 LexAgent AI agents or filter by department."""
        return json.dumps(list_agents_dict(department or None), ensure_ascii=False, indent=2)

    @mcp.tool()
    async def lexagent_ask_chief(instruction: str) -> str:
        """Delegate a natural-language task to the Chief Supervisory Agent."""
        res = await chief.execute_instruction(instruction, initiated_by="mcp_client", source="mcp")
        return json.dumps(res, ensure_ascii=False, indent=2)

    @mcp.tool()
    def lexagent_search_judgments(query: str, limit: int = 10) -> str:
        """Hybrid FTS5 + TF-IDF semantic search across tracked judgments (sample records preserved)."""
        return json.dumps(legal.hybrid_search(query, limit=min(25, max(1, limit))), ensure_ascii=False, indent=2)

    @mcp.tool()
    def lexagent_memory_search(query: str, namespace_prefix: str = "") -> str:
        """Search persistent versioned shared and per-agent memory."""
        return json.dumps(memory.search(query, namespace_prefix=namespace_prefix or None), ensure_ascii=False, indent=2)

    @mcp.tool()
    def lexagent_security_scan() -> str:
        """Run static security scan on the target LegalTech repository."""
        return json.dumps(dev.scan_security(), ensure_ascii=False, indent=2)

    return mcp


def main() -> None:
    server = build_mcp_server()
    server.run()


if __name__ == "__main__":
    main()
