# LexAgent AI — Parallel Sprint A01: Live Agent Activation & Cloud Readiness

- **Date**: 2027-01-02 (IST) / 2027-01-01 (PST)
- **Branch**: `feat/live-agent-cloud-readiness` (isolated worktree `/home/antigravity/lexagent-ai-live-agent-a01`)
- **Base Checkpoint**: Draft PR #51 (`feat/agentic-hybrid-graphrag-integration` @ `4cf4d76a222f41206ddf3b0d272a5d8a1749ef18`)
- **Spend**: **₹0.00** (zero live LLM calls, zero paid APIs, zero billing changes, zero deployments, zero schedule resumptions)
- **Honest Live Status**: **Genuine live LLM agents: 0/21** · **Deterministic/mock contracts: verified** · **`publication_allowed`: `false`**

---

## 1. Integrated Agent Activation Improvements

Coordinate-safe repairs strictly scoped away from Muse's legal corpus/Gate 0/GraphRAG files (`data/gate0/`, `data/benchmark160/`, `data/pilot100/`, `lexagent/legal_*.py`, `lexagent/hybrid_v2/`):

| Blocker Identified | File(s) | Repair Applied |
|---|---|---|
| Registry `requires_approval_for` not auto-mapped into Chief DAG | `lexagent/chief.py` | Added `ACTION_APPROVAL_MAP`, `resolve_task_approval()`, auto-applied inside `ChiefSupervisor.plan_instruction()` (including `mission_plan` fallback), plus `ChiefSupervisor.approval_policy_report()`. Unknown agents requesting gated actions fail closed; read-only discovery/audit/staging kinds remain frictionless. |
| `TaskQueue.enqueue(requires_approval=True)` left tasks stranded with no `approvals` row | `lexagent/queue.py` | Wrapped `enqueue()` in a single SQLite transaction that re-checks `idempotency_key` (eliminating duplicate-job race), creates the `approvals` row (`status='pending'`), and logs `approval_requested` + `task_enqueued` atomically. |
| HTTP 400/401/403/404 errors retried repeatedly, wasting quota reservations | `lexagent/model_router.py` | Added `NonRetryableProviderError` and `error_code` / `retry_after_seconds` on `ModelResult`. Both Gemini and OpenAI-compatible paths now fail fast on 400/401/403/404 with zero retries and parse `Retry-After` on OpenAI-compat 429s. |
| Rate-limit cooldowns lost on container restart | `lexagent/model_router.py` | Added lazily created SQLite `provider_cooldowns` table (`_set_cooldown`, `_cooldown_remaining`, `get_cooldowns()`), checked in both `_select_candidates()` and `list_status()`. |
| Empty candidate list hid cap exhaustion & cooldowns as `"unconfigured"` | `lexagent/model_router.py` | `complete()` now checks daily token/request caps first (`blocked_quota` / `daily_cap_exceeded`) and active cooldowns second (`rate_limited_cooldown` + `retry_after_seconds`). |
| Test hooks (`custom_transport`, `http_client`) could bypass shared budget reserve if ever wired in live mode | `lexagent/model_router.py` | Hard-blocked `custom_transport` and `discover_gemini_models(http_client=...)` outside `execution_mode == "mock"`; exposed `test_hooks_active()` telemetry. |
| Gemini 4 Helium status ambiguous in discovery/policy | `lexagent/model_router.py` | Added `MODEL_POLICY_TABLE` explicitly classifying `gemini-4-helium` as `unverified_blocked_under_zero_budget` alongside paid-blocked `neon`/`argon`/`carbon` and allowlisted-pending-billing-proof `hydrogen`/`flash`/`flash-lite`. |
| Expired worker token not caught client-side; `response_id`/`model_version`/`error_code` dropped in step receipts; unhandled `bridge.progress` errors on paused/bad-checkout paths | `lexagent/cloud_worker.py` | Added fail-closed `LEXAGENT_WORKER_TOKEN_EXPIRES_AT` validation before creating `CloudBridgeClient`, propagated `response_id`, `model_version`, `blocked_reason`, and `error_code` in `run_agent_step()`, and wrapped non-terminal `bridge.progress()` notifications safely. |
| Consolidated iPhone Control Centre readiness snapshot missing | `lexagent/api.py`, `frontend/api.js` | Added owner-read-only `GET /api/control-centre/readiness` and `LexAPI.controlCentreReadiness()`. |

