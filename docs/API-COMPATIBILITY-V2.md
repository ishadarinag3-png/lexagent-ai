# LexAgent AI V2 — Backend API Compatibility & Schema Reference

This document specifies **every** HTTP endpoint consumed by `frontend/api.js` (V2.0.0) so Antigravity and Codex can verify exact contract compatibility against the authoritative Python FastAPI backend (`ishadarinag3-png/lexagent-ai`, `lexagent/api.py`).

> **Important compatibility notice**: The V2 frontend was built and tested in AI Studio against a temporary in-memory preview adapter (`server.js`), **not** against the live Python FastAPI backend. Do **not** claim production compatibility until every endpoint below is independently verified against `lexagent/api.py` and the Python test suite (`.venv/bin/pytest -v` and `.venv/bin/python -m lexagent.cli verify-audit`).

---

## Global Request & Security Conventions

- **Credentials**: All fetches use `credentials: 'same-origin'` and `cache: 'no-store'`.
- **CSRF Protection**: On mutating methods (`POST`, `PUT`, `PATCH`, `DELETE`), `frontend/api.js` reads the `lex_csrf` cookie (or in-memory token returned by login/session/rotate) and attaches header `X-CSRF-Token`.
- **Zero raw tokens in `localStorage`**: Owner Bearer tokens are submitted once to `POST /api/auth/login` and exchanged for an `HttpOnly`, `SameSite`, `Secure` session cookie.
- **Error Envelope**: Non-2xx responses read `detail` (FastAPI standard string) or `error` (string), falling back to `HTTP <status>`.
- **Expected Optional Flags**: `preview_adapter: true` (emitted only by the temporary AI Studio Node preview adapter). Absent/false on Python FastAPI hides the preview adapter notice automatically.

---

## 1. Health & Authentication

### `GET /api/health`
- **Auth**: Public
- **Response `200`**:
  ```json
  {
    "ok": true,
    "name": "LexAgent AI",
    "version": "string",
    "mode": "running | paused | emergency_stop",
    "preview_enabled": true,
    "free_tier_only": true,
    "preview_adapter": false
  }
  ```

### `GET /api/auth/session`
- **Auth**: Public (checks cookie/bearer)
- **Response `200`**:
  ```json
  {
    "authenticated": true,
    "role": "owner | preview | anonymous",
    "auth_method": "cookie | bearer | none",
    "owner_token_configured": true,
    "preview_enabled": true,
    "preview_mode": false,
    "preview_adapter": false,
    "csrf_token": "string",
    "session": {
      "id": "string",
      "device_label": "string",
      "status": "active | revoked",
      "current": true,
      "created_at": "ISO-8601",
      "expires_at": "ISO-8601"
    }
  }
  ```

### `POST /api/auth/login`
- **Auth**: Public (rate-limited server-side)
- **Request Body**:
  ```json
  {
    "token": "string (Owner Bearer Token)",
    "remember_device": true,
    "device_label": "string (<= 60 chars)"
  }
  ```
- **Response `200`** (plus `Set-Cookie: lex_session` HttpOnly + `lex_csrf`):
  ```json
  {
    "ok": true,
    "role": "owner",
    "auth_method": "cookie",
    "csrf_token": "string",
    "session": { "id": "string", "device_label": "string", "status": "active", "created_at": "ISO-8601", "expires_at": "ISO-8601" }
  }
  ```

### `POST /api/auth/logout`
- **Auth**: Cookie + CSRF (or bearer)
- **Response `200`**: `{ "ok": true, "logged_out": true }`

### `POST /api/auth/rotate`
- **Auth**: Owner cookie + CSRF
- **Response `200`**: `{ "ok": true, "csrf_token": "string", "session": { ... } }`

### `GET /api/auth/sessions`
- **Auth**: Owner
- **Response `200`**: `{ "sessions": [ { "id": "string", "device_label": "string", "status": "active | revoked", "current": true, "created_at": "ISO-8601", "expires_at": "ISO-8601" } ] }`

### `POST /api/auth/sessions/{sessionId}/revoke`
- **Auth**: Owner + CSRF
- **Response `200`**: `{ "ok": true, "revoked_session_id": "string", "revoked_current": false }`

### `POST /api/auth/logout-all`
- **Auth**: Owner + CSRF
- **Response `200`**: `{ "ok": true, "revoked_count": 1 }`

---

## 2. Core Overview & 21-Agent Registry

### `GET /api/overview`
- **Auth**: Read access (sanitized in `preview`, full in `owner`)
- **Response `200`**:
  ```json
  {
    "role": "owner | preview",
    "target_repo": "ishadarinag3-png/crimimal-law-updation-v5-antigravity",
    "summary": {
      "control_mode": { "mode": "running | paused | emergency_stop", "reason": "string" },
      "audit_chain": { "ok": true, "checked": 0 },
      "pending_approvals": 0,
      "usage": {
        "tokens_used": 0,
        "token_cap": 200000,
        "requests_used": 0,
        "request_cap": 250
      }
    },
    "recent_runs": [
      {
        "id": "string",
        "goal": "string",
        "source": "pwa | github_actions_cloud | schedule",
        "status": "queued_cloud | running | running_cloud | paused | completed | failed | cancelled",
        "summary": "string",
        "selected_agents_json": "string (JSON array)",
        "created_at": "ISO-8601",
        "completed_at": "ISO-8601 | null"
      }
    ],
    "models": { "providers": [ { "id": "string", "name": "string", "tier": "free | local_free | paid_blocked | unverified", "status": "string", "notes": "string" } ], "usage": {} }
  }
  ```

