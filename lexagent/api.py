"""FastAPI backend + hardened RBAC + PWA static server for LexAgent AI."""

from __future__ import annotations

import asyncio
import json
import math
import os
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from lexagent.agents import AGENTS, DEPARTMENTS, get_agent, list_agents_dict
from lexagent.antigravity_adapter import sdk_capabilities_report
from lexagent.auth_sessions import (
    CSRF_COOKIE_NAME,
    EPHEMERAL_TTL_HOURS,
    PERSISTENT_TTL_DAYS,
    SESSION_COOKIE_NAME,
    create_session,
    list_sessions,
    public_session_view,
    renew_session,
    resolve_session,
    revoke_all_sessions,
    revoke_session,
    rotate_session,
    verify_csrf,
    session_is_fresh,
)
from lexagent.cli import build_runtime
from lexagent.config import ROOT_DIR, Settings, load_settings
from lexagent.db import new_id, utc_now_iso
from lexagent.durable_execution import DurableExecution, ExecutionDenied, require_durable_production
from lexagent.durable_budget import DurableBudget
from lexagent.durable_owner_sessions import DurableOwnerSessions
from lexagent.github_dispatch import dispatch_workflow, is_server_dispatch_configured
from lexagent.legal_research import _pdf_offset
from lexagent.llm_vault import LlmVault, SUPPORTED_PROVIDERS
from lexagent.openhands import install_routes as install_openhands_routes
from lexagent.security import SecurityError, detect_confidential_data, hash_token, redact_secrets, validate_outbound_url, verify_owner_token, verify_scoped_token, verify_telegram_secret
from lexagent import service_tasks as _svc_tasks

FRONTEND_DIR = ROOT_DIR / "frontend"

# Hard ceiling on ordinary JSON request bodies (128 KiB).
MAX_REQUEST_BODY_BYTES = 128 * 1024
# Bounded ceiling solely for authenticated multipart PDF uploads to /api/judgments/upload.
MAX_PDF_UPLOAD_BYTES = 10 * 1024 * 1024
MAX_PDF_UPLOAD_REQUEST_BYTES = MAX_PDF_UPLOAD_BYTES + 64 * 1024
_SAFE_COURT_CODE_RE = re.compile(r"^[A-Z0-9_-]{2,16}$")