**Codex-lane coordination**: `ACTION_APPROVAL_MAP` and `TaskQueue.enqueue()` preserve existing `admit_supervised_run()`, `decide_approval()` exactly-once semantics, and `agent_handoffs.py` receipt validation verbatim.

---

## 2. Persistent Cloud Execution Architecture (PC Switched Off)

LexAgent already supports headless operation when the owner's Linux Mint PC is powered off via:

```text
iPhone Safari / Installed PWA
        │  (HttpOnly Secure SameSite 180-day session cookie + X-CSRF-Token)
        ▼
Google Cloud Run: lexagent-ai (asia-southeast1, scale-to-zero)
        │  (DurableExecution, DurableBudget, DurableOwnerSessions)
        ▼
Firestore: lexagent-ai-db (FIRESTORE_NATIVE, asia-southeast1)
        ▲  (Fenced lease + begin-step + progress + budget/reserve)
        │  (Scoped LEXAGENT_WORKER_TOKEN — NO owner token fallback)
GitHub Actions: chief-cloud-agent.yml (manual workflow_dispatch only)
        │  (Future: WIF OIDC 300s token -> apikeys lookup + billingInfo check)
        ▼
Dedicated Billing-Disabled Google AI Studio Project (gen-lang-client-*)
```

### Verified Free-Tier Eligibility & Limitations (Do Not Assume Permanently Free)
- **GitHub Actions (private repo)**: 2,000 free Linux minutes/month; LexAgent enforces a conservative software cap via `monthly_actions_minute_cap`. **Three cron workflows are currently `disabled_manually`** (`daily-health-security.yml`, `daily-legal-research.yml`, `weekly-audit-report.yml`) and MUST remain paused until authorized.
- **Google Cloud Run (`intelligent-cosine-kghtt` / `lexagent-ai`)**: Runs in `asia-southeast1` with Starter Tier tags (`google/system:managedBy/GCP-SaaS`). Subject to Starter Tier quotas and Google's free-tier limits; cannot guarantee permanent zero-cost without verifying billing status.
- **Firestore (`lexagent-ai-db` in `intelligent-cosine-kghtt`)**: **⚠️ IMPORTANT FINDING**: `gcloud firestore databases list` reports **`freeTier: false`** on `lexagent-ai-db` because `ai-studio-compsciacademy-b7e3c740-ee20-46fc-b6ea-318fe43911e6` holds the single `freeTier: true` database slot in that project! Free-tier durability assumptions should NOT treat `lexagent-ai-db` as independently free-tier slotted without billing confirmation.
- **Gemini Developer API**: Daily caps in `lexagent/config.py` (`200,000` tokens, `250` requests) are **local accounting only** and do NOT stop Google from billing a linked project. Billing-unlinked proof (`billingEnabled: false`, no `billingAccountName`) on the **exact project holding the API key** is mandatory.
- **Persistence & Recovery Ready**: `TaskQueue` (idempotency keys, lease expiration recovery, bounded `max_retries`, persistent checkpoints), `provider_cooldowns` (SQLite), `DurableExecution` + `DurableBudget` (atomic conditional Firestore commits, no-replay receipts), and `emergency_stop` control mode (blocks `ready_tasks`, `claim_lease`, `execute_instruction`, and worker heartbeats).

---

## 3. Verified Billing & Credential Evidence (Read-Only, Secrets Redacted)

Read-only `gcloud` and `gh api` inspection executed on `2027-01-02T03:21–03:23Z` (zero mutations, zero LLM calls, zero secret values printed):

### Accessible GCP Projects & Billing Status

