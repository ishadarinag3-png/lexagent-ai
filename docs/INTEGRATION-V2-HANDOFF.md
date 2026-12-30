# LexAgent AI V2 — Frontend Handoff & Integration Guide

**Prepared for**: Antigravity, Codex, Muse, and Sole Owner (`babbushergill73@gmail.com`)  
**Target production repo**: `ishadarinag3-png/lexagent-ai` (Python FastAPI + SQLite/Firestore)  
**Website management target**: `ishadarinag3-png/crimimal-law-updation-v5-antigravity` (default branch `commercial-launch`)  
**Operating ceiling**: Strict ₹0 (`LEXAGENT_FREE_TIER_ONLY=true`)

---

## 1. Honest Container & Repository Audit

1. **No `.git` directory is present in this AI Studio container** (`git status` / `git log` fail with `not a git repository`).
2. **Prior session limitation (Turn 1)**: During initial import, the automatic migration step removed `lexagent/`, `tests/`, `scripts/`, `serve.py`, `requirements.txt`, `requirements-cloud.txt`, and `pyproject.toml` and replaced the preview runtime with `server.js` + `lib/{security,data,store}.js` (in-memory adapter on port 3000).
3. **Why those Python files cannot be restored here**: Without `.git` history or remote GitHub write access inside this container, the deleted Python backend files cannot be reconstructed faithfully or pushed to a GitHub branch from this session.
4. **Source of truth**: The **original connected GitHub repository (`ishadarinag3-png/lexagent-ai`) remains the authoritative backend**. All V2 frontend work was engineered as a **pure drop-in replacement for `frontend/`** that consumes the exact Python FastAPI API contract with zero Python rewrites required.

---

## 2. What Was Delivered in `frontend/` (V2.0.0)

| File | Purpose |
|---|---|
| `frontend/index.html` | 5-tab mobile-first semantic shell (`HOME`, `LIVE`, `AGENTS`, `APPROVALS`, `SETTINGS`), externalized bootstrap script, dialogs (`#agent-dialog`, `#stop-dialog`, `#ios-guide-dialog`), offline/update/mode banners. |
| `frontend/styles.css` | Roman LegalTech design system (`#782C3C` Burgundy, `#F8F4EA` Ivory, `#EFE0C9` Parchment, `#17263D` Navy, `#D6B477` Gold, `#241B20` Ink), Classical Light / Imperial Dark / Focused Reading themes, 6-color status system paired with glyphs + text, `prefers-reduced-motion`. |
| `frontend/theme-init.js` | Externalized theme bootstrap so FastAPI CSP can drop `'unsafe-inline'` from `script-src`. |
| `frontend/i18n.js` | Complete English (`en`), Punjabi Gurmukhi (`pa`), and Hindi Devanagari (`hi`) dictionaries preserving legal/technical terms. |
| `frontend/api.js` | Isolated ES module adapter matching exact Python FastAPI `/api/*` endpoints, HttpOnly cookie (`credentials: 'same-origin'`), automatic `X-CSRF-Token`, `detectRuntimeVersion()`, and `clientSidePiiCheck()`. |
| `frontend/activity.js` | Grounded `normalizeAgentStatus()`, `computeMissionProgress()` (never fabricates percentages when no recorded tasks exist), and multilingual `answerActivityQuestion()`. |
| `frontend/visuals.js` | Pure theme-aware SVG/HTML renderers: Mode A (`renderAgentNetwork` with directional arrowheads and genuine animated transfer packets only when recorded messages exist), Mode B (`renderVirtualOffice` with per-wing stats and real message count badges), Mode C (`renderMissionWorkflow` with active DAG + arrowed 10-stage Legal Research Pipeline + 11-stage Website Engineering Pipeline + repo evidence bar). |
| `frontend/app.js` | Full ES module controller: 5-tab routing, Chief chat with persisted mission history hydration & approval reminders, Web Speech voice input, metadata-only attachment warning, Pause/Resume/Cancel/Emergency Stop, 10 One-Touch actions, full 14-field agent inspection sheet, visual timeline rail with status dots/mission IDs & filters, visibility-aware polling, Owner approvals, repo explorer (`#repo-details`), official court probes & `SAMPLE` separation, trusted-device management, visual ₹0 resource meters, PWA update/install flow, and `sessionStorage`-only optional GitHub PAT. |
| `frontend/manifest.webmanifest` | Complete installable PWA manifest referencing `/static/*.png` (`any` and `maskable` icons separated). |
| `frontend/sw.js` | V2.0.0 service worker precaching all ES modules + PNG icons with `ignoreSearch: true` offline matching for `?v=2.0.0` URLs, never caching `/api/*` or `version.json`, supporting `SKIP_WAITING` and `GET_VERSION`. |
| `frontend/version.json` | Runtime version metadata used for automatic Home Screen update detection. |
| `frontend/apple-touch-icon.png` (180×180), `pwa-192x192.png`, `pwa-512x512.png`, `pwa-maskable-512x512.png` | Exact-dimension PNG Home Screen icons served under `/static/`. |

