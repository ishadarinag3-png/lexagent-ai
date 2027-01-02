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

    # Authorized owner can pause/resume only in private chat.
    apr = q.request_approval(action_type="publish_judgment", title="Publish Test", requested_by="sci-research")
    p_res = await bot.handle_update({"message": {"from": {"id": 99887766}, "chat": {"id": 99887766, "type": "private"}, "text": "/pause"}})
    assert p_res["authorized"] is True
    assert tmp_db.get_control_mode()["mode"] == "paused"

    cb_res = await bot.handle_update({"callback_query": {"from": {"id": 99887766}, "data": f"approve:{apr['id']}"}})
    assert not cb_res["authorized"]
    owner = {"id": 99887766}
    for chat in ({"id": 99887766}, {"id": 99887766, "type": "group"}, {"id": 1, "type": "private"}):
        msg = {"from": owner, "chat": chat, "text": "/stop"}
        assert not (await bot.handle_update({"message": msg}))["authorized"]
        cb = {"from": owner, "message": msg, "data": f"approve:{apr['id']}"}
        assert not (await bot.handle_update({"callback_query": cb}))["authorized"]
    assert tmp_db.get_control_mode()["mode"] == "paused"
    for action in ("approve", "reject"):
        msg = {"from": owner, "chat": {**owner, "type": "private"}, "text": f"/{action} {apr['id']}"}
        assert "dashboard" in (await bot.handle_update({"message": msg}))["reply"]
        cb = {"from": owner, "message": msg, "data": f"{action}:{apr['id']}"}
        assert not (await bot.handle_update({"callback_query": cb}))["ok"]
    assert q.list_approvals(status="pending")[0]["id"] == apr["id"]