| Project ID | Project Number | Name | `billingEnabled` | Starter Tier Tags | Key Enabled APIs |
|---|---|---|---|---|---|
| `intelligent-cosine-kghtt` | `626961294297` | *(none)* | **`True`** *(billingAccount `01A4EE-6BA0E2-DF82BA`; caller lacks `billing.accounts.describe` permission to confirm if Starter Tier sandbox-backed)* | `gcp-product/easy_apis`, `managedBy/GCP-SaaS`, `ai-builder-preferred-region/asia-southeast1` | `firebase*`, `firestore.googleapis.com` *(hosts Cloud Run `lexagent-ai` & `lexagent-ai-db` with `freeTier: false`)* |
| **`gen-lang-client-0205198126`** | **`287835767854`** | Default Gemini Project | **`False`** | *(none)* | `generativelanguage.googleapis.com` *(recommended cleanest smoke candidate; `iam.googleapis.com` currently disabled)* |
| `gen-lang-client-0265826725` | `80267249294` | Repair course | **`False`** | *(none)* | `generativelanguage`, `firebase*`, `firestore`, `runtimeconfig` |
| `gen-lang-client-0368243473` | `373894873567` | Electronic learning by agent | **`False`** | *(none)* | `generativelanguage.googleapis.com` |
| `gen-lang-client-0441130130` | `431508614269` | Gemini Project | **`False`** | *(none)* | `generativelanguage.googleapis.com` |
| `angelic-ivy-508517-t8` | `605294257967` | My Project 10862 | `False` | — | *(not checked)* |
| `project-11f7524a-ebdd-45e5-ada` | `168398748041` | My First Project | `False` | — | *(not checked)* |
| `project-2f5e38e1-3cef-4bc0-914` | `992290398495` | My First Project | `False` | — | *(not checked)* |
| `project-42588ca2-9639-400b-b3d` | `1050118515083` | My First Project | `False` | — | *(not checked)* |
| `project-6f33b8b2-9eed-4b73-b78` | `880065979503` | My First Project | `False` | — | *(not checked)* |
| `project-740b8f23-0fc6-4a31-821` | `196593207131` | My First Project | `False` | — | *(not checked)* |
| `project-e5a589c2-b4aa-4437-a11` | `71072130909` | My First Project | `False` | — | *(not checked)* |
| `project-f9fbdbc4-995a-4a32-97e` | `290444331265` | My First Project | `False` | — | *(not checked)* |

> **WIF note**: Listing Workload Identity Pools returned `SERVICE_DISABLED` for `iam.googleapis.com` on `gen-lang-client-0205198126` (no IAM API enabled — confirms WIF is **not yet provisioned**). Do **not** enable `iam.googleapis.com` without owner authorization.

### GitHub Actions Repository Secret Names & Variables (Values Redacted)
- **Secret names present** (`ishadarinag3-png/lexagent-ai`): `CLPA_REPO_READ_TOKEN` (2026-12-30), `GEMINI_API_KEY` (2026-12-27 — *project binding NOT yet proven via `keys:lookupKey`!*), `LEXAGENT_GITHUB_DISPATCH_TOKEN` (2026-12-30), `LEXAGENT_OWNER_TOKEN` (2026-12-27), `LEXAGENT_WORKER_TOKEN` (2026-12-30).
- **Actions variables present**:
  - `LEXAGENT_APP_URL` = `https://lexagent-ai-626961294297.asia-southeast1.run.app`
  - `LEXAGENT_WORKER_ID` = `gha-lexagent-worker`
  - `LEXAGENT_WORKER_TOKEN_EXPIRES_AT` = `2027-01-29T15:51:00Z`
  - `LEXAGENT_WORKER_TOKEN_HASH` = `<sha256 verifier present; public verifier, not raw token>`
  - **All `LEXAGENT_SMOKE_*` variables** (`PROJECT_NUMBER`, `WIF_PROVIDER`, `WIF_SERVICE_ACCOUNT`, `MODEL`, `READY`) remain **UNSET**.
