# LexAgent AI — Persistent Development Register

**Last Updated**: 2026-12-27 (UTC) · **Operating Budget**: ₹0 (`LEXAGENT_FREE_TIER_ONLY=true`)

## 1. Mandatory Real-World Acceptance Tests (Evidence-Backed)

| Test | Status | Actual Execution Evidence | Notes / Limitations |
|---|---|---|---|
| **Test A — Autonomous Development** | **Partial (local branch & tests passed; PR push blocked by token scope)** | Real SSRF edge-case bug reproduced in `lib/phase08/daily-judgments-adapters.ts` (`localhost.`, `metadata.google.internal.`, `fc01::1`, `fe90::1` returned `false`). Fixed in isolated worktree branch `feat/lexagent-ssrf-hostname-hardening` with regression tests. `bun test tests/unit/phase08-daily-judgments.test.ts` → **5 pass, 0 fail (exit 0)**. | Remote `git push` returned **HTTP 403** (`Crimimal-law-version-4-consolidateion-to-phases` is not attached to this conversation's project scope). Full `tests/unit` needs `node_modules` (`zod`). Branch is ready locally at `data/worktrees/feat__lexagent-ssrf-hostname-hardening`. |
| **Test B — Legal Research** | **PASS (Verified; awaiting Owner publication approval)** | Downloaded real Supreme Court PDF `https://api.sci.gov.in/supremecourt/2022/37889/37889_2022_5_2_67463_Judgement_15-Jan-2026.pdf` (22 pp., 509,782 bytes, TLS verified). SHA-256: `d2c48261b4cce745b227b349b58a82df4b9a7530563a95d28bd90c5da3bc9a25`. Manually verified from PDF pages 1 & 22: **Satender Kumar Antil v. Central Bureau of Investigation and Anr.**, **2026 INSC 115**, `MA No. 2034 of 2022 in MA No. 1849 of 2021 in SLP (Crl.) No. 5191 of 2021` (with `MA No. 2035 of 2022`), Bench: **Justice M. M. Sundresh; Justice Nongmeikapam Kotiswar Singh**, Decision Date: **January 15, 2026**. Topic: Section 35(3)/(6) BNSS, 2023 mandatory notice safeguards. Duplicate re-fetch blocked (`"duplicate": true`). | Held at `verified` — NOT published until explicit Owner approval. |
| **Test C — Autonomous Operation** | **PASS (Verified in GitHub Actions Cloud!)** | Private repo: `https://github.com/ishadarinag3-png/lexagent-ai`. Real cloud executions succeeded unattended: CI `52077512662` (`success`), Daily Official Court Discovery `52077544997` (`success`), Daily Health/Integrity/Security `52077547457` (`success`). Local CLI schedules also passed (4/4 `ok`). | GitHub Actions cron runs daily (`03:00`/`04:00 UTC`) and weekly (`Mon 05:00 UTC`) even when iPhone & PC are switched off. |
| **Test D — Error Recovery** | **PASS** | `pytest tests/test_queue_and_recovery.py tests/test_model_router.py`: expired-lease recovery, checkpoint retention, bounded retry, A2A reassignment, and HTTP 429 fallback across `gemini-4-hydrogen` → `gemini-3.8-flash` → `gemini-3.5-flash-lite` → `openai-compat`. Paid-only `gemini-4-neon` and `deepseek` blocked under `FREE_TIER_ONLY=true`. | Automated (`26 passed`). |
| **Test E — Security** | **PASS** | `pytest tests/test_security.py tests/test_api.py tests/test_telegram.py`: blocked 8 SSRF vectors, path traversal, self-modification, dangerous shell/git commands, prompt injection, secret leakage, unauthenticated API writes (`401`), invalid Telegram webhook secrets (`401`), and unauthorized Telegram IDs. | `LEXAGENT_ALLOW_PREVIEW=false` enforced in `Dockerfile` and `render.yaml` for production hosting. |
| **Test F — Mobile Control** | **PASS (layout/i18n/theme/RBAC; Cloud Run deploy awaiting ToS acceptance)** | Verified at `390×844` iPhone viewport; fixed header subtitle clipping and PA/HI Settings i18n; all 16 live `GET /api/*` routes returned `200 OK`; unauth `POST` returned `401`. | Live iPhone HTTPS URL requires Owner acceptance of Google Cloud Starter Tier ToS. *Note*: Cloud Run local SQLite is ephemeral across container restarts; Firestore adapter or persistent volume needed for cross-restart durability. |

## 2. Official Gemini API Free-Tier Models (Verified Dec 2026)

| Tier / Role | Model ID | Free Tier? | Privacy Note |
|---|---|---|---|
| Complex (programming, legal reasoning, Chief) | `gemini-4-hydrogen` | **Yes** (1M context, thinking tokens free) | Free-tier prompts/outputs may be used by Google to improve products — no confidential client data! |
| Standard fallback (agents, SWE) | `gemini-3.8-flash` | **Yes** | Distinct free-tier quota pool fallback |
| Fast fallback (extraction, triage, translation) | `gemini-3.5-flash-lite` | **Yes** | High-volume free-tier fallback |
| Paid-only (blocked) | `gemini-4-neon` | **No** (blocked when `FREE_TIER_ONLY=true`) | Excluded automatically |

## 3. Blocked Dependencies & Required Owner Actions

| Item | Status | Required Owner Action |
|---|---|---|
| Google Cloud Starter Tier HTTPS URL | Eligible, awaiting explicit ToS acceptance | Accept both ToS URLs (`starter-tier-additional-terms-of-service`, `gmp-demo-api-key`) to deploy `lexagent-ai` (`--max=1 --no-cpu-boost`, `LEXAGENT_ALLOW_PREVIEW=false`). |
| CLPA Draft PR push (`feat/lexagent-ssrf-hostname-hardening`) | `HTTP 403 Resource not accessible by integration` even after attaching repo | Grant **Antigravity for GitHub** app write access to `Crimimal-law-version-4-consolidateion-to-phases` at `https://github.com/apps/antigravity-for-github/installations/new`, or push local branch `838ba27` manually. |
| Live LLM API key (`GEMINI_API_KEY`) | Unset | Add free-tier key from Google AI Studio (`https://aistudio.google.com/app/api-keys`) via credential card / host env. |
| Telegram Bot (`TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_ID`, `TELEGRAM_WEBHOOK_SECRET`) | Unset | Create via `@BotFather` & configure host env. |
| Google AI Studio LexAgent app (1 Chief + 12 specialists) | Unexported in Spanner (`b54843c0-...` / `d4d813b5-...`) | Optional: Export ZIP or GitHub repo from AI Studio to merge its 12 prompts. |
| `intelligent-cosine-kghtt` Billing | `billingEnabled: true` | Kept strictly read-only; no paid resources created. |
| P&H HC / eSCR / eGazette from VM egress | Refused / Timeout / TLS cert error (`curl 60`) | Use Indian network / manual official PDF upload links. |

## 4. Model Usage & Verified Operating Cost

- **API Spend**: **₹0.00** (all GitHub Actions runs on free tier; zero paid API calls).
- **Cloud Run Note**: Starter Tier local filesystem is ephemeral — SQLite does NOT survive container restarts/scale-to-zero on Cloud Run. GitHub Actions artifacts persist daily/weekly reports for 30–90 days; for durable live cloud state across restarts, connect free-tier Firestore after Starter Tier provisioning.