class BodySizeLimitMiddleware:
    """Pure-ASGI guard: reject bodies over MAX_REQUEST_BODY_BYTES with 413.

    Declared Content-Length is checked without reading; streamed/chunked
    bodies are buffered only up to the ceiling (bounded memory) and replayed
    to the app, so downstream parsing sees an ordinary request.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") != "http" or scope.get("method") in ("GET", "HEAD", "OPTIONS"):
            await self.app(scope, receive, send)
            return
        limit = (
            MAX_PDF_UPLOAD_REQUEST_BYTES
            if scope.get("method") == "POST" and scope.get("path") == "/api/judgments/upload"
            else MAX_REQUEST_BODY_BYTES
        )
        for name, value in scope.get("headers", []):
            if name.lower() == b"content-length":
                try:
                    declared = int(value)
                except (TypeError, ValueError):
                    declared = -1
                if declared > limit:
                    await self._reject(send)
                    return
                break
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > limit:
                await self._reject(send)
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break
        replayed = False

        async def replay_receive():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return {"type": "http.disconnect"}

        await self.app(scope, replay_receive, send)

    @staticmethod
    async def _reject(send):
        payload = json.dumps(
            {"error": "Request body too large", "code": "request_body_too_large"}
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(payload)).encode()),
                    (b"x-content-type-options", b"nosniff"),
                    (b"cache-control", b"no-store"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": payload})


class AskRequest(BaseModel):
    instruction: str = Field(..., min_length=3, max_length=2000)


class LoginRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=300)
    remember_device: bool = True
    device_label: str = Field(default="", max_length=60)


class CloudDispatchRequest(BaseModel):
    instruction: str = Field(default="", max_length=2000)
    mode: str = Field(default="queued", pattern="^(queued|discover_models|test_all_21)$")


class BudgetReservationRequest(BaseModel):
    tokens: int = Field(ge=0, strict=True)
    run_id: str = Field(default="", max_length=120)
    worker_id: str = Field(default="", max_length=120)
    fence: int = Field(default=0, strict=True, ge=0)


class BudgetAttestationRequest(BaseModel):
    gemini_billing_disabled: bool = Field(strict=True)
    actions_minutes_used_this_month: int = Field(ge=0, le=2000, strict=True)


class CloudClaimRequest(BaseModel):
    worker_id: str = Field(..., min_length=2, max_length=120)


class ControlRequest(BaseModel):
    mode: str = Field(..., pattern="^(running|paused|emergency_stop)$")
    reason: str = Field(default="", max_length=300)


class ServiceTaskApproveRequest(BaseModel):
    expected_content_hash: str = Field(default="", max_length=64)
    approval_authorization: str = Field(default="", max_length=200)


class ServiceTaskSubmitRequest(BaseModel):
    instruction: str = Field(..., min_length=3, max_length=2000)
    idempotency_key: str = Field(..., min_length=8, max_length=128)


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


class LlmSetupRequest(BaseModel):
    provider: str = Field(..., min_length=3, max_length=32)
    api_key: str = Field(default="", max_length=400)
    base_url: str = Field(default="", max_length=300)
    model: str = Field(default="", max_length=120)
    free_verified: Optional[bool] = None
    preferred_gemini_model: str = Field(default="", max_length=64)


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    rt = build_runtime(settings or load_settings())
    s: Settings = rt["settings"]

    # Encrypted owner-only runtime LLM key & model preference vault (survives Cloud Run restarts via Firestore).
    llm_vault = LlmVault(s, rt.get("firestore_sync"))
    try:
        llm_vault.load()
        rt["router"].refresh_settings(llm_vault.resolve_settings(), llm_vault.preferred_gemini_model)
    except Exception:
        pass
    rt["llm_vault"] = llm_vault
    if rt.get("firestore_sync") is not None and rt["router"].shared_reserve is None:
        _server_budget = DurableBudget(rt["firestore_sync"], s)
        rt["router"].shared_reserve = lambda tokens: _server_budget.reserve(tokens)

    app = FastAPI(title="LexAgent AI Command Centre", version=s.version, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(BodySizeLimitMiddleware)
    app.state.rt = rt
    _failed_logins: Dict[str, List[float]] = defaultdict(list)
    _auth_failures: Dict[str, List[float]] = defaultdict(list)
    _service_calls: Dict[str, List[float]] = defaultdict(list)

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

    def _flush_firestore_early() -> Dict[str, Any]:
        fs_sync = rt.get("firestore_sync")
        if fs_sync is None:
            return {"enabled": False}
        try:
            counts = fs_sync.push_all(rt["db"])
            return {"enabled": True, "synced_counts": counts}
        except Exception as exc:
            return {"enabled": True, "error": redact_secrets(str(exc))[:300]}

    def _is_https(request: Request) -> bool:
        if request.url.scheme == "https":
            return True
        if getattr(s, "trust_proxy", False):
            if len(request.headers.getlist("x-forwarded-proto")) != 1:
                return False
            proto = request.headers.get("x-forwarded-proto", "").strip().lower()
            return proto == "https"
        return False

    def _client_ip(request: Request) -> str:
        if getattr(s, "trust_proxy", False):
            # Only the last entry is appended by the trusted proxy; earlier ones are client-supplied.
            xff = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
            if xff:
                return xff
        return request.client.host if request.client else "unknown"

    def _prune(bucket: Dict[str, List[float]], key: str, window: float, now_m: float) -> List[float]:
        recent = [ts for ts in bucket.get(key, []) if now_m - ts < window]
        if recent:
            bucket[key] = recent
        else:
            bucket.pop(key, None)
        # Evict stale keys so spoofed/churning keys cannot grow memory unboundedly.
        if len(bucket) > 4096:
            for k in [k for k, v in bucket.items() if not v or now_m - v[-1] >= window]:
                bucket.pop(k, None)
        return recent

    def _set_auth_cookies(response: Response, request: Request, raw_token: str, sess: Dict[str, Any]) -> None:
        secure = _is_https(request)
        remember = bool(sess.get("remember_device", 1))
        expires = datetime.fromisoformat(sess["expires_at"].replace("Z", "+00:00"))
        cookie_max_age = min(PERSISTENT_TTL_DAYS * 86400, max(0, math.ceil((expires - datetime.now(timezone.utc)).total_seconds()))) if remember else None
        response.set_cookie(
            key=SESSION_COOKIE_NAME,
            value=raw_token,
            httponly=True,
            secure=secure,
            samesite="lax",
            path="/",
            max_age=cookie_max_age,
        )
        response.set_cookie(
            key=CSRF_COOKIE_NAME,
            value=str(sess["csrf_token"]),
            httponly=False,
            secure=secure,
            samesite="lax",
            path="/",
            max_age=cookie_max_age,
        )

    def _clear_auth_cookies(response: Response, request: Request) -> None:
        secure = _is_https(request)
        response.delete_cookie(key=SESSION_COOKIE_NAME, path="/", httponly=True, secure=secure, samesite="lax")
        response.delete_cookie(key=CSRF_COOKIE_NAME, path="/", httponly=False, secure=secure, samesite="lax")

    def _apply_security_headers(request: Request, response: Response) -> None:
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        # V2 externalizes scripts; inline styles remain for UI presentation.
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; connect-src 'self' https://api.github.com; frame-ancestors 'none'; "
            "base-uri 'self'; object-src 'none'; form-action 'self'"
        )
        response.headers["Permissions-Policy"] = "camera=(), microphone=(self), geolocation=(), payment=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        if _is_https(request):
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        # No API response (owner data, task state, or errors) may be stored
        # by browsers/intermediaries; static PWA assets stay cacheable.
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        _apply_security_headers(request, response)
        return response

    @app.exception_handler(Exception)
    async def handle_internal_error(request: Request, _exc: Exception):
        # Starlette runs this handler in ServerErrorMiddleware, outside the
        # security-header middleware, so headers must be applied here too.
        # Never reflect the exception message: it may embed credentials,
        # filesystem paths or client data.
        response = JSONResponse(
            status_code=500,
            content={"error": "Internal server error", "code": "internal_error"},
        )
        _apply_security_headers(request, response)
        return response

    @app.exception_handler(SecurityError)
    async def handle_sec_error(_request: Request, exc: SecurityError):
        return JSONResponse(status_code=exc.status_code, content={"error": str(exc), "code": exc.code})

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError):
        # FastAPI's default 422 echoes the raw submitted ``input`` (whole
        # body for body errors), reflecting credentials/client PII back to
        # the caller. Keep loc/msg/type for usability, drop input/ctx/url.
        detail = [
            {"loc": list(err.get("loc", ())), "msg": err.get("msg", "Invalid value"), "type": err.get("type", "value_error")}
            for err in exc.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": detail})

    def _extract_bearer(auth_header: Optional[str]) -> str:
        if not auth_header:
            return ""
        parts = auth_header.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer":
            return parts[1].strip()
        return ""

    def _require_shared_owner_sessions():
        return require_durable_production() or bool(os.getenv("K_SERVICE", "").strip())

    def _session_op(name, *args, **kwargs):
        fs = rt.get("firestore_sync")
        if fs is not None:
            try:
                return getattr(DurableOwnerSessions(fs, s), name)(*args, **kwargs)
            except ExecutionDenied:
                raise HTTPException(status_code=503, detail="Owner session storage temporarily unavailable. Retry without signing in again.") from None
        if _require_shared_owner_sessions():
            raise HTTPException(status_code=503, detail="Persistent owner session storage unavailable.")
        # Development/local path only; no fallback after shared-authority failure.
        kwargs.pop("replace_token", None)
        return globals()[name](rt["db"], *args, **kwargs)

    def _hosted():
        return _require_shared_owner_sessions() or s.trust_proxy

    def _require_secure_transport(request: Request):
        if _hosted() and not _is_https(request):
            raise HTTPException(status_code=403, detail="HTTPS required for credentials.")

    def _valid_csrf(request, session):
        if any(len(request.headers.getlist(name)) > 1 for name in ("host", "origin", "referer", "x-csrf-token")):
            return False
        return verify_csrf(
            session, request.headers.get("x-csrf-token"),
            origin=request.headers.get("origin"), referer=request.headers.get("referer"),
            host=request.headers.get("host"), scheme="https" if _is_https(request) else request.url.scheme,
        )

    def _authenticate_request(request: Request, authorization: Optional[str]) -> tuple[str, Optional[Dict[str, Any]]]:
        """Return (auth_method, session_row). auth_method is 'bearer' | 'cookie' | 'none'."""
        bearer = _extract_bearer(authorization)
        if bearer:
            _require_secure_transport(request)
        if bearer and verify_owner_token(bearer, s):
            return "bearer", None
        cookie_tok = request.cookies.get(SESSION_COOKIE_NAME, "")
        if cookie_tok:
            if (_hosted() or rt.get("firestore_sync") is not None) and not _is_https(request):
                raise HTTPException(status_code=403, detail="HTTPS required for owner sessions.")
            sess = _session_op("resolve_session", cookie_tok)
            if sess is not None:
                return "cookie", sess
        return "none", None

    def require_owner(request: Request, authorization: Optional[str] = Header(default=None)) -> str:
        method, sess = _authenticate_request(request, authorization)
        if method == "none":
            now_m = time.monotonic()
            ip = _client_ip(request)
            recent = _prune(_auth_failures, ip, 60.0, now_m)
            recent.append(now_m)
            _auth_failures[ip] = recent
            if len(recent) > 30:
                raise HTTPException(status_code=429, detail="Too many failed authentication attempts. Wait 60 seconds.")
            rt["db"].append_event("cybersecurity", "auth_denied", "Blocked unauthorized privileged API request.")
            raise HTTPException(status_code=401, detail="Owner authentication required for privileged operations.")
        if method == "cookie" and sess is not None:
            if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
                if not _valid_csrf(request, sess):
                    rt["db"].append_event("cybersecurity", "csrf_blocked", f"Blocked cookie mutation without valid CSRF token on {request.url.path}.")
                    raise HTTPException(status_code=403, detail="CSRF validation failed. Refresh and retry.")
            request.state.session_row = sess
        else:
            request.state.session_row = None
        request.state.auth_method = method
        return s.owner_email

    def require_read_access(request: Request, authorization: Optional[str] = Header(default=None)) -> str:
        method, sess = _authenticate_request(request, authorization)
        if method != "none":
            request.state.session_row = sess
            request.state.auth_method = method
            return "owner"
        if s.allow_preview:
            request.state.auth_method = "preview"
            return "preview"
        raise HTTPException(status_code=401, detail="Authentication required.")

    def require_owner_read(request: Request, authorization: Optional[str] = Header(default=None)) -> str:
        """Sensitive reads: owner only. Preview (even when explicitly enabled) is blocked."""
        method, sess = _authenticate_request(request, authorization)
        if method == "none":
            raise HTTPException(status_code=401, detail="Owner authentication required for this resource.")
        request.state.session_row = sess
        request.state.auth_method = method
        return "owner"

    def _scoped_check(request: Request, bearer: str, scope: str) -> bool:
        """Shared scoped-token gate: verify + rate limit + audit (all scopes)."""
        if not bearer:
            return False
        _require_secure_transport(request)
        if _hosted() and not (getattr(s, f"{scope}_token_expires_at", "") or "").strip():
            return False
        if not verify_scoped_token(bearer, s, scope):
            return False
        now_m = time.monotonic()
        key = f"{scope}:{hash_token(bearer)[:16]}:{_client_ip(request)}"
        recent = _prune(_service_calls, key, 60.0, now_m)
        if len(recent) >= 120:
            raise HTTPException(status_code=429, detail="Service rate limit exceeded.")
        recent.append(now_m)
        _service_calls[key] = recent
        request.state.auth_method = f"service:{scope}"
        rt["db"].append_event("cybersecurity", "service_access", f"Scoped {scope} token used on {request.url.path}.")
        return True

    def _scoped_or_owner(request: Request, authorization: Optional[str], scope: str) -> str:
        # Specialist scopes are scoped-token only: owner token is NOT a fallback,
        # so a leaked owner credential cannot silently act as every service scope
        # and scoped audit attribution stays exact.
        bearer = _extract_bearer(authorization)
        if _scoped_check(request, bearer, scope):
            return f"service:{scope}"
        raise HTTPException(status_code=401, detail=f"Scoped {scope} credential required.")

    def require_fresh_owner(request: Request, authorization: Optional[str] = Header(default=None)) -> str:
        """Fresh owner authorization for minting approval nonces.

        Owner bearer presentation is fresh by presentation. Cookie sessions must
        have been created by a bearer login within 15 minutes (step-up), otherwise 403.
        Standing task_approve credential alone can never mint: it can only
        present an owner-minted, single-use, task/content/epoch-bound nonce.
        """
        actor = require_owner(request, authorization)
        _check_recent_owner(request)
        return actor

    def _check_recent_owner(request: Request) -> None:
        if getattr(request.state, "auth_method", "") == "cookie":
            if not session_is_fresh(getattr(request.state, "session_row", None) or {}):
                raise HTTPException(status_code=403, detail="Fresh owner authentication required. Sign in again in Settings, then retry this sensitive action.")

    def require_emergency_operator(request: Request, authorization: Optional[str] = Header(default=None)) -> str:
        # Pause/cancel/reject stay immediate: scoped approve OR owner, no nonce,
        # no step-up delay for emergency stopping.
        bearer = _extract_bearer(authorization)
        if _scoped_check(request, bearer, "task_approve"):
            return "service:task_approve"
        return require_owner(request, authorization)

    def require_statutory_read(request: Request, authorization: Optional[str] = Header(default=None)) -> str:
        return _scoped_or_owner(request, authorization, "statutory_read")

    def require_worker(request: Request, authorization: Optional[str] = Header(default=None)) -> str:
        bearer = _extract_bearer(authorization)
        if _scoped_check(request, bearer, "worker"):
            # Optional credential->worker binding: hash-only map, fail closed if configured.
            raw = os.getenv("LEXAGENT_WORKER_CREDENTIAL_BINDINGS", "").strip()
            if raw:
                try:
                    bindings = json.loads(raw)
                except ValueError:
                    raise HTTPException(status_code=503, detail="Worker binding misconfigured.")
                worker = bindings.get(hash_token(bearer)) if isinstance(bindings, dict) else None
                if not isinstance(worker, str) or not worker:
                    raise HTTPException(status_code=403, detail="Worker credential is not bound to an identity.")
                return f"service:worker:{worker}"
            return "service:worker"
        raise HTTPException(status_code=401, detail="Scoped worker credential required.")

    def _check_bound_worker(role: str, claimed: str) -> None:
        if role.startswith("service:worker:") and role.split(":", 2)[2] != claimed:
            raise HTTPException(status_code=403, detail="Worker identity mismatch.")

    def require_read_service(request: Request, authorization: Optional[str] = Header(default=None)) -> str:
        return _scoped_or_owner(request, authorization, "read")

    def require_task_submit(request: Request, authorization: Optional[str] = Header(default=None)) -> str:
        return _scoped_or_owner(request, authorization, "task_submit")

    def require_task_approve(request: Request, authorization: Optional[str] = Header(default=None)) -> str:
        return _scoped_or_owner(request, authorization, "task_approve")

    def require_task_read(request: Request, authorization: Optional[str] = Header(default=None)) -> str:
        bearer = _extract_bearer(authorization)
        for scope in ("read", "task_submit", "task_approve"):
            if _scoped_check(request, bearer, scope):
                return f"service:{scope}"
        raise HTTPException(status_code=401, detail="Scoped task-read credential required.")

    @app.get("/api/health")
    def api_health() -> Dict[str, Any]:
        return {
            "ok": True,
            "name": s.app_name,
            "version": s.version,
            "mode": rt["db"].get_control_mode()["mode"],
            "preview_enabled": s.allow_preview,
            "free_tier_only": s.free_tier_only,
            "trust_proxy_configured": bool(getattr(s, "trust_proxy", False)),
            "server_dispatch_configured": is_server_dispatch_configured(),
        }

    @app.get("/api/auth/session")
    async def api_session(request: Request, response: Response, authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
        method, sess = _authenticate_request(request, authorization)
        is_owner = method != "none"
        csrf_tok = ""
        pub_sess = None
        if method == "cookie" and sess is not None:
            if sess.get("_needs_rotation"):
                rot = _session_op("rotate_session", sess["id"], allow_grace=True, raw_token=request.cookies.get(SESSION_COOKIE_NAME, ""))
                if rot is not None:
                    new_raw, updated = rot
                    await asyncio.to_thread(_flush_firestore_early)
                    _set_auth_cookies(response, request, new_raw, updated)
                    sess = updated
                else:
                    raise HTTPException(status_code=409, detail="Session changed concurrently. Refresh and retry.")
            elif sess.get("_needs_renewal"):
                renewed = _session_op("renew_session", sess["id"], raw_token=request.cookies.get(SESSION_COOKIE_NAME, ""))
                if renewed is not None:
                    await asyncio.to_thread(_flush_firestore_early)
                    raw_cookie = request.cookies.get(SESSION_COOKIE_NAME, "")
                    if raw_cookie:
                        _set_auth_cookies(response, request, raw_cookie, renewed)
                    sess = renewed
                else:
                    raise HTTPException(status_code=409, detail="Session changed concurrently. Refresh and retry.")
            csrf_tok = str(sess.get("csrf_token", ""))
            pub_sess = public_session_view(sess, current_id=sess["id"])
        return {
            "authenticated": is_owner,
            "role": "owner" if is_owner else ("preview" if s.allow_preview else "anonymous"),
            "auth_method": method,
            "owner_token_configured": bool(s.resolve_owner_token()),
            "preview_enabled": s.allow_preview,
            "preview_mode": not is_owner and s.allow_preview,
            "server_dispatch_configured": is_server_dispatch_configured(),
            "https_detected": _is_https(request),
            "trust_proxy_configured": bool(getattr(s, "trust_proxy", False)),
            "csrf_token": csrf_tok,
            "session": pub_sess,
        }

    @app.post("/api/auth/login")
    async def api_auth_login(body: LoginRequest, request: Request, response: Response) -> Dict[str, Any]:
        if (_hosted() or rt.get("firestore_sync") is not None) and not _is_https(request):
            raise HTTPException(status_code=403, detail="HTTPS required for owner login.")
        client_ip = _client_ip(request)
        now_m = time.monotonic()
        recent = _prune(_failed_logins, client_ip, 60.0, now_m)
        if len(recent) >= 10:
            raise HTTPException(status_code=429, detail="Too many failed login attempts. Wait 60 seconds and retry.")

        if not verify_owner_token(body.token.strip(), s):
            _failed_logins[client_ip].append(now_m)
            rt["db"].append_event("cybersecurity", "login_failed", "Rejected invalid Owner token at /api/auth/login.")
            await asyncio.to_thread(_flush_firestore_early)
            raise HTTPException(status_code=401, detail="Invalid Owner Bearer Token.")

        _failed_logins.pop(client_ip, None)
        raw_tok, sess = _session_op(
            "create_session",
            owner_email=s.owner_email,
            remember_device=body.remember_device,
            user_agent=request.headers.get("user-agent", ""),
            device_label=body.device_label,
            replace_token=request.cookies.get(SESSION_COOKIE_NAME, ""),
        )
        rt["db"].append_event(
            "cybersecurity",
            "session_created",
            f"Persistent owner session created for {sess['device_label']} (remember={body.remember_device}).",
            {"session_id": sess["id"]},
        )
        await asyncio.to_thread(_flush_firestore_early)
        _set_auth_cookies(response, request, raw_tok, sess)
        return {
            "ok": True,
            "role": "owner",
            "auth_method": "cookie",
            "csrf_token": str(sess["csrf_token"]),
            "session": public_session_view(sess, current_id=sess["id"]),
            "persistence": rt.get("firestore_sync") is not None,
        }

    @app.post("/api/auth/logout")
    async def api_auth_logout(request: Request, response: Response, authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
        method, sess = _authenticate_request(request, authorization)
        if method == "cookie" and sess is not None:
            if not _valid_csrf(request, sess):
                raise HTTPException(status_code=403, detail="CSRF validation failed.")
            _session_op("revoke_session", sess["id"], reason="owner_logout")
            rt["db"].append_event("cybersecurity", "session_revoked", f"Owner logged out device {sess['device_label']}.", {"session_id": sess["id"]})
            await asyncio.to_thread(_flush_firestore_early)
        _clear_auth_cookies(response, request)
        return {"ok": True, "logged_out": True}

    @app.post("/api/auth/rotate")
    async def api_auth_rotate(request: Request, response: Response, _owner: str = Depends(require_owner)) -> Dict[str, Any]:
        sess = getattr(request.state, "session_row", None)
        if not sess:
            raise HTTPException(status_code=400, detail="Session rotation applies to cookie sessions.")
        rot = _session_op("rotate_session", sess["id"], allow_grace=False, raw_token=request.cookies.get(SESSION_COOKIE_NAME, ""))
        if not rot:
            raise HTTPException(status_code=401, detail="Session inactive.")
        new_raw, updated = rot
        rt["db"].append_event("cybersecurity", "session_rotated", f"Rotated session token for {updated['device_label']}.", {"session_id": updated["id"]})
        await asyncio.to_thread(_flush_firestore_early)
        _set_auth_cookies(response, request, new_raw, updated)
        return {
            "ok": True,
            "csrf_token": str(updated["csrf_token"]),
            "session": public_session_view(updated, current_id=updated["id"]),
        }

    @app.get("/api/auth/sessions")
    def api_auth_list_sessions(request: Request, _owner: str = Depends(require_owner)) -> Dict[str, Any]:
        cur = getattr(request.state, "session_row", None)
        cur_id = cur["id"] if cur else ""
        return {"sessions": _session_op("list_sessions", current_session_id=cur_id, include_revoked=True, limit=30)}

    @app.post("/api/auth/sessions/{session_id}/revoke")
    async def api_auth_revoke_device(session_id: str, request: Request, response: Response, _owner: str = Depends(require_owner)) -> Dict[str, Any]:
        _check_recent_owner(request)
        ok = _session_op("revoke_session", session_id, reason="owner_device_revoked")
        if not ok:
            raise HTTPException(status_code=404, detail="Session not found.")
        rt["db"].append_event("cybersecurity", "session_revoked", f"Revoked device session {session_id}.", {"session_id": session_id})
        await asyncio.to_thread(_flush_firestore_early)
        cur = getattr(request.state, "session_row", None)
        is_current = bool(cur and cur["id"] == session_id)
        if is_current:
            _clear_auth_cookies(response, request)
        return {"ok": True, "revoked_session_id": session_id, "revoked_current": is_current}

    @app.post("/api/auth/logout-all")
    async def api_auth_logout_all(request: Request, response: Response, _owner: str = Depends(require_owner)) -> Dict[str, Any]:
        _check_recent_owner(request)
        count = _session_op("revoke_all_sessions", reason="logout_all_devices")
        rt["db"].append_event("cybersecurity", "sessions_revoked_all", f"Revoked all {count} active owner device sessions.")
        await asyncio.to_thread(_flush_firestore_early)
        _clear_auth_cookies(response, request)
        return {"ok": True, "revoked_count": count}

    @app.get("/api/overview")
    def api_overview(role: str = Depends(require_read_access)) -> Dict[str, Any]:
        rep = rt["chief"].run_dev_summary_report()
        runs = rt["db"].query_all("SELECT id, goal, source, status, summary, selected_agents_json, created_at, completed_at FROM runs ORDER BY created_at DESC LIMIT 8")
        if role == "preview":
            runs = [{k: (redact_secrets(str(v))[:160] if k in {"goal", "summary"} else v) for k, v in r.items()} for r in runs]
            rep = {"status": "preview_sanitized"}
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
        if _role == "preview":
            for a in agents:
                for k in ("system_prompt", "allowed_tools", "denied_tools", "memory_namespace", "kpis", "verification_requirements", "requires_approval_for", "budget", "can_delegate_to"):
                    a.pop(k, None)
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

    def _execution():
        fs = rt.get("firestore_sync")
        if fs is None and require_durable_production():
            raise HTTPException(status_code=503, detail="Durable Firestore state required in production.")
        return DurableExecution(fs, s) if fs is not None else None

    @app.exception_handler(ExecutionDenied)
    async def shared_execution_denied(_request: Request, _exc: ExecutionDenied):
        return JSONResponse(status_code=409, content={"ok": False, "detail": "Shared execution authorization denied or unavailable."})

    @app.post("/api/control")
    def api_control(body: ControlRequest, request: Request, owner: str = Depends(require_owner)) -> Dict[str, Any]:
        if body.mode == "running":
            _check_recent_owner(request)
        durable = _execution()
        if durable is not None:
            durable.set_control(body.mode)
        res = rt["db"].set_control_mode(body.mode, owner, body.reason)
        if rt.get("firestore_sync") is not None:
            rt["firestore_sync"].push_single_latest(rt["db"], "system_control", "id", 1)
        return res

    @app.get("/api/tasks")
    def api_tasks(status: Optional[str] = None, limit: int = 80, _role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        return {
            "tasks": rt["queue"].list_tasks(status=status, limit=min(200, max(1, limit))),
            "messages": rt["queue"].list_messages(limit=80),
        }

    @app.get("/api/events")
    def api_events(limit: int = 100, _role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        rows = rt["db"].query_all(
            "SELECT seq, event_id, task_id, agent_id, event_type, summary, details_json, entry_hash, created_at "
            "FROM execution_events ORDER BY seq DESC LIMIT ?",
            (min(300, max(1, limit)),),
        )
        return {"events": rows, "chain": rt["db"].verify_event_chain()}

    @app.get("/api/approvals")
    def api_list_approvals(status: Optional[str] = None, _role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        return {"approvals": rt["queue"].list_approvals(status=status)}

    @app.post("/api/approvals/{approval_id}/decide")
    async def api_decide_approval(
        approval_id: str,
        body: ApprovalDecisionRequest,
        request: Request,
        owner: str = Depends(require_owner),
    ) -> Dict[str, Any]:
        if body.decision == "approved":
            _check_recent_owner(request)
        try:
            res = rt["queue"].decide_approval(approval_id, body.decision, decided_by=owner, note=body.note)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc))
        if not res:
            raise HTTPException(status_code=404, detail="Approval not found.")
        await asyncio.to_thread(_flush_firestore)
        return {"ok": True, "approval": res}

    @app.get("/api/memory")
    def api_search_memory(q: str = "", ns: Optional[str] = None, include_stale: bool = False, _role: str = Depends(require_owner_read)) -> Dict[str, Any]:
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
    def api_repo_tree(path: str = "", _role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        return rt["dev"].list_tree(path)

    @app.get("/api/repo/file")
    def api_repo_file(path: str, _role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        return rt["dev"].read_file(path)

    @app.get("/api/repo/diff")
    def api_repo_diff(_role: str = Depends(require_owner_read)) -> Dict[str, Any]:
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
        try:
            return await asyncio.to_thread(rt["legal"].probe_source, code)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.get("/api/judgments")
    def api_list_judgments(status: Optional[str] = None, q: str = "", include_unverified: bool = False, _role: str = Depends(require_read_access)) -> Dict[str, Any]:
        if include_unverified and _role != "owner":
            raise HTTPException(status_code=403, detail="Unverified judgments require owner authentication.")
        if q.strip():
            rows = rt["legal"].hybrid_search(q, limit=25, scope="review" if include_unverified else "authority")
            return {"mode": "hybrid_fts5_tfidf", "judgments": rows}
        rows = rt["legal"].list_judgments(status=status, include_samples=True, limit=60, authority_only=not include_unverified)
        for r in rows:
            r["extracted_text"] = redact_secrets(r["extracted_text"][:500]) if _role == "preview" else r["extracted_text"][:500]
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

    @app.post("/api/judgments/upload")
    async def api_upload_pdf(
        file: UploadFile = File(...),
        court_code: str = Form("UPLOADED"),
        official_source_url: str = Form(""),
        _owner: str = Depends(require_owner),
    ) -> Dict[str, Any]:
        raw_name = Path(file.filename or "judgment.pdf").name
        safe_name = re.sub(r"[^A-Za-z0-9._ -]", "_", raw_name).strip(" ._")[:120] or "judgment.pdf"
        if not safe_name.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Only PDF files (.pdf) are accepted.")

        norm_court = (court_code or "UPLOADED").strip().upper()
        if not _SAFE_COURT_CODE_RE.match(norm_court):
            norm_court = "UPLOADED"

        clean_source_url = (official_source_url or "").strip()
        if clean_source_url:
            try:
                validate_outbound_url(clean_source_url, s.allowed_hosts, resolve_dns=False)
            except SecurityError as exc:
                raise HTTPException(status_code=400, detail=f"Invalid official source URL: {exc}")

        chunks: List[bytes] = []
        total = 0
        while True:
            chunk = await file.read(64 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > MAX_PDF_UPLOAD_BYTES:
                raise HTTPException(status_code=413, detail="PDF exceeds the 10 MB upload limit.")
            chunks.append(chunk)
        pdf_bytes = b"".join(chunks)
        if not pdf_bytes or _pdf_offset(pdf_bytes) is None:
            raise HTTPException(status_code=400, detail="Uploaded file is not a valid PDF (missing %PDF- header).")

        staged = await asyncio.to_thread(
            rt["legal"].ingest_pdf_bytes,
            pdf_bytes,
            pdf_url=f"owner-upload://{safe_name}",
            official_source_url=clean_source_url,
            court_code=norm_court,
            created_by_agent="judgment-verifier",
            _fetched_via_tls=False,
            is_owner_upload=True,
        )
        if not staged.get("ok"):
            code = 413 if staged.get("error_code") == "too_large" else 400
            raise HTTPException(status_code=code, detail=str(staged.get("error") or "PDF processing failed."))

        if not staged.get("duplicate") and staged.get("judgment"):
            ver = await asyncio.to_thread(rt["legal"].verify_judgment, staged["judgment"]["id"])
            staged["verification"] = {k: v for k, v in ver.items() if k != "judgment"}
            staged["judgment"] = ver.get("judgment") or staged["judgment"]

        await asyncio.to_thread(_flush_firestore)
        jdg = staged.get("judgment") or {}
        if staged.get("duplicate"):
            staged["plain_summary"] = (
                f"Duplicate prevented — this exact PDF is already stored as "
                f"\"{jdg.get('case_title', 'Existing record')}\" (SHA-256: {str(staged.get('content_hash', ''))[:12]}…)."
            )
        else:
            ver_info = staged.get("verification") or {}
            checks = ver_info.get("checks") or {}
            if not checks.get("injection_safe", True):
                staged["plain_summary"] = (
                    f"Quarantined for safety: suspicious text pattern found in \"{safe_name}\". "
                    f"SHA-256: {str(staged.get('content_hash', ''))[:12]}…"
                )
            elif ver_info.get("status") == "rejected":
                staged["plain_summary"] = (
                    f"Saved \"{safe_name}\" for manual review, but automatic checks flagged issues "
                    f"(SHA-256: {str(staged.get('content_hash', ''))[:12]}…). Not approved for publication."
                )
            else:
                staged["plain_summary"] = (
                    f"Uploaded and extracted \"{jdg.get('case_title', safe_name)}\" "
                    f"(SHA-256: {str(staged.get('content_hash', ''))[:12]}…). "
                    f"Status: Pending Verification — never published without your approval."
                )
        staged["filename"] = safe_name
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
        request: Request,
        owner: str = Depends(require_owner),
    ) -> Dict[str, Any]:
        if body.new_status in {"approved_for_publication", "published"}:
            _check_recent_owner(request)
        try:
            updated = rt["legal"].transition_status(judgment_id, body.new_status, actor=owner, owner_approved=True)
            await asyncio.to_thread(_flush_firestore)
            return {"ok": True, "judgment": updated}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.get("/api/schedules")
    def api_list_schedules(_role: str = Depends(require_owner_read)) -> Dict[str, Any]:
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
    async def api_ingest_schedule(request: Request, owner: str = Depends(require_worker)) -> Dict[str, Any]:
        """Receives unattended GitHub Actions cron reports and persists them to durable Firestore."""
        try:
            payload = await request.json()
        except ValueError:
            payload = None
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="Report must be a JSON object.")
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
    def api_persistence_status(_role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        fs_sync = rt.get("firestore_sync")
        return {
            "sqlite_path": str(s.db_path),
            "firestore_enabled": fs_sync is not None,
            "firestore_project_id": s.state_firestore_project_id if fs_sync else "",
            "firestore_database_id": s.state_firestore_database_id if fs_sync else "",
            "survives_cloud_run_restart": fs_sync is not None,
        }

    @app.get("/api/integrations")
    def api_list_integrations(_role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        saved = rt["integrations"].list_saved()
        if not saved:
            saved = rt["integrations"].check_all()
        return {"integrations": saved}

    @app.post("/api/integrations/check")
    async def api_check_integrations(_owner: str = Depends(require_owner)) -> Dict[str, Any]:
        integrations = await asyncio.to_thread(rt["integrations"].check_all)
        await asyncio.to_thread(_flush_firestore)
        return {"integrations": integrations}

    def _load_cloud_run(run_id: str) -> Optional[Dict[str, Any]]:
        durable = _execution()
        if durable is not None:
            job = durable.get(run_id)
            return durable.view(job) if job else None
        row = rt["db"].query_one("SELECT * FROM runs WHERE id = ? AND source = 'github_actions_cloud'", (run_id,))
        if not row:
            return None
        try:
            rep = json.loads(row.get("report_json") or "{}")
        except Exception:
            rep = {}
        try:
            sel = json.loads(row.get("selected_agents_json") or "[]")
        except Exception:
            sel = []
        return {
            "id": row["id"],
            "goal": row["goal"],
            "initiated_by": row["initiated_by"],
            "source": row["source"],
            "status": row["status"],
            "selected_agents": sel,
            "summary": row["summary"],
            "report": rep,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "completed_at": row["completed_at"],
        }

    def _cloud_budget_snapshot(lease=None, *, fail_closed: bool = True) -> Dict[str, Any]:
        durable = _execution()
        gemini = rt["router"].daily_usage()
        actions = None
        budget_error = ""
        durable_initialized = durable is None
        if durable is not None:
            try:
                actions = durable.budget(lease)
                from lexagent.durable_budget import DurableBudget
                shared = DurableBudget(rt["firestore_sync"], s).snapshot()
                if shared is None:
                    raise ExecutionDenied("Shared daily budget unavailable.")
                gemini.update(shared)
                durable_initialized = True
            except ExecutionDenied as exc:
                if fail_closed:
                    raise
                budget_error = redact_secrets(str(exc))[:200]
                durable_initialized = False
        else:
            actions = rt["router"].monthly_cloud_budget()
        out = {
            "gemini": gemini,
            "actions": actions,
            "free_tier_only": s.free_tier_only,
            "github_repo": s.lexagent_github_repo,
            "workflow_file": s.cloud_workflow_file,
        }
        if not fail_closed:
            out["durable_initialized"] = durable_initialized
            if budget_error:
                out["budget_error"] = budget_error
        return out

    @app.get("/api/cloud/budget")
    def api_cloud_budget(run_id: str = "", worker_id: str = "", fence: int = 0, _role: str = Depends(require_worker)) -> Dict[str, Any]:
        return _cloud_budget_snapshot((run_id, worker_id, fence) if run_id else None)

    @app.post("/api/cloud/budget/attest")
    def attest_cloud_budget(body: BudgetAttestationRequest, _owner: str = Depends(require_fresh_owner)):
        if body.gemini_billing_disabled is not True:
            raise HTTPException(status_code=400, detail="Confirm that the Gemini key's project has no billing account.")
        durable = _execution()
        if durable is None:
            raise HTTPException(status_code=503, detail="Durable Firestore state is not connected.")
        return {"ok": True, **durable.provision_authority(body.actions_minutes_used_this_month)}

    @app.post("/api/cloud/budget/reserve")
    def reserve_cloud_budget(body: BudgetReservationRequest, _role: str = Depends(require_worker)):
        _check_bound_worker(_role, body.worker_id)
        require_running()
        if not s.free_tier_only:
            raise HTTPException(status_code=409, detail="Budget authorization denied.")
        fs = rt.get("firestore_sync")
        if fs is None:
            raise HTTPException(status_code=503, detail="Shared budget unavailable.")
        from lexagent.durable_budget import DurableBudget
        guard = _execution().reservation_guards(body.run_id, body.worker_id, body.fence, body.tokens)
        if not DurableBudget(fs, s).reserve(body.tokens, guard_writes=guard):
            raise HTTPException(status_code=409, detail="Shared reservation denied.")
        return {"reserved": True}

    def require_running() -> None:
        durable = _execution()
        if durable is not None:
            durable._running()
        elif rt["db"].get_control_mode()["mode"] != "running":
            raise HTTPException(status_code=409, detail="Cloud execution is stopped.")

    async def _dispatch_reserved_run(durable, target):
        configured = is_server_dispatch_configured()
        if not configured or durable is None or s.real_dispatch_enabled is not True or s.free_tier_only is not True:
            return {"dispatched": False, "dispatch_source": "queued_only",
                    "server_dispatch_configured": configured,
                    "error": "Instant dispatch requires explicit enablement, durable shared authority and a server credential."}
        # Require a fresh shared daily budget, including on resume. A local
        # counter or a configured token alone is never authority to launch.
        try:
            budget = _cloud_budget_snapshot()
            if (budget["gemini"]["total_tokens"] >= s.daily_token_cap
                    or budget["gemini"]["calls"] >= s.daily_request_cap
                    or not budget["actions"]["allowed_to_dispatch"]):
                raise ExecutionDenied("Free-tier quota exhausted.")
            await asyncio.to_thread(durable.reserve_dispatch, target["inputs"]["run_id"])
        except ExecutionDenied:
            return {"dispatched": False, "dispatch_source": "queued_only",
                    "server_dispatch_configured": configured,
                    "error": "No confirmed shared dispatch reservation; work remains queued."}
        return await asyncio.to_thread(dispatch_workflow, **target)

    @app.post("/api/chief/cloud/dispatch")
    async def api_chief_cloud_dispatch(body: CloudDispatchRequest, owner: str = Depends(require_owner)) -> Dict[str, Any]:
        require_running()
        mode = body.mode
        raw_goal = body.instruction.strip()
        if mode == "discover_models":
            goal = raw_goal or "Discover live Gemini API models and verify free-tier eligibility."
            selected = ["chief-supervisor", "resource-cost-manager"]
        elif mode == "test_all_21":
            goal = raw_goal or "Verify real tool grounding and live Gemini free-tier reasoning across all 21 LexAgent AI agents."
            selected = [a.id for a in AGENTS]
        else:
            if len(raw_goal) < 3:
                raise HTTPException(status_code=400, detail="Instruction must be at least 3 characters.")
            goal = raw_goal
            selected = rt["chief"].plan_instruction(goal)["selected_agents"]

        # Strict confidential client data / PII block before queuing for free-tier Gemini!
        if s.free_tier_only:
            pii = detect_confidential_data(goal)
            if pii["blocked"]:
                rt["db"].append_event("cybersecurity", "pii_blocked_cloud_dispatch", f"Blocked cloud instruction containing: {', '.join(pii['reasons'])}")
                await asyncio.to_thread(_flush_firestore)
                return JSONResponse(
                    status_code=400,
                    content={
                        "ok": False,
                        "status": "blocked_pii",
                        "reasons": pii["reasons"],
                        "error": (
                            f"Blocked before queueing for free-tier AI: detected sensitive/confidential content "
                            f"({', '.join(pii['reasons'])}). Remove PII or confidential client details and retry."
                        ),
                    },
                )

        budget = _cloud_budget_snapshot()
        if not budget["actions"]["allowed_to_dispatch"]:
            return JSONResponse(
                status_code=429,
                content={
                    "ok": False,
                    "status": "blocked_actions_quota",
                    "budget": budget,
                    "error": f"Monthly GitHub Actions safe minute cap reached ({budget['actions']['estimated_billed_minutes']}/{budget['actions']['safe_monthly_minute_cap']}). Execution paused to stay within 2,000 free minutes.",
                },
            )
        if budget["gemini"]["total_tokens"] >= s.daily_token_cap or budget["gemini"]["calls"] >= s.daily_request_cap:
            return JSONResponse(
                status_code=429,
                content={
                    "ok": False,
                    "status": "blocked_quota",
                    "budget": budget,
                    "error": "Daily free-tier Gemini token/request cap reached. Run paused until UTC reset.",
                },
            )

        run_id = new_id("cloud")
        now = utc_now_iso()
        durable = _execution()
        if durable is not None:
            if mode == "test_all_21":
                selected = [a.id for a in AGENTS]
            elif mode != "discover_models":
                selected = list(dict.fromkeys(["chief-supervisor", *selected, "independent-auditor"]))
            durable.create(run_id, goal, selected, mode)
            target = {"repo": s.lexagent_github_repo, "workflow": s.cloud_workflow_file,
                      "ref": "main", "inputs": {"run_id": run_id, "mode": mode}}
            srv_disp = await _dispatch_reserved_run(durable, target)
            return {
                "ok": True,
                "run_id": run_id,
                "status": "queued_cloud",
                "mode": mode,
                "selected_agents": selected,
                "budget": budget,
                "dispatch_target": target,
                **srv_disp,
            }
        rep = {
            "run_mode": mode,
            "execution_type": "github_actions_cloud_llm",
            "cancel_requested": False,
            "worker_id": "",
            "lease_expires_at": "",
            "completed_keys": [],
            "checkpoints": {},
            "agent_outputs": [],
            "tool_calls_count": 0,
            "tokens_in": 0,
            "tokens_out": 0,
            "models_used": [],
            "logs": [f"[{now}] Queued by {owner} (mode={mode}, agents={len(selected)})."],
            "billed_minutes_estimate": 1,
        }
        rt["db"].execute(
            "INSERT INTO runs (id, goal, initiated_by, source, status, selected_agents_json, summary, report_json, created_at, updated_at) "
            "VALUES (?, ?, ?, 'github_actions_cloud', 'queued_cloud', ?, ?, ?, ?, ?)",
            (
                run_id,
                redact_secrets(goal),
                owner,
                json.dumps(selected),
                f"Queued for cloud AI execution ({len(selected)} agents).",
                json.dumps(rep, ensure_ascii=False),
                now,
                now,
            ),
        )
        for idx, aid in enumerate(selected):
            rt["queue"].enqueue(
                goal=redact_secrets(goal),
                title=f"[Cloud AI] {get_agent(aid).name}",
                assigned_agent=aid,
                parent_id=run_id,
                depends_on=[],
                input_data={"kind": "cloud_llm", "order": idx, "mode": mode},
                idempotency_key=f"{run_id}:{aid}",
                max_retries=2,
                timeout_seconds=180,
            )
        target = {
            "repo": s.lexagent_github_repo,
            "workflow": s.cloud_workflow_file,
            "ref": "main",
            "inputs": {"run_id": run_id, "mode": mode},
        }
        srv_disp = await _dispatch_reserved_run(durable, target)
        rep["logs"].append(f"[{utc_now_iso()}] Dispatch source={srv_disp.get('dispatch_source')} dispatched={srv_disp.get('dispatched')}.")
        rt["db"].execute("UPDATE runs SET report_json = ?, updated_at = ? WHERE id = ?", (json.dumps(rep, ensure_ascii=False), utc_now_iso(), run_id))
        rt["db"].append_event("chief-supervisor", "cloud_run_queued", f"Queued cloud run {run_id} ({mode}, {len(selected)} agents, dispatch={srv_disp.get('dispatch_source')})", {"run_id": run_id})
        await asyncio.to_thread(_flush_firestore)
        return {
            "ok": True,
            "run_id": run_id,
            "status": "queued_cloud",
            "mode": mode,
            "selected_agents": selected,
            "dispatch_target": target,
            "budget": budget,
            **srv_disp,
        }

    @app.get("/api/cloud/runs")
    def api_cloud_runs(limit: int = 20, _role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        durable = _execution()
        if durable is not None:
            try:
                jobs = durable.list()[-min(50, max(1, limit)):]
            except ExecutionDenied as exc:
                return {
                    "runs": [],
                    "budget": _cloud_budget_snapshot(fail_closed=False),
                    "durable_initialized": False,
                    "detail": redact_secrets(str(exc))[:200],
                }
            return {
                "runs": [durable.view(j) for j in reversed(jobs)],
                "budget": _cloud_budget_snapshot(fail_closed=False),
            }
        rows = rt["db"].query_all(
            "SELECT id FROM runs WHERE source = 'github_actions_cloud' ORDER BY created_at DESC LIMIT ?",
            (min(50, max(1, limit)),),
        )
        runs = [r for r in (_load_cloud_run(x["id"]) for x in rows) if r is not None]
        return {"runs": runs, "budget": _cloud_budget_snapshot(fail_closed=False)}

    @app.get("/api/cloud/runs/{run_id}")
    def api_cloud_run_detail(run_id: str, _role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        run = _load_cloud_run(run_id)
        if not run:
            raise HTTPException(status_code=404, detail="Cloud run not found.")
        run["tasks"] = rt["queue"].list_tasks(parent_id=run_id, limit=100)
        return {"run": run}

    @app.get("/api/cloud/queue/next")
    def api_cloud_queue_next(_owner: str = Depends(require_worker)) -> Dict[str, Any]:
        durable = _execution()
        if durable is not None:
            job = durable.next()
            return {"ok": True, "run": {"id": job["id"]} if job else None,
                    "control_mode": durable.control()[0]["mode"], "budget": _cloud_budget_snapshot()}
        now_iso = utc_now_iso()
        # Pick oldest queued run, OR interrupted running_cloud run whose lease expired.
        rows = rt["db"].query_all(
            "SELECT id FROM runs WHERE source = 'github_actions_cloud' AND status IN ('queued_cloud', 'running_cloud') ORDER BY created_at ASC LIMIT 20"
        )
        for row in rows:
            run = _load_cloud_run(row["id"])
            if not run:
                continue
            if run["status"] == "queued_cloud" and not run["report"].get("cancel_requested"):
                return {"ok": True, "run": run, "control_mode": rt["db"].get_control_mode()["mode"], "budget": _cloud_budget_snapshot()}
            if run["status"] == "running_cloud":
                exp = str(run["report"].get("lease_expires_at") or "")
                if exp and exp < now_iso and not run["report"].get("cancel_requested"):
                    return {"ok": True, "run": run, "recovered_expired_lease": True, "control_mode": rt["db"].get_control_mode()["mode"], "budget": _cloud_budget_snapshot()}
        return {"ok": True, "run": None, "control_mode": rt["db"].get_control_mode()["mode"], "budget": _cloud_budget_snapshot()}

    @app.post("/api/cloud/runs/{run_id}/claim")
    async def api_cloud_run_claim(run_id: str, body: CloudClaimRequest, _owner: str = Depends(require_worker)) -> Dict[str, Any]:
        _check_bound_worker(_owner, body.worker_id)
        require_running()
        durable = _execution()
        if durable is not None:
            return durable.claim(run_id, body.worker_id)
        run = _load_cloud_run(run_id)
        if not run:
            raise HTTPException(status_code=404, detail="Cloud run not found.")
        rep = dict(run["report"])
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        if rep.get("cancel_requested"):
            return {"ok": False, "status": "cancelled", "error": "Run was cancelled before claim."}
        # Replay guard: only queued runs, or running runs with an expired
        # lease, may be claimed. Terminal/completed runs can never replay.
        if run["status"] == "running_cloud":
            lease = str(rep.get("lease_expires_at") or "")
            if not lease or lease >= now:
                raise HTTPException(status_code=409, detail="Cloud run already claimed with an active lease.")
        elif run["status"] != "queued_cloud":
            raise HTTPException(status_code=409, detail=f"Cloud run in status {run['status']} cannot be claimed.")
        rep["worker_id"] = body.worker_id
        rep["lease_expires_at"] = (now_dt + timedelta(minutes=15)).isoformat()
        rep.setdefault("logs", []).append(f"[{now}] Claimed by worker {body.worker_id}.")
        rt["db"].execute(
            "UPDATE runs SET status = 'running_cloud', report_json = ?, updated_at = ? WHERE id = ?",
            (json.dumps(rep, ensure_ascii=False), now, run_id),
        )
        rt["db"].append_event("chief-supervisor", "cloud_run_claimed", f"Worker {body.worker_id} claimed {run_id}", {"run_id": run_id})
        await asyncio.to_thread(_flush_firestore)
        return {
            "ok": True,
            "run_id": run_id,
            "goal": run["goal"],
            "run_mode": rep.get("run_mode", "queued"),
            "selected_agents": run["selected_agents"],
            "completed_keys": rep.get("completed_keys", []),
            "agent_outputs": rep.get("agent_outputs", []),
            "checkpoints": rep.get("checkpoints", {}),
            "control_mode": rt["db"].get_control_mode()["mode"],
        }

    @app.post("/api/cloud/runs/{run_id}/begin-step")
    async def api_cloud_begin_step(run_id: str, request: Request, _role: str = Depends(require_worker)):
        durable = _execution()
        if durable is None:
            raise HTTPException(status_code=503, detail="Shared execution unavailable.")
        payload = await request.json()
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="Invalid step payload.")
        _check_bound_worker(_role, str(payload.get("worker_id") or ""))
        return durable.begin_step(run_id, payload.get("worker_id"), payload.get("fence"), payload.get("agent_id"))

    @app.post("/api/cloud/runs/{run_id}/heartbeat")
    async def api_cloud_run_heartbeat(run_id: str, request: Request, _role: str = Depends(require_worker)):
        durable = _execution()
        if durable is None:
            raise HTTPException(status_code=503, detail="Shared execution unavailable.")
        payload = await request.json()
        if not isinstance(payload, dict):
            raise HTTPException(status_code=400, detail="Invalid heartbeat payload.")
        _check_bound_worker(_role, str(payload.get("worker_id") or ""))
        return durable.heartbeat(run_id, payload.get("worker_id"), payload.get("fence"))

    @app.post("/api/cloud/runs/{run_id}/progress")
    async def api_cloud_run_progress(run_id: str, request: Request, _owner: str = Depends(require_worker)) -> Dict[str, Any]:
        durable = _execution()
        if durable is not None:
            payload = await request.json()
            if not isinstance(payload, dict):
                raise HTTPException(status_code=400, detail="Invalid progress payload.")
            _check_bound_worker(_owner, str(payload.get("worker_id") or ""))
            return durable.progress(run_id, payload.get("worker_id"), payload.get("fence"), payload)
        run = _load_cloud_run(run_id)
        if not run:
            raise HTTPException(status_code=404, detail="Cloud run not found.")
        # Replay guard: progress only from an actively claimed run.
        if run["status"] != "running_cloud":
            raise HTTPException(status_code=409, detail=f"Cloud run in status {run['status']} cannot accept progress.")
        payload = await request.json()
        rep = dict(run["report"])
        now_dt = datetime.now(timezone.utc)
        now = now_dt.isoformat()
        rep["lease_expires_at"] = (now_dt + timedelta(minutes=15)).isoformat()

        if payload.get("discovery"):
            rep["discovery"] = payload["discovery"]
        if payload.get("billed_minutes_estimate"):
            rep["billed_minutes_estimate"] = max(int(rep.get("billed_minutes_estimate", 1)), int(payload["billed_minutes_estimate"]))
        if payload.get("checkpoint"):
            rep["checkpoints"] = {**(rep.get("checkpoints") or {}), **payload["checkpoint"]}
        if payload.get("log_entry"):
            logs = list(rep.get("logs") or [])
            logs.append(redact_secrets(str(payload["log_entry"]))[:500])
            rep["logs"] = logs[-80:]

        ao = payload.get("agent_output")
        if isinstance(ao, dict) and ao.get("agent_id"):
            outs = [o for o in (rep.get("agent_outputs") or []) if o.get("agent_id") != ao.get("agent_id")]
            outs.append(ao)
            rep["agent_outputs"] = outs
            rep["tokens_in"] = sum(int(o.get("tokens_in", 0)) for o in outs)
            rep["tokens_out"] = sum(int(o.get("tokens_out", 0)) for o in outs)
            rep["tool_calls_count"] = sum(len(o.get("tool_calls") or []) for o in outs)
            rep["models_used"] = sorted({o.get("model", "none") for o in outs if o.get("model") and o.get("model") != "none"})
            aid = str(ao["agent_id"])
            rt["chief"]._update_agent_metrics(aid, bool(ao.get("ok")), float(ao.get("latency_ms", 0.0)))
            rt["db"].execute(
                "UPDATE tasks SET status = ?, result_json = ?, error_message = ?, updated_at = ?, completed_at = ? WHERE idempotency_key = ?",
                (
                    "completed" if ao.get("ok") else "failed",
                    json.dumps(ao, ensure_ascii=False)[:12000],
                    redact_secrets(str(ao.get("error", "")))[:500],
                    now,
                    now,
                    f"{run_id}:{aid}",
                ),
            )
            rt["db"].append_event(aid, "cloud_agent_step", f"{ao.get('inference_type')} model={ao.get('model')} ok={ao.get('ok')}", {"run_id": run_id})

        ck = payload.get("completed_key")
        if ck:
            keys = set(rep.get("completed_keys") or [])
            keys.add(str(ck))
            rep["completed_keys"] = sorted(keys)

        ur = payload.get("usage_record")
        if isinstance(ur, dict):
            rt["db"].execute(
                "INSERT INTO usage_ledger (provider, model, agent_id, task_id, tokens_in, tokens_out, estimated_cost_inr, tier, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    str(ur.get("provider", "gemini")),
                    str(ur.get("model", "none")),
                    str(ur.get("agent_id", "chief-supervisor")),
                    run_id,
                    int(ur.get("tokens_in", 0)),
                    int(ur.get("tokens_out", 0)),
                    0.0,
                    "free",
                    str(ur.get("status", "ok")),
                    now,
                ),
            )

        for mw in payload.get("memory_writes") or []:
            if isinstance(mw, dict) and mw.get("namespace") and mw.get("mem_key"):
                rt["memory"].write(
                    str(mw["namespace"]),
                    str(mw["mem_key"]),
                    redact_secrets(str(mw.get("content", "")))[:4000],
                    provenance=str(mw.get("provenance", "github-actions-worker")),
                    source_ref=str(mw.get("source_ref", run_id)),
                )

        new_status = str(payload.get("status") or run["status"])
        if new_status not in {"running_cloud", "completed", "completed_with_issues", "cancelled", "failed", "blocked_pii", "blocked_quota", "blocked_budget_unverified"}:
            raise HTTPException(status_code=400, detail=f"Invalid cloud run status transition to {new_status}.")
        new_summary = redact_secrets(str(payload.get("summary") or run["summary"]))[:400]
        completed_at = now if new_status in {"completed", "completed_with_issues", "cancelled", "failed", "blocked_pii", "blocked_quota"} else run["completed_at"]
        rt["db"].execute(
            "UPDATE runs SET status = ?, summary = ?, report_json = ?, updated_at = ?, completed_at = ? WHERE id = ?",
            (new_status, new_summary, json.dumps(rep, ensure_ascii=False), now, completed_at, run_id),
        )
        await asyncio.to_thread(_flush_firestore)
        return {
            "ok": True,
            "control_mode": rt["db"].get_control_mode()["mode"],
            "cancel_requested": bool(rep.get("cancel_requested", False)),
        }

    @app.post("/api/cloud/runs/{run_id}/cancel")
    async def api_cloud_run_cancel(run_id: str, owner: str = Depends(require_owner)) -> Dict[str, Any]:
        durable = _execution()
        if durable is not None:
            job = durable.cancel(run_id)
            return {"ok": True, "run_id": run_id, "status": job["status"], "cancel_requested": True}
        run = _load_cloud_run(run_id)
        if not run:
            raise HTTPException(status_code=404, detail="Cloud run not found.")
        rep = dict(run["report"])
        rep["cancel_requested"] = True
        now = utc_now_iso()
        new_status = "cancelled" if run["status"] == "queued_cloud" else run["status"]
        rep.setdefault("logs", []).append(f"[{now}] Cancel requested by {owner}.")
        rt["db"].execute(
            "UPDATE runs SET status = ?, report_json = ?, updated_at = ?, completed_at = ? WHERE id = ?",
            (new_status, json.dumps(rep, ensure_ascii=False), now, now if new_status == "cancelled" else run["completed_at"], run_id),
        )
        rt["db"].append_event("chief-supervisor", "cloud_run_cancelled", f"Cancel requested for {run_id} by {owner}")
        await asyncio.to_thread(_flush_firestore)
        return {"ok": True, "run_id": run_id, "status": new_status, "cancel_requested": True}

    @app.post("/api/cloud/runs/{run_id}/resume")
    async def api_cloud_run_resume(run_id: str, owner: str = Depends(require_owner)) -> Dict[str, Any]:
        require_running()
        durable = _execution()
        if durable is not None:
            job = durable.resume(run_id)
            target = {"repo": s.lexagent_github_repo, "workflow": s.cloud_workflow_file,
                      "ref": "main", "inputs": {"run_id": run_id, "mode": job["run_mode"]}}
            srv_disp = await _dispatch_reserved_run(durable, target)
            return {"ok": True, "run_id": run_id, "status": job["status"],
                    "completed_keys": job["completed_keys"], **srv_disp}
        run = _load_cloud_run(run_id)
        if not run:
            raise HTTPException(status_code=404, detail="Cloud run not found.")
        rep = dict(run["report"])
        now = utc_now_iso()
        rep["cancel_requested"] = False
        rep["lease_expires_at"] = ""
        rep.setdefault("logs", []).append(f"[{now}] Re-queued from checkpoint by {owner} (skipping {len(rep.get('completed_keys', []))} completed agents).")
        rt["db"].execute(
            "UPDATE runs SET status = 'queued_cloud', report_json = ?, updated_at = ?, completed_at = NULL WHERE id = ?",
            (json.dumps(rep, ensure_ascii=False), now, run_id),
        )
        target = {
            "repo": s.lexagent_github_repo,
            "workflow": s.cloud_workflow_file,
            "ref": "main",
            "inputs": {"run_id": run_id, "mode": rep.get("run_mode", "queued")},
        }
        srv_disp = await _dispatch_reserved_run(durable, target)
        rt["db"].append_event("chief-supervisor", "cloud_run_resumed", f"Resumed {run_id} from checkpoint by {owner} (dispatch={srv_disp.get('dispatch_source')})")
        await asyncio.to_thread(_flush_firestore)
        return {
            "ok": True,
            "run_id": run_id,
            "status": "queued_cloud",
            "completed_keys": rep.get("completed_keys", []),
            "dispatch_target": target,
            **srv_disp,
        }

    @app.get("/api/models")
    def api_models(_role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        data = rt["router"].list_status()
        data["cloud_budget"] = _cloud_budget_snapshot(fail_closed=False)
        data["preferred_gemini_model"] = llm_vault.preferred_gemini_model
        data["budget_authorized_today"] = bool((data["cloud_budget"] or {}).get("durable_initialized") and (data["cloud_budget"] or {}).get("gemini"))
        disc_rows = rt["memory"].search("discovered_gemini_models", namespace_prefix="shared/models", limit=1)
        data["discovered_models"] = json.loads(disc_rows[0]["content"]) if disc_rows else None
        return data

    @app.get("/api/control-centre/readiness")
    def api_control_centre_readiness(_role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        """Consolidated, secret-redacted iPhone Control Centre readiness snapshot (owner-only)."""
        import os as _os
        from lexagent.model_router import MODEL_POLICY_TABLE

        agents_list = list_agents_dict()
        states = {r["agent_id"]: r for r in rt["db"].query_all("SELECT * FROM agent_state")}
        agents_out = []
        for a in agents_list:
            st = states.get(a["id"], {})
            agents_out.append({
                "id": a["id"],
                "name": a["name"],
                "department": a["department"],
                "model_tier": a["model_tier"],
                "requires_approval_for": list(a.get("requires_approval_for") or []),
                "budget": a.get("budget"),
                "enabled": bool(st.get("enabled", 1)),
                "runs_completed": int(st.get("runs_completed", 0)),
                "runs_failed": int(st.get("runs_failed", 0)),
                "last_run_at": st.get("last_run_at"),
                "last_status": st.get("last_status", "idle"),
                "avg_latency_ms": float(st.get("avg_latency_ms", 0.0)),
            })

        live_rows = rt["db"].query_all(
            "SELECT DISTINCT agent_id FROM usage_ledger "
            "WHERE status='ok' AND tokens_out > 0 AND provider IN ('gemini-hydrogen','gemini-flash','gemini-flash-lite','local-openai','openai-compat')"
        )
        live_agent_ids = sorted(str(r["agent_id"]) for r in live_rows if r.get("agent_id") in AGENT_BY_ID)
        recent_tasks = rt["queue"].list_tasks(limit=100)
        diagnostics = rt["chief"].build_failure_diagnostics([
            {
                "id": t["id"],
                "title": t["title"],
                "agent": t["assigned_agent"],
                "status": t["status"],
                "attempts": t["attempts"],
                "depends_on": t.get("depends_on") or [],
                "error": t["error_message"],
            }
            for t in recent_tasks
        ])
        model_status = rt["router"].list_status()
        cloud_budget = _cloud_budget_snapshot(fail_closed=False)
        pending_approvals = rt["queue"].list_approvals(status="pending")
        integrity = rt["db"].integrity_check()
        worker_exp = _os.getenv("LEXAGENT_WORKER_TOKEN_EXPIRES_AT", "").strip()
        return {
            "control_mode": rt["db"].get_control_mode(),
            "emergency_stop_active": rt["db"].get_control_mode().get("mode") == "emergency_stop",
            "execution_honesty": {
                "execution_mode": s.execution_mode,
                "real_dispatch_enabled": bool(s.real_dispatch_enabled),
                "total_agents": len(agents_out),
                "live_llm_verified_agents_count": len(live_agent_ids),
                "live_llm_verified_agent_ids": live_agent_ids,
                "deterministic_only_agents_count": max(0, len(agents_out) - len(live_agent_ids)),
                "publication_allowed": False,
            },
            "models": {
                **model_status,
                "preferred_gemini_model": llm_vault.preferred_gemini_model,
                "model_policy": list(MODEL_POLICY_TABLE),
                "cooldowns": rt["router"].get_cooldowns() if hasattr(rt["router"], "get_cooldowns") else {},
            },
            "budget": {
                "free_tier_only": bool(s.free_tier_only),
                "monthly_budget_inr": float(s.monthly_budget_inr),
                "budget_authorized_today": bool((cloud_budget or {}).get("durable_initialized") and (cloud_budget or {}).get("gemini")),
                "cloud_budget": cloud_budget,
            },
            "approvals": {
                "pending_count": len(pending_approvals),
                "policy": rt["chief"].approval_policy_report(),
            },
            "cloud_readiness": {
                "firestore_connected": rt.get("firestore_sync") is not None,
                "server_dispatch_configured": is_server_dispatch_configured(),
                "worker_token_env_present": bool(_os.getenv("LEXAGENT_WORKER_TOKEN", "").strip()),
                "worker_token_expires_at": worker_exp or None,
                "gemini_key_present": bool(s.gemini_api_key or _os.getenv("GEMINI_API_KEY", "").strip()),
                "test_hooks_active": bool(rt["router"].test_hooks_active()) if hasattr(rt["router"], "test_hooks_active") else False,
            },
            "diagnostics": diagnostics,
            "audit": integrity,
            "agents": agents_out,
        }

    def _model_setup_payload() -> Dict[str, Any]:
        view = llm_vault.masked_view()
        budget = _cloud_budget_snapshot(fail_closed=False)
        view["budget_authorized_today"] = bool((budget or {}).get("durable_initialized") and (budget or {}).get("gemini"))
        view["budget_error"] = (budget or {}).get("budget_error", "")
        view["server_dispatch_configured"] = is_server_dispatch_configured()
        return view

    @app.get("/api/models/setup")
    def api_models_setup_get(response: Response, _role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        llm_vault.load()
        rt["router"].refresh_settings(llm_vault.resolve_settings(), llm_vault.preferred_gemini_model)
        return _model_setup_payload()

    @app.post("/api/models/setup")
    async def api_models_setup_save(
        request: Request,
        response: Response,
        req: LlmSetupRequest,
        owner: str = Depends(require_owner),
    ) -> Dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        if (_hosted() or rt.get("firestore_sync") is not None) and not _is_https(request):
            raise HTTPException(status_code=400, detail="HTTPS is required to save API credentials.")
        provider = req.provider.strip().lower()
        if provider not in SUPPORTED_PROVIDERS:
            raise HTTPException(status_code=400, detail="Unsupported LLM provider.")
        try:
            saved = await asyncio.to_thread(
                llm_vault.save_provider,
                provider=provider,
                api_key=req.api_key,
                base_url=req.base_url,
                model=req.model,
                free_verified=req.free_verified,
                preferred_gemini_model=req.preferred_gemini_model,
            )
            rt["router"].refresh_settings(llm_vault.resolve_settings(), llm_vault.preferred_gemini_model)
        except ExecutionDenied as exc:
            raise HTTPException(status_code=503, detail=redact_secrets(str(exc))) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=redact_secrets(str(exc))) from exc
        hint_note = f" ({saved['key_hint']})" if saved.get("key_hint") else ""
        rt["db"].append_event(
            "cybersecurity",
            "llm_key_updated",
            f"Owner {owner} saved encrypted settings for provider '{provider}'{hint_note}.",
        )
        await asyncio.to_thread(_flush_firestore)
        return {"ok": True, "saved": saved, **_model_setup_payload()}

    @app.delete("/api/models/setup/{provider}")
    async def api_models_setup_delete(
        request: Request,
        response: Response,
        provider: str,
        owner: str = Depends(require_owner),
    ) -> Dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        if (_hosted() or rt.get("firestore_sync") is not None) and not _is_https(request):
            raise HTTPException(status_code=400, detail="HTTPS is required to modify API credentials.")
        pid = provider.strip().lower()
        if pid not in SUPPORTED_PROVIDERS:
            raise HTTPException(status_code=400, detail="Unsupported LLM provider.")
        try:
            res = await asyncio.to_thread(llm_vault.delete_provider, pid)
            rt["router"].refresh_settings(llm_vault.resolve_settings(), llm_vault.preferred_gemini_model)
        except ExecutionDenied as exc:
            raise HTTPException(status_code=503, detail=redact_secrets(str(exc))) from exc
        rt["db"].append_event(
            "cybersecurity",
            "llm_key_removed",
            f"Owner {owner} removed vault credentials for provider '{pid}'.",
        )
        await asyncio.to_thread(_flush_firestore)
        return {"ok": True, "deleted": res, **_model_setup_payload()}

    @app.post("/api/models/test/{provider}")
    async def api_models_test_provider(
        response: Response,
        provider: str,
        _owner: str = Depends(require_owner),
    ) -> Dict[str, Any]:
        response.headers["Cache-Control"] = "no-store"
        pid = provider.strip().lower()
        if pid not in SUPPORTED_PROVIDERS:
            raise HTTPException(status_code=400, detail="Unsupported LLM provider.")
        result = await asyncio.to_thread(llm_vault.probe_provider, pid)
        if pid == "gemini" and result.get("ok"):
            try:
                rt["memory"].write(
                    "shared/models",
                    "discovered_gemini_models",
                    json.dumps(
                        {
                            "ok": True,
                            "checked_at": utc_now_iso(),
                            "total_models_returned": result.get("total_models", 0),
                            "free_eligible": result.get("free_eligible", []),
                        }
                    ),
                    provenance="owner_key_probe",
                    source_ref="https://generativelanguage.googleapis.com/v1beta/models",
                    author_agent="chief-supervisor",
                )
            except Exception:
                pass
        rt["db"].append_event(
            "resource-cost-manager",
            "llm_key_probed",
            f"Read-only probe for '{pid}': ok={bool(result.get('ok'))}.",
        )
        return result

    @app.get("/api/register")
    def api_register(_role: str = Depends(require_owner_read)) -> Dict[str, Any]:
        items = rt["db"].query_all("SELECT * FROM dev_register ORDER BY category, item_key")
        return {"items": items, "usage": rt["router"].daily_usage()}

    @app.get("/api/service/health")
    def api_service_health(_role: str = Depends(require_read_service)) -> Dict[str, Any]:
        durable = _execution()
        mode = durable.control()[0]["mode"] if durable is not None else rt["db"].get_control_mode()["mode"]
        return {"ok": True, "name": s.app_name, "version": s.version, "mode": mode}

    @app.get("/api/service/agents")
    def api_service_agents(_role: str = Depends(require_read_service)) -> Dict[str, Any]:
        return {"count": len(AGENTS), "agents": [
            {"id": a.id, "number": a.number, "name": a.name, "department": a.department, "role": a.role}
            for a in AGENTS]}

    def _provisions():
        from lexagent.durable_provisions import DurableProvisions
        fs = rt.get("firestore_sync")
        if fs is None:
            raise ExecutionDenied("Canonical statute candidate storage unavailable.")
        return DurableProvisions(fs, s)

    async def _provision_payload(request: Request) -> Dict[str, Any]:
        # Intentional small, strict JSON boundary: reject unknown/private data
        # without echoing raw caller input through validation error responses.
        def unique_keys(pairs):
            out = {}
            for key, value in pairs:
                if key in out:
                    raise ValueError("duplicate key")
                out[key] = value
            return out
        try:
            raw = bytearray()
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 2048:
                    raise ValueError("body too large")
                raw.extend(chunk)
            body = json.loads(raw, object_pairs_hook=unique_keys)
            if not isinstance(body, dict):
                raise ValueError("object required")
            return body
        except (ValueError, UnicodeError, RecursionError):
            raise HTTPException(status_code=422, detail="Invalid statute metadata request.") from None

    @app.get("/api/service/provision-sources")
    def api_statute_sources(_role: str = Depends(require_statutory_read)) -> Dict[str, Any]:
        from lexagent.durable_provisions import source_manifest
        items = source_manifest()
        return {"items": items, "count": len(items)}

    @app.get("/api/service/provisions")
    def api_statute_candidates(_role: str = Depends(require_statutory_read)) -> Dict[str, Any]:
        items = _provisions().list_metadata()
        return {"items": items, "count": len(items)}

    @app.post("/api/service/provisions", status_code=201)
    async def api_statute_submit(request: Request, response: Response,
                                 role: str = Depends(require_task_submit)) -> Dict[str, Any]:
        body = await _provision_payload(request)
        try:
            out = await asyncio.to_thread(_provisions().submit, body, role)
        except _svc_tasks.ServiceTaskError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None
        if not out["created"]:
            response.status_code = 200
        return out

    @app.post("/api/service/provisions/{candidate_id}/review")
    async def api_statute_review(candidate_id: str, request: Request,
                                 owner: str = Depends(require_owner)) -> Dict[str, Any]:
        body = await _provision_payload(request)
        try:
            return await asyncio.to_thread(_provisions().review, candidate_id, body, owner)
        except _svc_tasks.ServiceTaskError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None

    @app.post("/api/service/provisions/{candidate_id}/supersede")
    async def api_statute_supersede(candidate_id: str, request: Request,
                                    owner: str = Depends(require_fresh_owner)) -> Dict[str, Any]:
        body = await _provision_payload(request)
        try:
            return await asyncio.to_thread(_provisions().supersede, candidate_id, body, owner)
        except _svc_tasks.ServiceTaskError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from None

    @app.get("/api/service/tasks")
    def api_service_tasks(limit: int = 20, _role: str = Depends(require_read_service)) -> Dict[str, Any]:
        rows = rt["db"].query_all(
            "SELECT id, assigned_agent, status, created_at, updated_at, completed_at FROM tasks ORDER BY created_at DESC LIMIT ?",
            (min(50, max(1, limit)),))
        durable = _durable_service()
        if durable is not None:
            rows += durable.list_metadata(min(50, max(1, limit)))
            rows = sorted(rows, key=lambda task: task["created_at"], reverse=True)[:min(50, max(1, limit))]
        return {"tasks": rows}

    @app.get("/api/service/runs")
    def api_service_runs(limit: int = 10, _role: str = Depends(require_read_service)) -> Dict[str, Any]:
        durable = _execution()
        if durable is not None:
            rows = rt["db"].query_all("SELECT id, status, created_at, completed_at FROM runs WHERE source != 'github_actions_cloud' ORDER BY created_at DESC LIMIT ?", (min(25, max(1, limit)),))
            rows += [{k: j[k] for k in ("id", "status", "created_at", "completed_at")} for j in durable.list()]
            return {"runs": sorted(rows, key=lambda j: j["created_at"], reverse=True)[:min(25, max(1, limit))]}
        rows = rt["db"].query_all(
            "SELECT id, status, created_at, completed_at FROM runs ORDER BY created_at DESC LIMIT ?",
            (min(25, max(1, limit)),))
        return {"runs": rows}

    def _durable_service():
        from lexagent.durable_service_tasks import DurableServiceTasks
        fs = rt.get("firestore_sync")
        if fs is None and require_durable_production():
            raise HTTPException(status_code=503, detail="Durable Firestore state required in production.")
        return DurableServiceTasks(fs, s) if fs is not None else None

    @app.get("/api/service/task-capabilities")
    def api_service_task_capabilities(_role: str = Depends(require_read_service)):
        from lexagent.durable_service_tasks import AUDIT_GOAL
        from lexagent.repair_candidate import REPAIR_GOAL
        return {"mock_default": s.execution_mode == "mock",
                "deterministic_cloud_audit_enabled": bool(rt.get("firestore_sync") is not None
                     and s.execution_mode in {"audit", "repair"} and s.real_dispatch_enabled and s.free_tier_only),
                "deterministic_repair_candidate_enabled": bool(rt.get("firestore_sync") is not None
                     and s.execution_mode == "repair" and s.real_dispatch_enabled and s.free_tier_only),
                "repair_candidate_instruction": REPAIR_GOAL,
                "read_only_audit_instruction": AUDIT_GOAL, "repository": s.target_repo,
                "repository_writes_enabled": False, "live_model_enabled_for_audit": False}

    @app.post("/api/service/tasks", status_code=201)
    def api_service_task_submit(body: ServiceTaskSubmitRequest, response: Response,
                                role: str = Depends(require_task_submit)) -> Dict[str, Any]:
        try:
            durable = _durable_service()
            out = (durable.submit(body.instruction, body.idempotency_key, role, rt["chief"].plan_instruction)
                   if durable is not None else _svc_tasks.submit_task(rt["db"], rt["chief"].plan_instruction,
                                         body.instruction, body.idempotency_key, role))
        except _svc_tasks.ServiceTaskError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)
        if not out.get("created", True):
            response.status_code = 200
        return out

    @app.get("/api/service/tasks/{task_id}")
    def api_service_task_get(task_id: str, role: str = Depends(require_task_read)) -> Dict[str, Any]:
        try:
            durable = _durable_service()
            if durable is not None:
                return durable.fetch(task_id)
            # Read scope never sees the full instruction text.
            return _svc_tasks.get_task(rt["db"], task_id,
                                       include_instruction=(role != "service:read"))
        except _svc_tasks.ServiceTaskError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    def _task_action(task_id: str, role: str, action: str, expected_hash: str = "",
                     approval_authorization: str = "") -> Dict[str, Any]:
        try:
            durable = _durable_service()
            if durable is not None:
                return (durable.approve(task_id, role, expected_hash, approval_authorization) if action == "approve"
                        else durable.action(task_id, action, role))
            if action == "approve":
                return _svc_tasks.approve_task(rt["db"], s, task_id, role,
                                               expected_content_hash=expected_hash,
                                               approval_authorization=approval_authorization)
            fn = {"reject": _svc_tasks.reject_task, "pause": _svc_tasks.pause_task,
                  "cancel": _svc_tasks.cancel_task}[action]
            return fn(rt["db"], task_id, role)
        except _svc_tasks.ServiceTaskError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.post("/api/service/tasks/{task_id}/approval-authorization")
    def api_service_task_mint(task_id: str, role: str = Depends(require_fresh_owner)) -> Dict[str, Any]:
        try:
            durable = _durable_service()
            return durable.mint(task_id, role) if durable is not None else _svc_tasks.mint_approval_authorization(rt["db"], task_id, role)
        except _svc_tasks.ServiceTaskError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    @app.post("/api/service/tasks/{task_id}/approve")
    def api_service_task_approve(task_id: str, body: Optional[ServiceTaskApproveRequest] = None,
                                 role: str = Depends(require_task_approve)) -> Dict[str, Any]:
        return _task_action(task_id, role, "approve",
                            expected_hash=(body.expected_content_hash if body else ""),
                            approval_authorization=(body.approval_authorization if body else ""))

    @app.post("/api/service/tasks/{task_id}/reject")
    def api_service_task_reject(task_id: str, role: str = Depends(require_emergency_operator)) -> Dict[str, Any]:
        return _task_action(task_id, role, "reject")

    @app.post("/api/service/tasks/{task_id}/pause")
    def api_service_task_pause(task_id: str, role: str = Depends(require_emergency_operator)) -> Dict[str, Any]:
        return _task_action(task_id, role, "pause")

    @app.post("/api/service/tasks/{task_id}/cancel")
    def api_service_task_cancel(task_id: str, role: str = Depends(require_emergency_operator)) -> Dict[str, Any]:
        return _task_action(task_id, role, "cancel")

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
            return FileResponse(FRONTEND_DIR / "manifest.webmanifest", media_type="application/manifest+json", headers={"Cache-Control": "no-cache, must-revalidate"})

        @app.get("/sw.js")
        def serve_sw():
            return FileResponse(FRONTEND_DIR / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache, must-revalidate"})

        @app.get("/icon.svg")
        def serve_icon():
            return FileResponse(FRONTEND_DIR / "icon.svg", media_type="image/svg+xml")

        @app.get("/")
        def serve_index():
            return FileResponse(FRONTEND_DIR / "index.html", media_type="text/html; charset=utf-8", headers={"Cache-Control": "no-cache"})

    install_openhands_routes(app, rt["chief"], require_owner)
    from lexagent.legal_engine_api import install_legal_engine_routes
    install_legal_engine_routes(app, rt, s, require_owner, require_owner_read)
    return app


app = create_app()