- **Workflow states**: `ci.yml` (`active`), `chief-cloud-agent.yml` (`active`, manual only), `staging-verify.yml` (`active`, manual only); `daily-health-security.yml`, `daily-legal-research.yml`, `weekly-audit-report.yml` (`disabled_manually`).
- **Local Antigravity VM env vars**: `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `LEXAGENT_OWNER_TOKEN`, `LEXAGENT_WORKER_TOKEN`, `LEXAGENT_FREE_TIER_ONLY`, `LEXAGENT_ALLOW_PREVIEW`, `GITHUB_TOKEN`, `GH_TOKEN` are ALL **`UNSET`**; `GCLOUD_TOKEN_AUTH` is `SET` (`babbushergill73@gmail.com`).

### Gemini Model Policy Status (No Live Discovery Run Yet)
- `gemini-4-hydrogen`: allowlisted in code; **unverified on target project**.
- `gemini-3.8-flash`: allowlisted in code; **unverified on target project**.
- `gemini-3.5-flash-lite`: allowlisted in code; **unverified on target project** (smoke candidate).
- `gemini-4-helium`: **`unverified_blocked_under_zero_budget`** until confirmed via project discovery (docs note prior Antigravity UI reference of 5 RPM / 250k TPM / 20 RPD, not API-project billing proof).
- `gemini-4-neon`, `gemini-4-argon`, `gemini-4-carbon`: **`paid_only_blocked`**.

---

## 4. Single-Agent Live Smoke-Test Approval Package (NOT EXECUTED)

Reuses existing `scripts/confirm-free-gemini.py` and `scripts/isolated-gemini-smoke.py` + `docs/isolated-gemini-wif.md` (zero duplication):

- **Recommended Billing-Disabled Project**: `gen-lang-client-0205198126` (`287835767854`, `billingEnabled: false`, minimal `generativelanguage.googleapis.com` only).
- **Pre-requisites requiring explicit Owner approval**:
  1. Confirm via Google AI Studio / Cloud Console that the API key belongs strictly to `gen-lang-client-0205198126` (`287835767854`) and is restricted to **Generative Language API** only.
  2. Authorize enabling `iam.googleapis.com`, `iamcredentials.googleapis.com`, and `apikeys.googleapis.com` on `287835767854` (zero billing account attached) and creating WIF pool `lexagent-smoke`, provider `github-review`, and SA `lexagent-smoke-reader` with exact CEL pin from `docs/isolated-gemini-wif.md` (updating branch ref if run on a different review branch), granting only `apikeys.keys.lookup` + `resourcemanager.projects.get`.
  3. Store dedicated restricted key ONLY in protected GitHub environment `lexagent-isolated-smoke` as `LEXAGENT_SMOKE_GEMINI_API_KEY`.
  4. Set repo vars `LEXAGENT_SMOKE_PROJECT_NUMBER=287835767854`, `LEXAGENT_SMOKE_WIF_PROVIDER`, `LEXAGENT_SMOKE_WIF_SERVICE_ACCOUNT`, `LEXAGENT_SMOKE_MODEL=gemini-3.5-flash-lite`.
- **Execution Gate**:
  1. Step 1 (no inference): `chief-cloud-agent.yml` with `mode=discover_models`, `run_id=cloud_isolated_gemini_preflight`.
  2. Step 2 (1 synthetic call only, owner-approved): set `LEXAGENT_SMOKE_READY=true`, run `scripts/isolated-gemini-smoke.py` (`"Reply with exactly OK."`, `maxOutputTokens=16`, `temperature=0`, zero tools, zero retries, zero fallback, zero client data).
  3. Step 3 (mandatory immediately after): reset `LEXAGENT_SMOKE_READY=false`.
- **Abort criteria**: Any `billingEnabled != false`, `billingAccountName` non-empty, key parent mismatch, HTTP 401/403/429, or unexpected response stops immediately with zero retries.

---

## 5. Phased 21-Agent Activation Plan (Post-Smoke Approval Only)

| Wave | Agents | Model Tier & Proposed Model | Daily Sub-Cap | Gate / Exit Criteria |
|---|---|---|---|---|
| **Wave 0 (Smoke)** | `chief-supervisor` (synthetic fixed prompt only) | `fast` → `gemini-3.5-flash-lite` | 1 req / 16 tok out | `SMOKE PASSED`, billing proof confirmed, `READY` reset to `false`. |
| **Wave 1 (Read-Only Oversight)** | `resource-cost-manager`, `independent-auditor`, `database-engineer`, `website-monitor` | `fast`/`complex` → `flash-lite` + `hydrogen` | ≤15 req / ≤10k tok | Real `response_id`, `model_version`, `tokens_in/out`, audit chain intact, `₹0.00` cost. |
| **Wave 2 (Legal Research — Draft Only)** | `sci-research`, `phhc-research`, `judgment-verifier`, `statutory-research`, `rag-engineer`, `legal-content` | `standard`/`complex`/`fast` | ≤30 req / ≤30k tok | `publication_allowed=false`, Gate 0 checks honored, zero fabricated citations, PII guard tested. |
| **Wave 3 (Engineering — Isolated Draft PRs Only)** | `software-architect`, `frontend-dev`, `backend-dev`, `fullstack-integrator`, `ui-ux-designer`, `qa-testing`, `debugging-repair` | `complex`/`standard` | ≤40 req / ≤40k tok | Scoped V5 repo read/PR access granted separately; isolated branch + passing tests only. |
| **Wave 4 (Full 21-Agent DAG)** | Add `cybersecurity`, `devops-deployment`, `performance-optimizer` | Mixed tiers | ≤80 req / ≤80k tok | Owner review of Wave 1–3 scorecard; `emergency_stop` live drill passed. |

---

## 6. iPhone Control Centre Integration Readiness

New owner-authenticated endpoint **`GET /api/control-centre/readiness`** (adapter: **`LexAPI.controlCentreReadiness()`** in `frontend/api.js`) exposes in one redacted payload:
- **21-agent status**: enabled, runs completed/failed, last status, avg latency, `model_tier`, `requires_approval_for`, budgets.
- **Honest live vs deterministic counts**: `execution_mode`, `real_dispatch_enabled`, `live_llm_verified_agents_count` (0 until real `usage_ledger` `status='ok'` + `tokens_out > 0` rows exist!), `deterministic_only_agents_count`, `publication_allowed: false`.
- **Models & cooldowns**: active/preferred model, provider statuses, persisted SQLite cooldowns, `MODEL_POLICY_TABLE` (incl. Helium unverified).
- **Tokens, budget & quotas**: daily tokens/requests/remaining caps, `free_tier_only`, `monthly_budget_inr`, `budget_authorized_today`, monthly Actions minute budget.
- **Errors & diagnostics**: `ChiefSupervisor.build_failure_diagnostics()` root-cause + affected-dependents trace.
- **Approvals & emergency stop**: `pending_count`, `approval_policy_report()`, live `control_mode`, `emergency_stop_active`.
- **Cloud readiness (booleans only)**: `firestore_connected`, `server_dispatch_configured`, `worker_token_env_present`, `worker_token_expires_at`, `gemini_key_present`, `test_hooks_active`.
- **Audit health**: `sqlite_ok` + hash-chained `audit_chain`.

Auth invariants preserved: `require_owner_read` enforced (HTTP 401 unauthenticated), 180-day HttpOnly Secure SameSite cookies + `X-CSRF-Token`, zero raw secrets/tokens/keys returned.

---

## 7. Independent Security Audit

| Finding | Severity | Status | Evidence / Action |
|---|---|---|---|
| `intelligent-cosine-kghtt` reports `billingEnabled: true` (`01A4EE-6BA0E2-DF82BA`) despite Starter Tier tags | **HIGH** | **OPEN (Owner Verification)** | Do not store Gemini smoke key on `intelligent-cosine-kghtt`; use verified unbilled `gen-lang-client-0205198126` (`billingEnabled: false`). |
| Firestore `lexagent-ai-db` reports `freeTier: false` | **MEDIUM** | **OPEN (Owner Awareness)** | `ai-studio-compsciacademy-*` consumes the project's single `freeTier: true` Firestore slot. |
| `ModelRouter` `custom_transport` / `http_client` could bypass shared budget reserve outside tests | **HIGH** | **MITIGATED** | Blocked when `execution_mode != "mock"`, exposed via `test_hooks_active()` on Control Centre. |
| `TaskQueue.enqueue(requires_approval=True)` stranded tasks without `approvals` row | **MEDIUM** | **FIXED** | Atomic transaction creates `approvals` row + `approval_requested` event. |
| `plan_instruction()` did not auto-map registry `requires_approval_for` | **MEDIUM** | **FIXED** | `ACTION_APPROVAL_MAP` + `resolve_task_approval()` enforced on every planned task. |
| Non-retryable HTTP 400/401/403/404 wasted retry budget reservations | **LOW** | **FIXED** | `NonRetryableProviderError` breaks immediately with structured `error_code`. |
| Existing `GEMINI_API_KEY` in GitHub Actions secrets lacks recorded project-binding proof | **HIGH** | **OPEN** | Never call Gemini with it until `keys:lookupKey` + `billingInfo` confirm `billingEnabled: false`. |
| Single-owner GitHub environment (`ishadarinag3-png`) permits self-review | **INFO** | **ACCEPTED/NOTED** | Documented in `docs/isolated-gemini-wif.md`; compensate with hard code gates & `READY=false` reset. |
| Academy V5 / Civil repos return HTTP 403/404 to Antigravity GitHub App | **MEDIUM** | **OPEN (External)** | Separate narrow App installation/token grant required when ready. |

---

## 8. Conflict Report Against Muse PR #51 & Active Codex/Local Branches

| Branch / PR / Worktree | Tip SHA | File Overlap with `feat/live-agent-cloud-readiness` | Resolution / Coordination |
|---|---|---|---|
| **Muse PR #51** (`feat/agentic-hybrid-graphrag-integration`) | `4cf4d76` | **NONE** (exact base of this branch; zero edits to `data/gate0/`, `data/benchmark160/`, `data/pilot100/`, `lexagent/legal_*.py`, `lexagent/hybrid_v2/`, `.github/workflows/*`) | Strictly additive Draft PR targeting `feat/agentic-hybrid-graphrag-integration`. |
| PR #50 (`review/controlled-civil-activation-20270101`) | `cff4d4e` | **NONE** (already reconciled into `4cf4d76`) | No conflict. |
| PR #49 (`feat/legal-engine-real-ai-sprint`) | `6001b60` | `lexagent/model_router.py` *(PR #49 is an ancestor of `4cf4d76`, so no rebase conflict)* | Changes build cleanly on top of PR #49's tip via `4cf4d76`. |
| PR #48 (`qwen-local-legal-review-20270101`) | `1063233` | **NONE** | Excluded opt-in sidecar; untouched. |
| Local worktree `/home/antigravity/lexagent-ai-hybrid-graphrag` (`feat/hybrid-graphrag-v2-reconcile`) | `a330b3c` *(uncommitted)* | **NONE** with this branch's 6 files, **but overlaps Muse PR #51** (`lexagent/legal_rag.py`, `lexagent/legal_verifier.py`, `lexagent/legal_sources.py`, `lexagent/legal_agent_bridge.py`, `lexagent/legal_engine_api.py`, `lexagent/hybrid_v2/`) | Preserved untouched on disk; reconcile any extra pieces (e.g., `legal_sources.py` EN/PA/HI quarantine skip & `legal_agent_bridge.py` `msg_type` CHECK fix) with Muse separately rather than duplicating PR #51 here! |

---

## 9. Regression Verification Summary

| Check | Command | Exact Result |
|---|---|---|
| Full pytest regression suite (network sockets blocked by `tests/conftest.py`) | `env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY PYTHONPATH=... pytest -q` | **`594 passed, 1 skipped, 3 subtests passed in 182.03s (0:03:02)`** (exit `0`) |
| Skipped test reason | `tests/test_pilot100_dataset.py:128` | External Civil source manuscripts not staged on this VM (`pytest.skip("source manuscripts not present: ...")`) — unrelated to Sprint A01 |
| New Sprint A01 tests | `tests/test_sprint_a01_live_readiness.py` | **8/8 passed** (approval mapping, atomic enqueue approvals, exactly-once decisions, lease recovery, emergency stop, 401 fail-fast, persistent 429 cooldowns, Helium policy, test-hook guards outside mock, expired/missing worker token, receipt provenance, auditor criticism, Control Centre readiness auth & redaction) |
| Python bytecode compilation | `python -m compileall -q lexagent` | Exit `0` |
| Frontend adapter syntax | `node --check frontend/api.js` | Exit `0` |
| Live LLM calls executed | — | **0** (`live_llm_verified_agents: 0/21`, `₹0.00` spent) |

