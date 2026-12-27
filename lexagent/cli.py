"""Command-line interface for LexAgent AI (supports cron, GitHub Actions, and local operations)."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from typing import Any, Dict

import uvicorn

from lexagent.chief import ChiefSupervisor
from lexagent.config import Settings, load_settings
from lexagent.db import Database
from lexagent.dev_tools import DevWorkspace
from lexagent.firestore_sync import FirestoreSync
from lexagent.integrations import IntegrationManager
from lexagent.legal_research import LegalResearchEngine
from lexagent.maintenance import MaintenanceScheduler
from lexagent.memory import MemoryStore
from lexagent.model_router import ModelRouter
from lexagent.queue import TaskQueue
from lexagent.security import generate_owner_token
from lexagent.telegram_bot import TelegramBotController


def build_runtime(settings: Settings | None = None) -> Dict[str, Any]:
    s = settings or load_settings()
    s.ensure_dirs()
    db = Database(s.db_path)
    fs_sync = FirestoreSync.from_settings(s)
    if fs_sync is not None:
        # Do not start from an empty/stale SQLite replica and then overwrite
        # durable records when a configured Firestore cold-start read fails.
        fs_sync.hydrate_db(db)
    memory = MemoryStore(db)
    queue = TaskQueue(db)
    router = ModelRouter(s, db)
    dev = DevWorkspace(s)
    legal = LegalResearchEngine(s, db)
    integrations = IntegrationManager(s, db, dev)
    chief = ChiefSupervisor(s, db, memory, queue, router, dev, legal, integrations,
                            checkpoint_sink=(lambda: fs_sync.push_all(db)) if fs_sync is not None else None)
    scheduler = MaintenanceScheduler(s, db, chief, dev, legal, integrations)
    telegram = TelegramBotController(s, db, chief, queue, legal, dev)
    return {
        "settings": s,
        "db": db,
        "firestore_sync": fs_sync,
        "memory": memory,
        "queue": queue,
        "router": router,
        "dev": dev,
        "legal": legal,
        "integrations": integrations,
        "chief": chief,
        "scheduler": scheduler,
        "telegram": telegram,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lexagent", description="LexAgent AI autonomous multi-agent CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init-owner-token", help="Generate a local owner bearer token in data/owner_token.secret (chmod 600)")
    sub.add_parser("status", help="Show live summary status")
    sub.add_parser("health-check", help="Run all integration probes")
    sub.add_parser("verify-audit", help="Verify SQLite integrity & SHA-256 audit hash chain")
    sub.add_parser("run-due", help="Run all due scheduled workflows (for cron / GitHub Actions)")
    sub.add_parser("report", help="Generate JSON development summary report")
    sub.add_parser("telegram-poll", help="Start private owner-locked Telegram polling loop")

    p_sched = sub.add_parser("run-schedule", help="Run a specific schedule by ID")
    p_sched.add_argument("schedule_id")

    p_ask = sub.add_parser("ask", help="Send an instruction to the Chief Supervisory Agent")
    p_ask.add_argument("instruction")

    p_resume = sub.add_parser("resume-run", help="Resume a persisted unfinished mission by its original run ID")
    p_resume.add_argument("run_id")

    p_probe = sub.add_parser("discover-probe", help="Probe official court repositories")
    p_probe.add_argument("--source", default="ALL")

    p_pdf = sub.add_parser("fetch-pdf", help="Download, hash, extract, and verify an official court PDF")
    p_pdf.add_argument("pdf_url")
    p_pdf.add_argument("--court", default="SCI")

    p_srv = sub.add_parser("serve", help="Start the FastAPI + Mobile PWA server")
    p_srv.add_argument("--host", default=None)
    p_srv.add_argument("--port", type=int, default=None)

    args = parser.parse_args(argv)
    rt = build_runtime()
    s: Settings = rt["settings"]

    if args.cmd == "init-owner-token":
        tok = generate_owner_token()
        s.owner_token_file.write_text(tok + "\n", encoding="utf-8")
        os.chmod(s.owner_token_file, 0o600)
        print(f"Owner token saved to {s.owner_token_file} (mode 0600).")
        print("Export LEXAGENT_OWNER_TOKEN or copy from that file when authenticating privileged actions.")
        return 0

    if args.cmd == "status":
        print(json.dumps(rt["chief"].run_dev_summary_report(), indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "health-check":
        print(json.dumps(rt["integrations"].check_all(), indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "verify-audit":
        chk = rt["db"].integrity_check()
        print(json.dumps(chk, indent=2))
        return 0 if (chk["sqlite_ok"] and chk["audit_chain"]["ok"]) else 1

    if args.cmd == "run-due":
        out = asyncio.run(rt["scheduler"].run_due())
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "run-schedule":
        out = asyncio.run(rt["scheduler"].run_schedule(args.schedule_id, triggered_by="cli"))
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "report":
        print(json.dumps(rt["chief"].run_dev_summary_report(), indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "ask":
        out = asyncio.run(rt["chief"].execute_instruction(args.instruction, initiated_by="cli", source="cli"))
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0 if out.get("ok") else 1

    if args.cmd == "resume-run":
        out = asyncio.run(rt["chief"].resume_run(args.run_id))
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0 if out.get("ok") else 1

    if args.cmd == "discover-probe":
        codes = [c["code"] for c in rt["legal"].list_sources()] if args.source.upper() == "ALL" else [args.source.upper()]
        out = [rt["legal"].probe_source(c) for c in codes]
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0

    if args.cmd == "fetch-pdf":
        staged = rt["legal"].fetch_pdf_and_stage(args.pdf_url, court_code=args.court.upper())
        if staged.get("ok") and not staged.get("duplicate") and staged.get("judgment"):
            verified = rt["legal"].verify_judgment(staged["judgment"]["id"])
            staged["verification"] = {k: v for k, v in verified.items() if k != "judgment"}
        print(json.dumps(staged, indent=2, ensure_ascii=False))
        return 0 if staged.get("ok") else 1

    if args.cmd == "telegram-poll":
        asyncio.run(rt["telegram"].poll_forever())
        return 0

    if args.cmd == "serve":
        host = args.host or s.host
        port = args.port or s.port
        uvicorn.run("lexagent.api:app", host=host, port=port, reload=False)
        return 0

    return 1


if __name__ == "__main__":
    sys.exit(main())
