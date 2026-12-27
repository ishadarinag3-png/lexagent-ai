# LexAgent AI — Persistent Development Register

**Last Updated**: 2026-12-27 (UTC) · **Operating Budget**: ₹0 (`LEXAGENT_FREE_TIER_ONLY=true`)

## 1. Mandatory Real-World Acceptance Tests (Evidence-Backed)

| Test | Status | Actual Execution Evidence | Notes / Limitations |
|---|---|---|---|
| **Test A — Autonomous Development** | **Partial (local branch & tests passed; PR push blocked by GitHub App scope)** | Real SSRF edge-case bug reproduced in `lib/phase08/daily-judgments-adapters.ts` (`localhost.`, `metadata.google.internal.`, `fc01::1`, `fe90::1` returned `false`). Fixed in isolated worktree branch `feat/lexagent-ssrf-hostname-hardening` (`838ba27`) with regression tests. `bun test tests/unit/phase08-daily-judgments.test.ts` → **5 pass, 0 fail (exit 0)**. | Remote `git push` still returns **HTTP 403** (`Permission to ishadarinag3-png/Crimimal-law-version-4-consolidateion-to-phases.git denied`) pending Antigravity for GitHub App write permission. Full `tests/unit` needs `node_modules` (`zod`). |
| **Test B — Legal Research** | **PASS (Verified & persisted in Firestore; awaiting Owner publication approval)** | Downloaded real Supreme Court PDF `https://api.sci.gov.in/supremecourt/2022/37889/37889_2022_5_2_67463_Judgement_15-Jan-2026.pdf` (22 pp., 509,782 bytes, TLS verified). SHA-256: `d2c48261b4cce745b227b349b58a82df4b9a7530563a95d28bd90c5da3bc9a25`. Manually verified from PDF pages 1 & 22: **Satender Kumar Antil v. Central Bureau of Investigation and Anr.**, **2026 INSC 115**, `MA No. 2034 of 2022 in MA No. 1849 of 2021 in SLP (Crl.) No. 5191 of 2021` (with `MA No. 2035 of 2022`), Bench: **Justice M. M. Sundresh; Justice Nongmeikapam Kotiswar Singh**, Decision Date: **January 15, 2026**. Topic: Section 35(3)/(6) BNSS, 2023 mandatory notice safeguards. Confirmed live in deployed `lexagent-ai-db` via `GET /api/judgments`. | Held at `verified` — NOT published until explicit Owner approval. Educational `SAMPLE` record preserved (`is_sample: true`). |
| **Test C — Autonomous Operation** | **PASS (Cloud `workflow_dispatch` → Live Firestore Ingest verified; awaiting first scheduled cron tick)** | Private repo: `https://github.com/ishadarinag3-png/lexagent-ai`. Configured `LEXAGENT_APP_URL` variable & `LEXAGENT_OWNER_TOKEN` secret. Verified runs: CI `52077512662` & `52077688878` (`success`), Daily Official Court Discovery `52077544997` (`success`), Daily Health/Integrity/Security `52077547457` (`success`), and **Live Ingest Run `52080154778`** (`success` in 20s) which POSTed directly to `/api/schedules/ingest` and updated `sched-daily-health-security` (`2026-12-27T08:16:47.597499+00:00`) + `shared/cron` memory `mem_795945f752f9` in `lexagent-ai-db`. | Added matching sync step to `weekly-audit-report.yml`. First unattended *cron-triggered* firing occurs at `03:00`/`04:00 UTC` daily (`05:00 UTC` Mon). |
| **Test D — Error Recovery** | **PASS** | `pytest tests/test_queue_and_recovery.py tests/test_model_router.py` (**28/28 full suite passed**): expired-lease recovery, checkpoint retention, bounded retry, A2A reassignment, HTTP 429 fallback across `gemini-4-hydrogen` → `gemini-3.8-flash` → `gemini-3.5-flash-lite` → `openai-compat`, and Starter Tier `pysqlite3-binary` FTS5 fallback (`serve.py`). Paid-only `gemini-4-neon` and `deepseek` blocked under `FREE_TIER_ONLY=true`. | Live LLM reasoning across 21 agents blocked until `GEMINI_API_KEY` is supplied. |
| **Test E — Security** | **PASS** | `firestore.rules` authored by `firestore-rules-author`, audited **score 5/5** by `firebase-rules-auditor`, and released to `cloud.firestore/lexagent-ai-db` (ruleset `ea4b44f8-9473-4bc5-b027-b3875c33e57f`). Live HTTPS checks verified: `GET /api/overview` unauth → **`401`**, `POST /api/chief/ask` unauth → **`401`**, `POST /api/telegram/webhook` (no secret configured) → **`401`**, `preview_enabled: false`. XSS escaped in `frontend/app.js`; SW bumped to `v4`. SHA-256 audit hash chain intact (`178` events). | Strictly isolated from CLPA database `ai-studio-c194453a-9f2e-4abf-80c2-d86a48ee2b34` (`FirestoreSync.from_settings` guard). |
| **Test F — Mobile Control & Cloud Run Durability** | **PASS (Deployed HTTPS live + container restart survival proven!)** | Live URL: `https://lexagent-ai-626961294297.asia-southeast1.run.app` (revision `lexagent-ai-00004-l2q`, `Ready: True`, Starter Tier `--max=1 --no-cpu-boost`). Batch-seeded 340 rows in 2.91s (`documents:commit`). Wrote `mem_136d853e9ece` (`cloud_run_restart_probe_001`) on rev `00003-wfz`, forced container replacement to `00004-l2q` (empty `/tmp/lexagent_data`), confirmed `mem_136d853e9ece`, `2026 INSC 115`, sample record, and 178-event chain hydrated intact. Verified at `390×844` iPhone viewport: HTTP 200, Roman palette, zero horizontal overflow, zero console errors, smooth redirect to Settings / Owner Authentication, EN/PA/HI switching verified. | Minor cosmetic polish: static HTML briefly flashes `Preview` badge before async auth check redirects to Settings / Owner Authentication. |

