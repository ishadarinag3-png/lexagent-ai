"""Scheduled autonomous maintenance workflows and unattended runner."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

from lexagent.chief import ChiefSupervisor
from lexagent.config import Settings
from lexagent.db import Database, utc_now_iso
from lexagent.dev_tools import DevWorkspace
from lexagent.integrations import IntegrationManager
from lexagent.legal_research import LegalResearchEngine

DEFAULT_SCHEDULES = (
    {
        "id": "sched-daily-judgments",
        "name": "Daily Official Court Discovery",
        "description": "Checks SCI, eSCR, P&H HC, eCourts, India Code, and eGazette (read-only, TLS-verified, no CAPTCHA bypass).",
        "workflow_type": "daily_judgments",
        "cron_expr": "0 3 * * *",
        "interval_minutes": 1440,
    },
    {
        "id": "sched-daily-health-security",
        "name": "Daily Health, Integrity & Security Audit",
        "description": "Checks integrations, target repo security scan, SQLite integrity, audit hash chain, and ₹0 quota ledger.",
        "workflow_type": "daily_health_security",
        "cron_expr": "0 4 * * *",
        "interval_minutes": 1440,
    },
    {
        "id": "sched-weekly-audit-report",
        "name": "Weekly Security & Progress Report",
        "description": "Generates persisted weekly development register snapshot, backup verification, and open owner actions.",
        "workflow_type": "weekly_audit_report",
        "cron_expr": "0 5 * * 1",
        "interval_minutes": 10080,
    },
    {
        "id": "sched-backup-verify",
        "name": "SQLite Backup & Restore Verification",
        "description": "Creates a point-in-time SQLite snapshot and runs PRAGMA integrity_check on the backup.",
        "workflow_type": "backup_verify",
        "cron_expr": "30 4 * * *",
        "interval_minutes": 1440,
    },
)


class MaintenanceScheduler:
    """Manages persistent schedules and executes due workflows unattended."""

    def __init__(
        self,
        settings: Settings,
        db: Database,
        chief: ChiefSupervisor,
        dev: DevWorkspace,
        legal: LegalResearchEngine,
        integrations: IntegrationManager,
    ):
        self.settings = settings
        self.db = db
        self.chief = chief
        self.dev = dev
        self.legal = legal
        self.integrations = integrations
        self.seed_defaults()

    def seed_defaults(self) -> None:
        now = utc_now_iso()
        for s in DEFAULT_SCHEDULES:
            self.db.execute(
                "INSERT OR IGNORE INTO schedules (id, name, description, workflow_type, cron_expr, enabled, interval_minutes, next_run_at) "
                "VALUES (?, ?, ?, ?, ?, 1, ?, ?)",
                (s["id"], s["name"], s["description"], s["workflow_type"], s["cron_expr"], s["interval_minutes"], now),
            )

    def list_schedules(self) -> List[Dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM schedules ORDER BY id ASC")
        for r in rows:
            r["enabled"] = bool(r["enabled"])
            r["config"] = json.loads(r.pop("config_json", "{}") or "{}")
        return rows

    async def run_schedule(self, schedule_id: str, *, triggered_by: str = "scheduler") -> Dict[str, Any]:
        row = self.db.query_one("SELECT * FROM schedules WHERE id = ?", (schedule_id,))
        if not row:
            raise KeyError(f"Unknown schedule '{schedule_id}'")
        mode = self.db.get_control_mode()["mode"]
        if mode != "running" or not row["enabled"]:
            return {"schedule_id": schedule_id, "status": "skipped", "summary": "Schedule disabled or system stopped.", "mode": mode}
        wf = row["workflow_type"]
        now = datetime.now(timezone.utc)
        next_run = (now + timedelta(minutes=int(row["interval_minutes"]))).isoformat()

        if wf == "daily_judgments":
            result = await self.chief.execute_instruction(
                "Discover Supreme Court and P&H High Court status and verify RAG index",
                initiated_by=triggered_by,
                source="schedule",
            )
            status = "ok" if result.get("ok") else "warning"
            summary = f"Court discovery ran: {result.get('completed', 0)} tasks completed, {result.get('failed', 0)} failed; candidates require manual review."
            result["discovered_candidates"] = [c for task in self.db.query_all("SELECT result_json FROM tasks WHERE parent_id=?", (result.get("run_id", ""),))
                                               for c in json.loads(task["result_json"] or "{}").get("candidates", [])][:20]
        elif wf == "daily_health_security":
            result = await self.chief.execute_instruction(
                "Run website health check, integration probes, security audit, and ₹0 cost audit",
                initiated_by=triggered_by,
                source="schedule",
            )
            status = "ok" if result.get("ok") else "warning"
            summary = f"Health/security audit: {result.get('completed', 0)} ok, {result.get('failed', 0)} failed."
        elif wf == "backup_verify":
            bkp_dir = self.settings.data_dir / "backups"
            bkp_dir.mkdir(parents=True, exist_ok=True)
            bkp_path = bkp_dir / f"lexagent_{now.strftime('%Y%m%dT%H%M%SZ')}.db"
            # SQLite online backup includes committed WAL data. Copying only
            # the main file can lose recent committed records.
            with sqlite3.connect(self.db.path) as source, sqlite3.connect(bkp_path) as dest:
                source.backup(dest)
            check_db = Database(bkp_path)
            chk = check_db.integrity_check()
            status = "ok" if chk["sqlite_ok"] and chk["audit_chain"]["ok"] else "failed"
            summary = f"Backup verified: {bkp_path.name} (sqlite_ok={chk['sqlite_ok']}, chain_ok={chk['audit_chain']['ok']})"
            result = {"backup_file": str(bkp_path), **chk}
        else:  # weekly_audit_report
            report = self.chief.run_dev_summary_report()
            rep_dir = self.settings.data_dir / "reports"
            rep_dir.mkdir(parents=True, exist_ok=True)
            rep_path = rep_dir / f"report_{now.strftime('%Y%m%dT%H%M%SZ')}.json"
            rep_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
            status = "ok" if report["audit_chain"]["ok"] else "warning"
            summary = f"Report saved: {rep_path.name} (pending approvals: {report['pending_approvals']})"
            result = {"report_file": str(rep_path), **report}

        self.db.execute(
            "UPDATE schedules SET last_run_at = ?, next_run_at = ?, last_status = ?, last_summary = ? WHERE id = ?",
            (now.isoformat(), next_run, status, summary[:400], schedule_id),
        )
        self.db.append_event("website-monitor", "schedule_executed", f"{schedule_id} -> {status}: {summary}")
        return {"schedule_id": schedule_id, "status": status, "summary": summary, "result": result}

    async def run_due(self) -> List[Dict[str, Any]]:
        if self.db.get_control_mode()["mode"] != "running":
            return []
        now = utc_now_iso()
        due = self.db.query_all("SELECT id FROM schedules WHERE enabled = 1 AND next_run_at <= ? ORDER BY next_run_at ASC", (now,))
        out = []
        for row in due:
            out.append(await self.run_schedule(row["id"], triggered_by="unattended_cron"))
        return out
