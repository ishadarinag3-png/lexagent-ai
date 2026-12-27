"""Optional owner-locked private Telegram bot for iPhone control of LexAgent AI."""

from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

import httpx

from lexagent.chief import ChiefSupervisor
from lexagent.config import Settings
from lexagent.db import Database
from lexagent.dev_tools import DevWorkspace
from lexagent.legal_research import LegalResearchEngine
from lexagent.queue import TaskQueue
from lexagent.security import redact_secrets, verify_telegram_user


class TelegramBotController:
    """Handles Telegram commands & inline approval buttons strictly restricted to owner user ID."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        chief: ChiefSupervisor,
        queue: TaskQueue,
        legal: LegalResearchEngine,
        dev: DevWorkspace,
    ):
        self.settings = settings
        self.db = db
        self.chief = chief
        self.queue = queue
        self.legal = legal
        self.dev = dev

    def is_configured(self) -> bool:
        return bool(self.settings.telegram_bot_token and self.settings.telegram_allowed_user_id)

    async def handle_update(self, update: Dict[str, Any]) -> Dict[str, Any]:
        """Process a Telegram Update dict securely; reject any unauthorized user silently & audit-log."""
        cb = update.get("callback_query")
        if cb:
            sender = (cb.get("from") or {}).get("id")
            if not verify_telegram_user(sender, self.settings):
                self.db.append_event("cybersecurity", "telegram_unauthorized", f"Rejected callback from unauthorized user {sender}")
                return {"ok": False, "authorized": False, "reply": "Unauthorized"}
            data = str(cb.get("data", ""))
            return await self._handle_callback(data, str(sender))

        msg = update.get("message") or {}
        sender = (msg.get("from") or {}).get("id")
        chat_id = (msg.get("chat") or {}).get("id")
        if not verify_telegram_user(sender, self.settings):
            self.db.append_event("cybersecurity", "telegram_unauthorized", f"Rejected message from unauthorized user {sender}")
            return {"ok": False, "authorized": False, "reply": "Unauthorized"}

        text = str(msg.get("text", "")).strip()
        reply = await self._dispatch_command(text, actor=f"telegram:{sender}")
        return {"ok": True, "authorized": True, "chat_id": chat_id, "reply": redact_secrets(reply)}

    async def _handle_callback(self, data: str, sender: str) -> Dict[str, Any]:
        if data.startswith("approve:"):
            aid = data.split(":", 1)[1].strip()
            res = self.queue.decide_approval(aid, "approved", decided_by=f"telegram:{sender}", note="Approved via Telegram")
            return {"ok": bool(res), "authorized": True, "reply": f"Approval {aid}: approved" if res else f"Approval {aid} not found"}
        if data.startswith("reject:"):
            aid = data.split(":", 1)[1].strip()
            res = self.queue.decide_approval(aid, "rejected", decided_by=f"telegram:{sender}", note="Rejected via Telegram")
            return {"ok": bool(res), "authorized": True, "reply": f"Approval {aid}: rejected" if res else f"Approval {aid} not found"}
        return {"ok": False, "authorized": True, "reply": "Unknown callback action."}

    async def _dispatch_command(self, text: str, actor: str) -> str:
        if not text:
            return "Send /help for available LexAgent AI commands."
        parts = text.split(maxsplit=1)
        cmd = parts[0].lower().split("@")[0]
        arg = parts[1].strip() if len(parts) > 1 else ""

        if cmd in {"/start", "/help"}:
            return (
                "LexAgent AI Private Command Bot\n"
                "/status — live mode, tasks, budget\n"
                "/ask <instruction> — delegate to Chief Agent\n"
                "/run — run full safe audit cycle\n"
                "/audit — run security & integrity audit\n"
                "/judgments — probe official court sources & list queue\n"
                "/changes — list recent PRs & CI runs\n"
                "/pause — pause all agent execution\n"
                "/resume — resume execution\n"
                "/stop — emergency stop\n"
                "/approve <id> | /reject <id> — owner approvals\n"
                "/report — summary progress report"
            )
        if cmd == "/status":
            mode = self.db.get_control_mode()["mode"]
            pending = len(self.queue.list_approvals(status="pending"))
            jdgs = len(self.legal.list_judgments(limit=500))
            return f"Mode: {mode}\nPending approvals: {pending}\nJudgments tracked: {jdgs}\nBudget lock: ₹0 (free tier only)"
        if cmd == "/pause":
            self.db.set_control_mode("paused", actor, "Paused via Telegram")
            return "LexAgent AI PAUSED."
        if cmd == "/resume":
            self.db.set_control_mode("running", actor, "Resumed via Telegram")
            return "LexAgent AI RESUMED."
        if cmd == "/stop":
            self.db.set_control_mode("emergency_stop", actor, "Emergency stop via Telegram")
            return "EMERGENCY STOP ACTIVATED. All task dispatch halted."
        if cmd == "/approve":
            if not arg:
                return "Usage: /approve <approval_id>"
            res = self.queue.decide_approval(arg, "approved", decided_by=actor, note="Approved via Telegram")
            return f"Approved {arg}." if res else f"Approval '{arg}' not found."
        if cmd == "/reject":
            if not arg:
                return "Usage: /reject <approval_id>"
            res = self.queue.decide_approval(arg, "rejected", decided_by=actor, note="Rejected via Telegram")
            return f"Rejected {arg}." if res else f"Approval '{arg}' not found."
        if cmd == "/run":
            out = await self.chief.execute_instruction(
                "Run health check, security audit, legal source probe, and ₹0 cost audit",
                initiated_by=actor,
                source="telegram",
            )
            return f"Run {out.get('run_id')}: {out.get('status')} ({out.get('completed')} ok, {out.get('failed')} failed)"
        if cmd == "/audit":
            out = await self.chief.execute_instruction(
                "Run website security audit and database integrity check",
                initiated_by=actor,
                source="telegram",
            )
            return f"Audit {out.get('run_id')}: {out.get('status')} ({out.get('completed')} ok, {out.get('failed')} failed)"
        if cmd == "/judgments":
            jdgs = self.legal.list_judgments(limit=5)
            lines = [f"- [{j['lifecycle_status']}] {j['case_title'][:60]}" for j in jdgs]
            return "Recent judgments:\n" + ("\n".join(lines) if lines else "(none yet)")
        if cmd == "/changes":
            data = await asyncio.to_thread(self.dev.list_github_prs_and_runs)
            prs = [f"PR #{p['number']} [{p['state']}] {p['title'][:50]}" for p in data.get("prs", [])[:5]]
            return "Recent PRs:\n" + ("\n".join(prs) if prs else "(none)")
        if cmd == "/report":
            rep = self.chief.run_dev_summary_report()
            return (
                f"Report @ {rep['generated_at'][:19]}Z\n"
                f"Mode: {rep['control_mode']['mode']}\n"
                f"Tasks: {rep['tasks_by_status']}\n"
                f"Judgments: {rep['judgments_by_status']}\n"
                f"Audit chain ok: {rep['audit_chain']['ok']}\n"
                f"Spend: ₹{rep['usage']['estimated_cost_inr']}"
            )
        if cmd == "/ask":
            if not arg:
                return "Usage: /ask <instruction>"
            out = await self.chief.execute_instruction(arg, initiated_by=actor, source="telegram")
            return f"Chief Agent ({out.get('run_id')}): {out.get('status')} — {out.get('completed')} ok, {out.get('failed')} failed"

        # Treat plain text as instruction to Chief Agent.
        out = await self.chief.execute_instruction(text, initiated_by=actor, source="telegram")
        return f"Chief Agent ({out.get('run_id')}): {out.get('status')} — {out.get('completed')} ok, {out.get('failed')} failed"

    async def send_message(self, chat_id: int | str, text: str, reply_markup: Optional[Dict[str, Any]] = None) -> bool:
        if not self.is_configured():
            return False
        payload: Dict[str, Any] = {"chat_id": chat_id, "text": redact_secrets(text)[:4000]}
        if reply_markup:
            payload["reply_markup"] = reply_markup
        url = f"https://api.telegram.org/bot{self.settings.telegram_bot_token}/sendMessage"
        async with httpx.AsyncClient(timeout=15.0, verify=True) as client:
            resp = await client.post(url, json=payload)
            return resp.status_code == 200

    async def poll_forever(self) -> None:  # pragma: no cover - runtime loop
        if not self.is_configured():
            raise RuntimeError("Set TELEGRAM_BOT_TOKEN and TELEGRAM_ALLOWED_USER_ID before polling.")
        offset = 0
        url = f"https://api.telegram.org/bot{self.settings.telegram_bot_token}/getUpdates"
        async with httpx.AsyncClient(timeout=35.0, verify=True) as client:
            while True:
                try:
                    resp = await client.get(url, params={"timeout": 25, "offset": offset})
                    data = resp.json()
                    for upd in data.get("result", []):
                        offset = max(offset, int(upd["update_id"]) + 1)
                        res = await self.handle_update(upd)
                        if res.get("authorized") and res.get("chat_id"):
                            await self.send_message(res["chat_id"], res["reply"])
                except Exception:
                    await asyncio.sleep(3.0)