### `GET /api/agents`
- **Auth**: Read access (omits `system_prompt`, `allowed_tools`, etc. in `preview`)
- **Optional Query**: `?department=<deptName>`
- **Response `200`**:
  ```json
  {
    "departments": ["Executive Management", "Software Engineering", "Legal Research", "Infrastructure and Security", "Independent Oversight"],
    "count": 21,
    "agents": [
      {
        "id": "chief-supervisor",
        "number": 1,
        "name": "Chief Supervisory Agent",
        "department": "Executive Management",
        "role": "string",
        "allowed_tools": ["string"],
        "runtime": {
          "enabled": true,
          "runs_completed": 0,
          "runs_failed": 0,
          "last_run_at": "ISO-8601 | null",
          "last_status": "idle | running | completed | failed | paused",
          "avg_latency_ms": 0.0
        }
      }
    ]
  }
  ```

### `POST /api/agents/{agentId}/toggle`
- **Auth**: Owner + CSRF
- **Request Body**: `{ "enabled": true }`
- **Response `200`**: `{ "ok": true, "agent_id": "string", "enabled": true }`

---

## 3. Chief Agent Commands, Cloud Runs & Emergency Control

### `POST /api/chief/ask`
- **Auth**: Owner + CSRF
- **Request Body**: `{ "instruction": "string (3..2000 chars)" }`
- **Response `200`**: `{ "ok": true, "run_id": "string", "status": "string", "summary": "string", "reply": "string" }`

### `POST /api/chief/run-all`
- **Auth**: Owner + CSRF
- **Response `200`**: `{ "ok": true, "run_id": "string", "status": "string", "summary": "string" }`

### `POST /api/chief/runs/{runId}/resume`
- **Auth**: Owner + CSRF
- **Response `200`**: `{ "ok": true, "run_id": "string", "status": "string", "completed": 0 }`

### `POST /api/chief/cloud/dispatch`
- **Auth**: Owner + CSRF
- **Request Body**: `{ "instruction": "string", "mode": "queued | discover_models | test_all_21" }`
- **Response `200`**: `{ "ok": true, "run_id": "string", "status": "queued_cloud", "mode": "string", "selected_agents": ["string"], "dispatch_target": {}, "budget": {} }`

### `GET /api/cloud/runs?limit=16`
- **Auth**: Owner
- **Response `200`**: `{ "runs": [ ... ], "budget": { "gemini": {}, "actions": { "minutes_used": 0, "minutes_cap": 1500 } } }`

### `POST /api/cloud/runs/{runId}/cancel`
- **Auth**: Owner + CSRF
- **Response `200`**: `{ "ok": true, "run_id": "string", "status": "cancelled", "cancel_requested": true }`

### `POST /api/cloud/runs/{runId}/resume`
- **Auth**: Owner + CSRF
- **Response `200`**: `{ "ok": true, "run_id": "string", "status": "queued_cloud", "completed_keys": ["string"], "dispatch_target": {} }`

### `POST /api/control`
- **Auth**: Owner + CSRF (fresh session required to resume)
- **Request Body**: `{ "mode": "running | paused | emergency_stop", "reason": "string (<= 300 chars)" }`
- **Response `200`**: `{ "mode": "string", "reason": "string", "updated_by": "string", "updated_at": "ISO-8601" }`

---

## 4. Activity Timeline, Approvals, Memory & Development Register

### `GET /api/tasks?limit=100`
- **Auth**: Owner
- **Response `200`**:
  ```json
  {
    "tasks": [
      {
        "id": "string",
        "parent_id": "string (mission/run ID)",
        "assigned_agent": "string",
        "title": "string",
        "status": "pending | queued | running | completed | failed | blocked | paused",
        "started_at": "ISO-8601 | null",
        "completed_at": "ISO-8601 | null",
        "attempts": 0,
        "output_summary": "string | null",
        "artifacts": ["string"],
        "error_message": "string | null"
      }
    ],
    "messages": [
      {
        "from_agent": "string",
        "to_agent": "string",
        "content": "string",
        "created_at": "ISO-8601"
      }
    ]
  }
  ```

### `GET /api/events?limit=120`
- **Auth**: Owner
- **Response `200`**:
  ```json
  {
    "events": [
      {
        "actor": "string",
        "event_type": "string",
        "summary": "string",
        "run_id": "string | null",
        "created_at": "ISO-8601"
      }
    ],
    "chain": { "ok": true, "checked": 0 }
  }
  ```