---

## 3. Exact Python FastAPI API Contract Consumed

All endpoints match the existing `lexagent/api.py` routes (no backend changes required):

- **Health & Auth**: `GET /api/health`, `GET /api/auth/session`, `POST /api/auth/login`, `POST /api/auth/logout`, `POST /api/auth/rotate`, `GET /api/auth/sessions`, `POST /api/auth/sessions/{id}/revoke`, `POST /api/auth/logout-all`
- **Core & Agents**: `GET /api/overview`, `GET /api/agents`, `POST /api/agents/{id}/toggle`
- **Chief & Control**: `POST /api/chief/ask`, `POST /api/chief/run-all`, `POST /api/chief/runs/{id}/resume`, `POST /api/chief/cloud/dispatch`, `GET /api/cloud/runs`, `POST /api/cloud/runs/{id}/cancel`, `POST /api/cloud/runs/{id}/resume`, `POST /api/control`
- **Monitoring & Review**: `GET /api/tasks`, `GET /api/events`, `GET /api/approvals`, `POST /api/approvals/{id}/decide`, `GET /api/memory`, `GET /api/register`
- **Repository & Security**: `GET /api/repo/tree`, `GET /api/repo/file`, `GET /api/repo/diff`, `POST /api/repo/security-scan`
- **Official Courts & Judgments**: `GET /api/judgments/sources`, `POST /api/judgments/sources/{code}/probe`, `GET /api/judgments`, `POST /api/judgments/fetch`, `POST /api/judgments/{id}/transition`
- **Ops & System**: `GET /api/schedules`, `POST /api/schedules/{id}/run`, `GET /api/integrations`, `POST /api/integrations/check`, `GET /api/models`, `GET /api/system/persistence-status`

Note: `server.js` (the temporary AI Studio preview adapter) adds `preview_adapter: true` on `/api/health` and `/api/auth/session`. When `frontend/` runs against the real Python FastAPI server, that field is absent/false and the preview adapter banner stays hidden automatically.

---

## 4. Drop-In Integration Steps (For Antigravity / Codex)

1. Create an isolated branch in `ishadarinag3-png/lexagent-ai` (never push directly to `main`):
   ```bash
   git checkout -b feat/v2-visual-command-centre
   ```
2. Copy **only** the `frontend/` directory from this workspace into the repo's `frontend/` directory.
   - **Do NOT copy** `server.js`, `lib/`, `package.json`, or `package-lock.json` into the Python repo.
3. Optional CSP hardening in `lexagent/api.py`: Because `frontend/theme-init.js` removes the inline bootstrap script, `script-src 'self'` now works without `'unsafe-inline'`.
4. Verify `frontend/manifest.webmanifest` and `/static/*.png` serve with correct MIME types (`application/manifest+json`, `image/png`, `application/javascript`).
5. Run the existing Python test suite and audit before opening a Draft PR for Owner review:
   ```bash
   .venv/bin/pytest -v
   .venv/bin/python -m lexagent.cli verify-audit
   ```

---

## 5. Preserved Security & Domain Invariants

- **Zero raw tokens in `localStorage`**: Only UI preferences (`lex_lang`, `lex_color_scheme`, `lex_reading`, `lex_last_view`). Optional GitHub dispatch PAT lives strictly in `sessionStorage`.
- **No fabricated data**: Zero random timers, fake percentages, fake citations, or simulated agent events.
- **Strict `SAMPLE` separation**: Preserved fictional `is_sample` study records are visibly separated from authenticated non-sample judgments.
- **Strict ₹0 guard**: Free-tier budgets surfaced transparently; no paid APIs or billing enabled.
- **Untouched repository configs**: `firestore.rules`, `AGENTS.md`, `Dockerfile`, `Procfile`, `render.yaml`, `.github/`, and existing `docs/` remain preserved.

---

## 6. Known Blockers / Remaining Work Outside This Container

1. Merging `frontend/` into an isolated branch on GitHub (`ishadarinag3-png/lexagent-ai`) requires pushing from a local clone or GitHub-authenticated agent environment (no `.git` exists here).
2. Python FastAPI tests (`pytest -v` and `verify-audit`) could not run inside this Node-only container and must be executed by Antigravity/Codex when integrating `frontend/` into the Python repo.
3. PDF extraction (`/api/judgments/fetch`) and judgment verification (`/api/judgments/{id}/verify`) remain Python-only (`pypdf`) and return `501` in the temporary preview adapter.
4. Keep the 5 SCI judgments from 18 Dec 2026 (`2026 INSC 1404/1407/1408/1409/1416`) at `pending_verification` until verified against official PDFs per `docs/RESUME-VERIFICATION-2026-12-27.md`.
