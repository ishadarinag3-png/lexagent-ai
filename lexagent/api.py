"""FastAPI backend + hardened RBAC + PWA static server for LexAgent AI."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from lexagent.agents import DEPARTMENTS, get_agent, list_agents_dict
from lexagent.antigravity_adapter import sdk_capabilities_report
from lexagent.cli import build_runtime
from lexagent.config import ROOT_DIR, Settings, load_settings
from lexagent.security import SecurityError, redact_secrets, verify_owner_token, verify_telegram_secret

FRONTEND_DIR = ROOT_DIR / "frontend"


class AskRequest(BaseModel):
    instruction: str = Field(..., min_length=3, max_length=2000)


class ControlRequest(BaseModel):
    mode: str = Field(..., pattern="^(running|paused|emergency_stop)$")
    reason: str = Field(default="", max_length=300)


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(..., pattern="^(approved|rejected)$")
    note: str = Field(default="", max_length=500)


class MemoryWriteRequest(BaseModel):
    namespace: str = Field(..., min_length=2, max_length=120)
    mem_key: str = Field(..., min_length=2, max_length=120)
    content: str = Field(..., min_length=2, max_length=8000)
    provenance: str = Field(default="owner", max_length=120)
    source_ref: str = Field(default="", max_length=240)


class FetchPdfRequest(BaseModel):
    pdf_url: str = Field(..., min_length=10, max_length=600)
    court_code: str = Field(default="SCI", max_length=30)
    official_source_url: str = Field(default="", max_length=600)


class JudgmentTransitionRequest(BaseModel):
    new_status: str = Field(..., min_length=3, max_length=40)


class AgentToggleRequest(BaseModel):
    enabled: bool


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    rt = build_runtime(settings or load_settings())
    s: Settings = rt["settings"]

    app = FastAPI(title="LexAgent AI Command Centre", version=s.version)
    app.state.rt = rt

    # Seed preserved fictional sample educational judgment record (never overwrites real records).
    rt["legal"].register_sample_judgment(
        case_title="[Sample Educational Case] State of Punjab v. Gurpreet Singh",
        citation="[Sample Citation - Replace via Admin]",
        court_name="Sangrur District & Sessions Court (Hypothetical)",
        summary=(
            "Preserved fictional teaching judgment illustrating Section 50 NDPS Act personal search safeguards "
            "and transitional savings under Section 531 BNSS, 2023. For educational study only."
        ),
        statutes=["NDPS Act, 1985", "Bharatiya Nagarik Suraksha Sanhita, 2023 (BNSS)"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'"
        )
        return response

    @app.exception_handler(SecurityError)
    async def handle_sec_error(_request: Request, exc: SecurityError):
        return JSONResponse(status_code=exc.status_code, content={"error": str(exc), "code": exc.code})

    def _extract_bearer(auth_header: Optional[str]) -> str:
        if not auth_header:
            return ""
        parts = auth_header.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()
        return ""

    def require_owner(authorization: Optional[str] = Header(default=None)) -> str:
        token = _extract_bearer(authorization)
        if not verify_owner_token(token, s):
            rt["db"].append_event("cybersecurity", "auth_denied", "Blocked unauthorized privileged API request.")
            raise HTTPException(status_code=401, detail="Owner authentication required for privileged operations.")
        return s.owner_email

    def require_read_access(authorization: Optional[str] = Header(default=None)) -> str:
        token = _extract_bearer(authorization)
        if verify_owner_token(token, s):
            return "owner"
        if s.allow_preview:
            return "preview"
        raise HTTPException(status_code=401, detail="Authentication required.")

    @app.get("/api/health")
    def api_health() -> Dict[str, Any]:
        return {
            "ok": True,
            "name": s.app_name,
            "version": s.version,
            "mode": rt["db"].get_control_mode()["mode"],
            "preview_enabled": s.allow_preview,
            "free_tier_only": s.free_tier_only,
        }

    @app.get("/api/auth/session")
    def api_session(authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
        token = _extract_bearer(authorization)
        is_owner = verify_owner_token(token, s)
        return {
            "authenticated": is_owner,
            "role": "owner" if is_owner else ("preview" if s.allow_preview else "anonymous"),
            "owner_token_configured": bool(s.resolve_owner_token()),
            "preview_mode": not is_owner and s.allow_preview,
        }

    @app.get("/api/overview")
    def api_overview(role: str = Depends(require_read_access)) -> Dict[str, Any]:
        rep = rt["chief"].run_dev_summary_report()
        runs = rt["db"].query_all("SELECT id, goal, status, summary, selected_agents_json, created_at, completed_at FROM runs ORDER BY created_at DESC LIMIT 8")
        return {
            "role": role,
            "target_repo": s.target_repo,
            "sdk": sdk_capabilities_report(s),
            "summary": rep,
            "recent_runs": runs,
            "models": rt["router"].list_status(),
        }

    @app.get("/api/agents")
    def api_agents(department: Optional[str] = None, _role: str = Depends(require_read_access)) -> Dict[str, Any]:
        agents = list_agents_dict(department)
        states = {r["agent_id"]: r for r in rt["db"].query_all("SELECT * FROM agent_state")}
        for a in agents:
            st = states.get(a["id"], {})
            a["runtime"] = {
                "enabled": bool(st.get("enabled", 1)),
                "runs_completed": int(st.get("runs_completed", 0)),
                "runs_failed": int(st.get("runs_failed", 0)),
                "last_run_at": st.get("last_run_at"),
                "last_status": st.get("last_status", "idle"),
                "avg_latency_ms": float(st.get("avg_latency_ms", 0.0)),
            }
        return {"departments": list(DEPARTMENTS), "count": len(agents), "agents": agents}

    @app.post("/api/agents/{agent_id}/toggle")
    async def api_toggle_agent(agent_id: str, body: AgentToggleRequest, owner: str = Depends(require_owner)) -> Dict[str, Any]:
        try:
            get_agent(agent_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Agent not found.")
        rt["db"].execute(
            "INSERT INTO agent_state (agent_id, enabled, last_status) VALUES (?, ?, 'idle') "
            "ON CONFLICT(agent_id) DO UPDATE SET enabled = excluded.enabled",
            (agent_id, 1 if body.enabled else 0),
        )
        rt["db"].append_event("chief-supervisor", "agent_toggled", f"{agent_id} enabled={body.enabled} by {owner}")
        await asyncio.to_thread(_flush_firestore)
        return {"ok": True, "agent_id": agent_id, "enabled": body.enabled}

    @app.post("/api/chief/ask")
    async def api_chief_ask(body: AskRequest, owner: str = Depends(require_owner)) -> Dict[str, Any]:
        out = await rt["chief"].execute_instruction(body.instruction, initiated_by=owner, source="pwa")
        return out

    @app.post("/api/chief/run-all")
    async def api_run_all(owner: str = Depends(require_owner)) -> Dict[str, Any]:
        out = await rt["chief"].execute_instruction(
            "Inspect repository architecture, run security audit, check official court sources, verify integrations, and audit ₹0 budget",
            initiated_by=owner,
            source="pwa_run_button",
        )
        return out

    @app.post("/api/chief/runs/{run_id}/resume")
    async def api_resume_run(run_id: str, _owner: str = Depends(require_owner)) -> Dict[str, Any]:
        try:
            out = await rt["chief"].resume_run(run_id)
        except KeyError:
            raise HTTPException(status_code=404, detail="Run not found.")
        return out

    @app.post("/api/control")
    def api_control(body: ControlRequest, owner: str = Depends(require_owner)) -> Dict[str, Any]:
        res = rt["db"].set_control_mode(body.mode, owner, body.reason)
        if rt.get("firestore_sync") is not None:
            rt["firestore_sync"].push_single_latest(rt["db"], "system_control", "id", 1)
        return res

    @app.get("/api/tasks")
    def api_tasks(status: Optional[str] = None, limit: int = 80, _role: str = Depends(require_read_access)) -> Dict[str, Any]:
        return {
            "tasks": rt["queue"].list_tasks(status=status, limit=min(200, max(1, limit))),
            "messages": rt["queue"].list_messages(limit=80),
        }

    @app.get("/api/events")
    def api_events(limit: int = 100, _role: str = Depends(require_read_access)) -> Dict[str, Any]:
        rows = rt["db"].query_all(
            "SELECT seq, event_id, task_id, agent_id, event_type, summary, details_json, entry_hash, created_at "
            "FROM execution_events ORDER BY seq DESC LIMIT ?",
            (min(300, max(1, limit)),),
        )
        return {"events": rows, "chain": rt["db"].verify_event_chain()}

    @app.get("/api/approvals")
    def api_list_approvals(status: Optional[str] = None, _role: str = Depends(require_read_access)) -> Dict[str, Any]:
        return {"approvals": rt["queue"].list_approvals(status=status)}

    @app.post("/api/approvals/{approval_id}/decide")
    async def api_decide_approval(
        approval_id: str,
        body: ApprovalDecisionRequest,
        owner: str = Depends(require_owner),
    ) -> Dict[str, Any]:
        res = rt["queue"].decide_approval(approval_id, body.decision, decided_by=owner, note=body.note)
        if not res:
            raise HTTPException(status_code=404, detail="Approval not found.")
        await asyncio.to_thread(_flush_firestore)
        return {"ok": True, "approval": res}

    @app.get("/api/memory")
    def api_search_memory(q: str = "", ns: Optional[str] = None, include_stale: bool = False, _role: str = Depends(require_read_access)) -> Dict[str, Any]:
        return {"entries": rt["memory"].search(q, namespace_prefix=ns, include_stale=include_stale, limit=40)}

    @app.post("/api/memory")
    async def api_write_memory(body: MemoryWriteRequest, owner: str = Depends(require_owner)) -> Dict[str, Any]:
        entry = rt["memory"].write(
            body.namespace,
            body.mem_key,
            body.content,
            provenance=body.provenance or owner,
            source_ref=body.source_ref,
            verified_by=owner,
        )
        await asyncio.to_thread(_flush_firestore)
        return {"ok": True, "entry": entry}

    @app.get("/api/repo/tree")
    def api_repo_tree(path: str = "", _role: str = Depends(require_read_access)) -> Dict[str, Any]:
        return rt["dev"].list_tree(path)

    @app.get("/api/repo/file")
    def api_repo_file(path: str, _role: str = Depends(require_read_access)) -> Dict[str, Any]:
        return rt["dev"].read_file(path)

    @app.get("/api/repo/diff")
    def api_repo_diff(_role: str = Depends(require_read_access)) -> Dict[str, Any]:
        return {
            "diff": rt["dev"].git_diff(),
            "github": rt["dev"].list_github_prs_and_runs(),
        }

    @app.post("/api/repo/security-scan")
    def api_security_scan(_owner: str = Depends(require_owner)) -> Dict[str, Any]:
        return rt["dev"].scan_security()

    @app.get("/api/judgments/sources")
    def api_judgment_sources(_role: str = Depends(require_read_access)) -> Dict[str, Any]:
        return {"sources": rt["legal"].list_sources()}

    @app.post("/api/judgments/sources/{code}/probe")
    async def api_probe_source(code: str, _owner: str = Depends(require_owner)) -> Dict[str, Any]:
        return await asyncio.to_thread(rt["legal"].probe_source, code)

    @app.get("/api/judgments")
    def api_list_judgments(status: Optional[str] = None, q: str = "", _role: str = Depends(require_read_access)) -> Dict[str, Any]:
        if q.strip():
            return {"mode": "hybrid_fts5_tfidf", "judgments": rt["legal"].hybrid_search(q, limit=25)}
        rows = rt["legal"].list_judgments(status=status, include_samples=True, limit=60)
        for r in rows:
            r["extracted_text"] = r["extracted_text"][:500]
        return {"mode": "list", "judgments": rows}

    @app.post("/api/judgments/fetch")
    async def api_fetch_pdf(body: FetchPdfRequest, _owner: str = Depends(require_owner)) -> Dict[str, Any]:
        staged = await asyncio.to_thread(
            rt["legal"].fetch_pdf_and_stage,
            body.pdf_url,
            court_code=body.court_code.upper(),
            official_source_url=body.official_source_url,
        )
        if staged.get("ok") and not staged.get("duplicate") and staged.get("judgment"):
            ver = await asyncio.to_thread(rt["legal"].verify_judgment, staged["judgment"]["id"])
            staged["verification"] = {k: v for k, v in ver.items() if k != "judgment"}
        await asyncio.to_thread(_flush_firestore)
        return staged

    @app.post("/api/judgments/{judgment_id}/verify")
    async def api_verify_judgment(judgment_id: str, _owner: str = Depends(require_owner)) -> Dict[str, Any]:
        res = rt["legal"].verify_judgment(judgment_id)
        await asyncio.to_thread(_flush_firestore)
        return res

    @app.post("/api/judgments/{judgment_id}/transition")
    async def api_transition_judgment(
        judgment_id: str,
        body: JudgmentTransitionRequest,
        owner: str = Depends(require_owner),
    ) -> Dict[str, Any]:
        try:
            updated = rt["legal"].transition_status(judgment_id, body.new_status, actor=owner, owner_approved=True)
            await asyncio.to_thread(_flush_firestore)
            return {"ok": True, "judgment": updated}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/schedules")
    def api_list_schedules(_role: str = Depends(require_read_access)) -> Dict[str, Any]:
        return {"schedules": rt["scheduler"].list_schedules()}

    def _flush_firestore() -> Dict[str, Any]:
        fs_sync = rt.get("firestore_sync")
        if fs_sync is None:
            return {"enabled": False}
        try:
            counts = fs_sync.push_all(rt["db"])
            return {"enabled": True, "synced_counts": counts}
        except Exception as exc:
            return {"enabled": True, "error": redact_secrets(str(exc))[:300]}

    @app.post("/api/schedules/{schedule_id}/run")
    async def api_run_schedule(schedule_id: str, owner: str = Depends(require_owner)) -> Dict[str, Any]:
        try:
            out = await rt["scheduler"].run_schedule(schedule_id, triggered_by=owner)
            out["persistence"] = await asyncio.to_thread(_flush_firestore)
            if out["persistence"].get("error"):
                raise HTTPException(status_code=503, detail="Schedule state could not be persisted.")
            return out
        except KeyError:
            raise HTTPException(status_code=404, detail="Schedule not found.")

    @app.post("/api/schedules/ingest")
    async def api_ingest_schedule(request: Request, owner: str = Depends(require_owner)) -> Dict[str, Any]:
        """Receives unattended GitHub Actions cron reports and persists them to durable Firestore."""
        payload = await request.json()
        sched_id = str(payload.get("schedule_id", "github-actions")).strip()[:80]
        status = str(payload.get("status", "ok")).strip()[:32]
        summary = redact_secrets(str(payload.get("summary", "")))[:400]
        now_iso = str(payload.get("ran_at", "")).strip() or __import__("lexagent.db", fromlist=["utc_now_iso"]).utc_now_iso()
        rt["db"].execute(
            "UPDATE schedules SET last_run_at = ?, last_status = ?, last_summary = ? WHERE id = ?",
            (now_iso, status, summary, sched_id),
        )
        rt["db"].append_event("website-monitor", "cloud_cron_ingested", f"GitHub Actions {sched_id}: {status} — {summary}", {"source": "github_actions", "by": owner})
        rt["memory"].write(
            "shared/cron",
            f"last_{sched_id}",
            f"[{status}] {summary} @ {now_iso}",
            provenance="github-actions",
            source_ref=sched_id,
        )
        sync_res = await asyncio.to_thread(_flush_firestore)
        return {"ok": True, "schedule_id": sched_id, "persistence": sync_res}

    @app.post("/api/system/sync-firestore")
    async def api_sync_firestore(_owner: str = Depends(require_owner)) -> Dict[str, Any]:
        return await asyncio.to_thread(_flush_firestore)

    @app.get("/api/system/persistence-status")
    def api_persistence_status(_role: str = Depends(require_read_access)) -> Dict[str, Any]:
        fs_sync = rt.get("firestore_sync")
        return {
            "sqlite_path": str(s.db_path),
            "firestore_enabled": fs_sync is not None,
            "firestore_project_id": s.state_firestore_project_id if fs_sync else "",
            "firestore_database_id": s.state_firestore_database_id if fs_sync else "",
            "survives_cloud_run_restart": fs_sync is not None,
        }

    @app.get("/api/integrations")
    def api_list_integrations(_role: str = Depends(require_read_access)) -> Dict[str, Any]:
        saved = rt["integrations"].list_saved()
        if not saved:
            saved = rt["integrations"].check_all()
        return {"integrations": saved}

    @app.post("/api/integrations/check")
    async def api_check_integrations(_owner: str = Depends(require_owner)) -> Dict[str, Any]:
        integrations = await asyncio.to_thread(rt["integrations"].check_all)
        await asyncio.to_thread(_flush_firestore)
        return {"integrations": integrations}

    @app.get("/api/models")
    def api_models(_role: str = Depends(require_read_access)) -> Dict[str, Any]:
        return rt["router"].list_status()

    @app.get("/api/register")
    def api_register(_role: str = Depends(require_read_access)) -> Dict[str, Any]:
        items = rt["db"].query_all("SELECT * FROM dev_register ORDER BY category, item_key")
        return {"items": items, "usage": rt["router"].daily_usage()}

    @app.post("/api/telegram/webhook")
    async def api_telegram_webhook(
        request: Request,
        x_telegram_bot_api_secret_token: Optional[str] = Header(default=None),
    ) -> Dict[str, Any]:
        if not s.telegram_webhook_secret or not verify_telegram_secret(x_telegram_bot_api_secret_token, s):
            raise HTTPException(status_code=401, detail="Invalid or unconfigured Telegram webhook secret.")
        payload = await request.json()
        res = await rt["telegram"].handle_update(payload)
        if res.get("authorized"):
            await asyncio.to_thread(_flush_firestore)
        if res.get("authorized") and res.get("chat_id") and rt["telegram"].is_configured():
            await rt["telegram"].send_message(res["chat_id"], res["reply"])
        return {"ok": res.get("ok", False), "authorized": res.get("authorized", False), "reply": redact_secrets(res.get("reply", ""))}

    # Serve Mobile-First PWA static assets.
    if FRONTEND_DIR.is_dir():
        app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")

        @app.get("/manifest.webmanifest")
        def serve_manifest():
            return FileResponse(FRONTEND_DIR / "manifest.webmanifest", media_type="application/manifest+json")

        @app.get("/sw.js")
        def serve_sw():
            return FileResponse(FRONTEND_DIR / "sw.js", media_type="application/javascript")

        @app.get("/icon.svg")
        def serve_icon():
            return FileResponse(FRONTEND_DIR / "icon.svg", media_type="image/svg+xml")

        @app.get("/")
        def serve_index():
            return FileResponse(FRONTEND_DIR / "index.html", media_type="text/html; charset=utf-8")

    return app


app = create_app()