## 2. Deployed Infrastructure (Billing-Free Starter Tier)

- **Project**: `intelligent-cosine-kghtt` (effective tag `google/system:managedBy/GCP-SaaS` — confirmed billing-free Starter Tier; canonical region `asia-southeast1`).
- **Cloud Run Service**: `lexagent-ai` (`lexagent-ai-00004-l2q`), URL `https://lexagent-ai-626961294297.asia-southeast1.run.app` (alias `https://lexagent-ai-yx4bttgxnq-as.a.run.app`).
- **Firestore Database (Dedicated / Isolated)**: `lexagent-ai-db` (Enterprise, `freeTierLimited: true`, `asia-southeast1`, ruleset `ea4b44f8-9473-4bc5-b027-b3875c33e57f` denying all client access — Admin/ADC REST only).
- **CLPA Database (Untouched)**: `ai-studio-c194453a-9f2e-4abf-80c2-d86a48ee2b34` (strictly isolated).
- **Antigravity Development Model vs. Runtime Model**: Built using Antigravity's host model; deployed LexAgent app routes to official free-tier Gemini models (`gemini-4-hydrogen` → `gemini-3.8-flash` → `gemini-3.5-flash-lite`) once `GEMINI_API_KEY` is configured.

## 3. Official Gemini API Free-Tier Models (Verified Dec 2026)

| Tier / Role | Model ID | Free Tier? | Privacy Note |
|---|---|---|---|
| Complex (programming, legal reasoning, Chief) | `gemini-4-hydrogen` | **Yes** (1M context, thinking tokens free) | Free-tier prompts/outputs may be used by Google to improve products — no confidential client data! |
| Standard fallback (agents, SWE) | `gemini-3.8-flash` | **Yes** | Distinct free-tier quota pool fallback |
| Fast fallback (extraction, triage, translation) | `gemini-3.5-flash-lite` | **Yes** | High-volume free-tier fallback |
| Paid-only (blocked) | `gemini-4-neon` | **No** (blocked when `FREE_TIER_ONLY=true`) | Excluded automatically |

## 4. Blocked Dependencies & Required Owner Actions

| Item | Status | Required Owner Action |
|---|---|---|
| Live LLM API key (`GEMINI_API_KEY`) | **Unset** | Obtain free-tier key from Google AI Studio (`https://aistudio.google.com/app/api-keys`) and attach to Cloud Run env var (`GEMINI_API_KEY`) to enable live reasoning across Chief + 20 specialists. |
| Telegram Bot (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID`, `TELEGRAM_WEBHOOK_SECRET`) | **Unset** | Create via `@BotFather`, get numeric user ID via `@userinfobot`, generate a random webhook secret, configure on Cloud Run, and call `setWebhook` pointing to `/api/telegram/webhook`. |
| CLPA Draft PR push (`feat/lexagent-ssrf-hostname-hardening`) | `HTTP 403 Permission denied` | Grant **Antigravity for GitHub** app write access to `Crimimal-law-version-4-consolidateion-to-phases` at `https://github.com/apps/antigravity-for-github/installations/new`, then push commit `838ba27` and open a draft PR. |
| First unattended *cron* execution | Scheduled (`03:00`/`04:00 UTC` daily, `05:00 UTC` Mon) | Wait for next cron tick (or inspect Actions tab tomorrow); manual `workflow_dispatch` live ingest already verified (`52080154778`). |
| Secret Manager (Starter Tier limit) | Not available on Starter Tier | `LEXAGENT_OWNER_TOKEN` currently lives in a Cloud Run env var (rotate periodically or upgrade to `BYOP` via `add-billing` for Secret Manager). |
| Publication approval for `2026 INSC 115` | Held at `verified` | Review in Courts tab on iPhone and approve explicitly before transitioning to `approved_for_publication` / `published`. |
| Google AI Studio LexAgent app (1 Chief + 12 specialists) | Unexported in Spanner (`b54843c0-...` / `d4d813b5-...`) | Optional: Export ZIP or GitHub repo from AI Studio to merge its 12 prompts. |
| P&H HC / eSCR / eGazette from VM egress | Refused / Timeout / TLS cert error (`curl 60`) | Use Indian network / manual official PDF upload links. |

## 5. Model Usage & Verified Operating Cost

- **Verified Operating Cost**: **₹0.00** (Starter Tier Cloud Run `--max=1 --no-cpu-boost`, `freeTierLimited` Firestore Enterprise `lexagent-ai-db`, GitHub Actions free allowance; zero paid API calls, zero billing upgrades).
