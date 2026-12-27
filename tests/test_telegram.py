from __future__ import annotations

import pytest

from lexagent.chief import ChiefSupervisor
from lexagent.dev_tools import DevWorkspace
from lexagent.integrations import IntegrationManager
from lexagent.legal_research import LegalResearchEngine
from lexagent.memory import MemoryStore
from lexagent.model_router import ModelRouter
from lexagent.queue import TaskQueue
from lexagent.telegram_bot import TelegramBotController


@pytest.mark.asyncio
async def test_telegram_blocks_unauthorized_and_executes_owner_commands(tmp_settings, tmp_db):
    q = TaskQueue(tmp_db)
    mem = MemoryStore(tmp_db)
    router = ModelRouter(tmp_settings, tmp_db)
    dev = DevWorkspace(tmp_settings)
    legal = LegalResearchEngine(tmp_settings, tmp_db)
    integ = IntegrationManager(tmp_settings, tmp_db, dev)
    chief = ChiefSupervisor(tmp_settings, tmp_db, mem, q, router, dev, legal, integ)
    bot = TelegramBotController(tmp_settings, tmp_db, chief, q, legal, dev)

    # Unauthorized user rejected!
    unauth = await bot.handle_update({"message": {"from": {"id": 12345}, "chat": {"id": 12345}, "text": "/stop"}})
    assert unauth["authorized"] is False
    assert tmp_db.get_control_mode()["mode"] == "running"

    # Authorized owner can pause/resume and approve inline.
    apr = q.request_approval(action_type="publish_judgment", title="Publish Test", requested_by="sci-research")
    p_res = await bot.handle_update({"message": {"from": {"id": 99887766}, "chat": {"id": 99887766}, "text": "/pause"}})
    assert p_res["authorized"] is True
    assert tmp_db.get_control_mode()["mode"] == "paused"

    cb_res = await bot.handle_update({"callback_query": {"from": {"id": 99887766}, "data": f"approve:{apr['id']}"}})
    assert cb_res["ok"] is True
    assert q.list_approvals(status="approved")[0]["id"] == apr["id"]
