# LexAgent AI — Persistent Development Register

**Last Updated**: 2026-12-27 (UTC) · **Operating Budget**: ₹0 (`LEXAGENT_FREE_TIER_ONLY=true`)

## 1. Alternative 1 Live Cloud Execution Architecture (Verified)

- **Zero Secrets on Cloud Run**: `GEMINI_API_KEY` and GitHub PATs are **never** stored on Starter Tier Cloud Run.
- **GitHub Actions Encrypted Secrets Worker**: `.github/workflows/chief-cloud-agent.yml` runs on-demand (`workflow_dispatch`, receiving **only** `run_id` + `mode` — zero prompt text in workflow inputs) and via a `0 */2 * * *` fallback poller (max 360 mins/mo = 18% of 2,000 free private-repo minutes).
- **Direct iPhone Dispatch + Firestore Queue**: The existing Chief chat on https://lexagent-ai-626961294297.asia-southeast1.run.app (`lexagent-ai-00005-8mz`) queues runs into `lexagent-ai-db` (`queued_cloud`). Optional fine-grained `Actions:write` PAT (stored solely in iPhone `sessionStorage`) launches workflows instantly via CSP-allowed `https://api.github.com`.
- **Live Controls & Recovery**: Per-agent heartbeat streaming (`POST /api/cloud/runs/{id}/progress`), `cancel_requested` handling, `POST /api/cloud/runs/{id}/resume` checkpoint skipping, expired-lease recovery (>15m), bounded retries, and `429` `Retry-After` fallback across `gemini-4-hydrogen` → `gemini-3.8-flash` → `gemini-3.5-flash-lite`.
- **Defense-in-Depth PII Guard**: `detect_confidential_data()` blocks Aadhaar, PAN, Indian mobiles, personal emails, embedded secrets, `vakalatnama`, and `[confidential]` markers **both** before queueing and inside `ModelRouter.complete()`.

## 2. Mandatory Real-World Acceptance Tests (Evidence-Backed)

| Test | Status | Actual Execution Evidence | Notes / Limitations |
|---|---|---|---|
| **Test A — Autonomous Development** | **Partial (local SSRF branch passed; CLPA push blocked by GitHub App scope)** | Commit `838ba27` on `feat/lexagent-ssrf-hostname-hardening` (`bun test`: 5 pass, 0 fail). Cloud worker supports optional read-only `_clpa_target` checkout via `CLPA_REPO_READ_TOKEN`. | `git push --dry-run` on CLPA still returns **HTTP 403 Permission denied** pending Antigravity for GitHub App write permission. |
| **Test B — Legal Research** | **PASS (Verified & persisted in Firestore; held unpublished)** | Downloaded `https://api.sci.gov.in/supremecourt/2022/37889/37889_2022_5_2_67463_Judgement_15-Jan-2026.pdf` (22 pp., SHA-256 `d2c48261b4cce745...`). Verified **Satender Kumar Antil v. CBI**, **2026 INSC 115**, **2026-01-15**, Bench: **Justices M. M. Sundresh & N. Kotiswar Singh**. Confirmed intact in `lexagent-ai-db` on rev `00005-8mz`. | Held at `verified`; `SAMPLE` record preserved (`is_sample: true`). |
| **Test C — Cloud Execution (All 21 Agents)** | **PASS (Cloud tool-grounded pipeline verified; live LLM awaits `GEMINI_API_KEY` secret)** | GitHub Actions run **`52113337206`** (`chief-cloud-agent.yml`, `workflow_dispatch`) claimed `cloud_27193e47082a`, executed **21/21 agents in 33s**, streamed every agent step, tool call, checkpoint, and audit event into `lexagent-ai-db` (`completed`, **0 failed**, honestly labeled `0 live LLM, 21 deterministic-only`). Prior ingest run `52080154778` (`daily-health-security.yml`) also succeeded. | Add `GEMINI_API_KEY` encrypted secret on `ishadarinag3-png/lexagent-ai` to switch those exact 21 cloud executions from `deterministic_only` to `live_llm` + live `/v1beta/models` discovery. |
| **Test D — Error Recovery, Quotas & PII** | **PASS** | **33/33 `pytest` passed** (`tests/test_cloud_worker.py` covers PII guard, strict free-tier allowlist discovery, daily request/token caps, cancel/resume checkpoint skip, expired lease recovery, and 21-agent mock LLM sweep). Live Cloud Run check: Aadhaar prompt → **`400 blocked_pii`**. | Unverified/paid models (`gemini-4-neon`, etc.) blocked automatically under `FREE_TIER_ONLY=true`. |
| **Test E — Security** | **PASS** | `firestore.rules` audited **5/5** (`ea4b44f8-9473-4bc5-b027-b3875c33e57f`). Live unauth checks → **`401`** (`/api/chief/cloud/dispatch`, `/api/overview`, `/api/telegram/webhook`). **318-event SHA-256 audit chain intact** (`47e26594e6c9...`). CSP updated to `connect-src 'self' https://api.github.com`. | Zero new secrets on Cloud Run; all 8 existing env var names preserved. |
| **Test F — Mobile Control & Durability** | **PASS** | Deployed `lexagent-ai-00005-8mz` at `https://lexagent-ai-626961294297.asia-southeast1.run.app`. `mem_136d853e9ece`, `2026 INSC 115`, and `SAMPLE` survived rollout. `390×844` iPhone QA passed: HTTP `200`, `"Sign In"` pill (zero `Preview` flash), zero horizontal overflow, zero console errors, both `"Owner Authentication"` and `"GitHub Instant Dispatch (Optional)"` cards rendered cleanly. | SW bumped to `lexagent-pwa-v5`. |

## 3. Remaining Owner Actions (Zero-Exposure Setup)

1. **Enable Live Gemini Reasoning (Free Tier — ₹0)**: Add **`GEMINI_API_KEY`** from https://aistudio.google.com/app/api-keys as an encrypted repository secret at https://github.com/ishadarinag3-png/lexagent-ai/settings/secrets/actions (never paste in chat!). Optionally also save it in the credential card to run direct model discovery/testing from this VM.
2. **Optional Instant iPhone Dispatch (Skip 2-Hour Wait)**: Create a fine-grained GitHub PAT scoped **only** to `ishadarinag3-png/lexagent-ai` with **Actions: Read and write**, store it in iPhone Passwords, and enter it under **Settings → GitHub Instant Dispatch (Optional)** inside the app.
3. **Optional CLPA Cloud Read Access / Draft PR**:
   - Add optional read-only secret **`CLPA_REPO_READ_TOKEN`** on `lexagent-ai` so cloud workers can audit CLPA source files directly.
   - Grant **Antigravity for GitHub** write access to `Crimimal-law-version-4-consolidateion-to-phases` at https://github.com/apps/antigravity-for-github/installations/new to push SSRF fix commit `838ba27` as a draft PR.
4. **Optional Custom URL**: Reply whether to map **`lexagent-clpa.cloud.run`** or **`lexagent-desk.cloud.run`**.
5. **Optional Telegram Bot**: Create via `@BotFather` and configure `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID`, `TELEGRAM_WEBHOOK_SECRET`.

## 4. Verified Quotas & Operating Cost

- **API & Cloud Spend**: **₹0.00** (no billing upgrades, no paid models).
- **GitHub Actions Free Private Quota**: `3 / 1,500` safe monthly cap minutes used (`1,497` remaining before auto-stop; 500-min safety buffer below 2,000 free mins).
- **Gemini Free-Tier Guard**: `0 / 250` daily requests, `0 / 200,000` daily tokens (`free_tier_only: true`).