### `GET /api/approvals`
- **Auth**: Owner
- **Response `200`**:
  ```json
  {
    "approvals": [
      {
        "id": "string",
        "title": "string",
        "summary": "string",
        "status": "pending | approved | rejected",
        "requested_by": "string",
        "risk_level": "string",
        "decided_by": "string | null",
        "created_at": "ISO-8601"
      }
    ]
  }
  ```

### `POST /api/approvals/{approvalId}/decide`
- **Auth**: Owner + CSRF (fresh session required for `approved`)
- **Request Body**: `{ "decision": "approved | rejected", "note": "string" }`
- **Response `200`**: `{ "ok": true, "approval": { ... } }`

### `GET /api/memory?q=<query>`
- **Auth**: Owner
- **Response `200`**: `{ "entries": [ { "id": "string", "namespace": "string", "mem_key": "string", "version": 1, "content": "string", "created_at": "ISO-8601" } ] }`

### `GET /api/register`
- **Auth**: Owner
- **Response `200`**: `{ "items": [ { "id": "string", "title": "string", "status": "string", "owner": "string", "category": "string" } ], "usage": {} }`

---

## 5. Repository Explorer & Security Scan

### `GET /api/repo/tree?path=<relPath>`
- **Auth**: Owner
- **Response `200`**: `{ "ok": true, "path": "string", "entries": [ { "name": "string", "path": "string", "type": "dir | file", "size": 0 } ] }`

### `GET /api/repo/file?path=<relPath>`
- **Auth**: Owner
- **Response `200`**: `{ "ok": true, "path": "string", "content": "string (secret-redacted)" }`

### `GET /api/repo/diff`
- **Auth**: Owner
- **Response `200`**: `{ "diff": { "ok": true, "diff": "string" }, "github": { "ok": false, "prs": [ { "number": 0, "title": "string", "state": "open" } ] } }`

### `POST /api/repo/security-scan`
- **Auth**: Owner + CSRF
- **Response `200`**: `{ "ok": true, "files_scanned": 0, "findings_count": 0, "counts_by_severity": { "critical": 0, "high": 0, "medium": 0, "low": 0 } }`

---

## 6. Official Court Sources & Judgments

### `GET /api/judgments/sources`
- **Auth**: Read access
- **Response `200`**: `{ "sources": [ { "code": "SCI", "name": "Supreme Court of India", "portal_url": "https://www.sci.gov.in/", "priority": 1, "notes": "string" } ] }`

### `POST /api/judgments/sources/{code}/probe`
- **Auth**: Owner + CSRF
- **Response `200`**: `{ "code": "SCI", "reachable": true, "tls_verified": true, "status_code": 200, "error": "optional string" }`

### `GET /api/judgments?q=<query>&include_unverified=<bool>`
- **Auth**: Read access
- **Response `200`**:
  ```json
  {
    "mode": "list | in_memory_search | fts5",
    "judgments": [
      {
        "id": "string",
        "case_title": "string",
        "citation": "string",
        "court_name": "string",
        "decision_date": "YYYY-MM-DD",
        "statutes": ["string"],
        "summary": "string",
        "is_sample": false,
        "lifecycle_status": "pending_verification | verified | approved_for_publication | published | rejected"
      }
    ]
  }
  ```

### `POST /api/judgments/fetch`
- **Auth**: Owner + CSRF
- **Request Body**: `{ "pdf_url": "https://api.sci.gov.in/...", "court_code": "SCI" }`
- **Response `200` (Python FastAPI)**: `{ "ok": true, "sha256": "string", "judgment_id": "string" }` *(Returns `501` on AI Studio preview adapter.)*

### `POST /api/judgments/{judgmentId}/transition`
- **Auth**: Owner + CSRF (fresh session required for `approved_for_publication` / `published`)
- **Request Body**: `{ "new_status": "pending_verification | verified | approved_for_publication | published | rejected" }`
- **Response `200`**: `{ "ok": true, "judgment": { ... } }`

---

## 7. Schedules, Integrations, Models & Persistence

### `GET /api/schedules`
- **Auth**: Owner
- **Response `200`**: `{ "schedules": [ { "id": "string", "name": "string", "cron_expr": "string", "last_status": "string", "last_run_at": "ISO-8601 | null" } ] }`

### `POST /api/schedules/{scheduleId}/run`
- **Auth**: Owner + CSRF
- **Response `200`**: `{ "schedule_id": "string", "status": "ok | skipped", "summary": "string" }`

### `GET /api/integrations`
- **Auth**: Owner
- **Response `200`**: `{ "integrations": [ { "id": "string", "name": "string", "status": "string", "detail": "string" } ] }`

### `POST /api/integrations/check`
- **Auth**: Owner + CSRF
- **Response `200`**: `{ "integrations": [ ... ] }`

### `GET /api/models`
- **Auth**: Owner
- **Response `200`**: `{ "providers": [ ... ], "usage": { ... }, "cloud_budget": { "gemini": {}, "actions": { "minutes_used": 0, "minutes_cap": 1500 }, "free_tier_only": true } }`

### `GET /api/system/persistence-status`
- **Auth**: Owner
- **Response `200`**: `{ "sqlite_path": "string | null", "firestore_enabled": false, "survives_cloud_run_restart": false, "mode": "string" }`
