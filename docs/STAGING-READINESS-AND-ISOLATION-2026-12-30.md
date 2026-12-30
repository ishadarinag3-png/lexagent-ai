# Staging Readiness, 180-Day Auth & Isolation Strategy (2026-12-30)

Status: **Draft PR — deployment HOLD remains in effect.** No cloud resources, IAM, credentials, repo visibility, Firestore data, or schedules were modified.

## 1. Summary of Fixes in This Branch (Stacked on PR #32 `5e569e4`)

1. **180-day persistent trusted-device owner authentication** (`lexagent/auth_sessions.py`, `lexagent/durable_owner_sessions.py`, `frontend/{index.html,i18n.js,app.js,sw.js}`):
   - Raised `PERSISTENT_TTL_DAYS` from `30` → **`180`** (`Max-Age=15552000` seconds).
   - Removed the conflicting 72-hour idle timeout for trusted devices (`remember_device=True`) while keeping ephemeral (`remember_device=False`) 24-hour TTL + 72-hour idle timeout.
   - Kept the strict **server-enforced 180-day ceiling** (`now < min(expires, created + 180d)`); cookie auto-rotation (>7d) never extends `expires_at` or grants step-up freshness.
   - Preserved 15-minute fresh-auth gate (`require_fresh_owner` / `_check_recent_owner`) for sensitive approvals, statute superseding, and nonce minting.
   - Updated Settings UX (English, Punjabi Gurmukhi, Hindi), fixed misleading `"180d sliding"` label, added graceful `401` session re-check in `api()`, bumped cache to `lexagent-pwa-v10`, and verified zero raw owner tokens in `localStorage`, `sessionStorage`, `IndexedDB`, HTML, JS, SW, or Firestore.
2. **Owner-token fallback removed from worker authorization flow**:
   - `lexagent/api.py`: `require_worker()` now returns `401 Scoped worker credential required` instead of falling back to `require_owner()`.
   - `lexagent/cloud_worker.py`: `execute_cloud_run()` strictly requires `LEXAGENT_WORKER_TOKEN` whenever `LEXAGENT_APP_URL` is set (`blocked_worker_token_missing`) — never falls back to `LEXAGENT_OWNER_TOKEN` or `owner_token.secret`.
   - `.github/workflows/{chief-cloud-agent,daily-health-security,daily-legal-research,weekly-audit-report}.yml`: removed `|| secrets.LEXAGENT_OWNER_TOKEN` fallback.
3. **Randomized `worker_id` & scoped credential binding alignment**:
   - `lexagent/cloud_worker.py`: accepts validated `LEXAGENT_WORKER_ID` (`^[A-Za-z0-9_-]{3,80}$`; fails closed with `blocked_invalid_worker_id` if malformed), preserving `run_attempt_id` separately for per-run traceability while keeping server-side `LEXAGENT_WORKER_CREDENTIAL_BINDINGS` exact-match enforcement completely unchanged.
4. **Isolated staging workflow** (`.github/workflows/staging-verify.yml`):
   - Manual `workflow_dispatch` only (no `schedule:` trigger), bound to GitHub Environment **`staging`**.
   - Reads `vars.STAGING_APP_URL`, `secrets.STAGING_WORKER_TOKEN`, `vars.STAGING_WORKER_ID`, `secrets.GEMINI_API_KEY` — fails closed if missing.
   - Refuses both production Cloud Run hostnames (`lexagent-ai-626961294297.asia-southeast1.run.app`, `lexagent-ai-yx4bttgxnq-as.a.run.app`) and `vars.LEXAGENT_APP_URL`, and requires `"staging"` in the `*.run.app` hostname.
5. **Staging Firestore collection-prefix isolation** (`lexagent/firestore_sync.py`):
   - Added validated `LEXAGENT_STATE_COLLECTION_PREFIX` (default `lex_`, staging `lex_stg_`, regex `^lex_(?:[a-z0-9_]{1,20}_)?$`).
   - Fail-closed guard: when `LEXAGENT_ENVIRONMENT=staging`, `FirestoreSync.from_settings()` refuses to start against production `lex_` collections.
   - Zero production `lex_execution_control`, `lex_execution_monthly`, `lex_budget_authority`, `lex_owner_device_authority`, or `lex_*` mirrored documents are touched by staging; all `lex_stg_*` collections remain covered by `firestore.rules` catch-all `allow read, write: if false;`. No 11th Firestore database is required and `lexagent/config.py`, `lexagent/security.py`, and `firestore.rules` remain untouched.

---

## 2. Authoritative Zero-Cost & Account Verification Snapshot (2026-12-30)

| Surface | Verified Fact (Authoritative Source) | Status |
|---|---|---|
| **GCP Starter Tier tags** (`intelligent-cosine-kghtt`) | Effective tags: `google/system:managedBy/GCP-SaaS`, `google/system:ai-builder-preferred-region/asia-southeast1`, `433637338589/gcp-product/easy_apis`, `433637338589/gcp-environment/prod`. | Starter Tier confirmed |
| **GCP billing flag** | `gcloud billing projects describe` reports `billingEnabled: true` on `billingAccounts/01A4EE-6BA0E2-DF82BA`; `gcloud billing accounts list` returns `[]`; `describe` returns permission denied. | Likely platform-managed sandbox; owner must confirm no personal card attached |
| **Cloud Run quota** (`asia-southeast1`) | 3 / 10 Starter Tier services used (`consolidated-civil-law-website`, `electronics-engineering-mentor`, `lexagent-ai`). | 7 free slots available (`--max=1 --no-cpu-boost`) |
| **Firestore** (`asia-southeast1`) | 10 `ENTERPRISE` / `FIRESTORE_NATIVE` DBs exist, all `freeTierLimited: true`. `lexagent-ai-db` has `DELETE_PROTECTION_DISABLED` and `POINT_IN_TIME_RECOVERY_DISABLED`. | Reuse `lexagent-ai-db` with `LEXAGENT_STATE_COLLECTION_PREFIX=lex_stg_` |
| **GitHub repo** (`ishadarinag3-png/lexagent-ai`) | `private: false` (**public**), `main` branch protection **OFF** (HTTP 404). Dec 2026 usage: 74 runs, ~124 estimated billed mins (`ceil/run`). Account billing API returned HTTP 403. | Verify desired visibility + headroom if made private |
| **Gemini API Free Tier pricing** | Official `gemini-api` MCP `pricing.md`: `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.5-flash-lite` are **Free of charge** on Free Tier (input, output incl. thinking tokens; *used to improve products: Yes*). | **Owner check required:** confirm AI Studio project owning `GEMINI_API_KEY` has **no billing attached** at `https://aistudio.google.com/rate-limit` |
| **Criminal Law V5** (`ishadarinag3-png/crimimal-law-updation-v5-antigravity`) | REST & GraphQL return HTTP 403 `Resource not accessible by integration`. `CLPA_REPO_READ_TOKEN` is unset. | Blocked until owner grants narrow access (see §4) |

---

## 3. Staging Database Isolation Strategy (`lex_stg_*`)

When staging deployment is approved, configure:

```text
LEXAGENT_ENVIRONMENT=staging
LEXAGENT_REQUIRE_DURABLE=true
LEXAGENT_STATE_FIRESTORE_PROJECT_ID=intelligent-cosine-kghtt
LEXAGENT_STATE_FIRESTORE_DATABASE_ID=lexagent-ai-db
LEXAGENT_STATE_COLLECTION_PREFIX=lex_stg_
LEXAGENT_DAILY_REQUEST_CAP=60
LEXAGENT_DAILY_TOKEN_CAP=180000
LEXAGENT_MONTHLY_ACTIONS_MIN_CAP=1500
```

Provision **only** `lex_stg_*` authority documents (never `lex_*`):
1. `lex_stg_execution_control/global` → `fields.state.stringValue = '{"mode":"paused","epoch":1}'`, then owner switches to `epoch: 2, "running"` for the test window, then back to `"paused"`.
2. `lex_stg_execution_monthly/{YYYY-MM}` → `fields.state.stringValue = '{"month":"YYYY-MM","enabled":true,"free_tier_verified":true,"cap":1500,"reserved_minutes":124,"actual_minutes":124}'`.
3. `lex_stg_budget_authority/{YYYY-MM-DD}` → flat typed Firestore fields (`date`, `enabled: true`, `free_tier_verified: true`, `verified_by: "babbushergill73@gmail.com"`, `provider: "google-gemini-free-tier"`, `authority_version: 1`, `verified_at` within 24h, `request_cap: 60`, `token_cap: 180000`, `calls: 0`, `tokens: 0`, `actual_tokens: 0`).

Worker identity binding on staging Cloud Run:
- Generate locally: `.venv/bin/python -m lexagent.cli generate-service-token --scope worker`
- Cloud Run staging env vars: `LEXAGENT_WORKER_TOKEN_HASH=<sha256>`, `LEXAGENT_WORKER_TOKEN_EXPIRES_AT=<ISO_48H>`, `LEXAGENT_WORKER_CREDENTIAL_BINDINGS='{"<sha256>":"gha-staging-worker"}'`
- GitHub Environment `staging`: secret `STAGING_WORKER_TOKEN=<raw>`, var `STAGING_WORKER_ID=gha-staging-worker`, var `STAGING_APP_URL=https://<lexagent-ai-staging-...>.run.app`.

---

## 4. Narrow GitHub Access Plan for Criminal Law V5

Current state: `ishadarinag3-png/crimimal-law-updation-v5-antigravity` returns HTTP 403 `Resource not accessible by integration`.

Least-privilege setup (owner action only — never commit or paste tokens in chat):

1. **Read-only audit token (`CLPA_REPO_READ_TOKEN` on `lexagent-ai`)**:
   - Create a GitHub **Fine-grained Personal Access Token** scoped to **Only select repositories** → `ishadarinag3-png/crimimal-law-updation-v5-antigravity` only.
   - Repository permissions: **Contents: Read-only**, **Metadata: Read-only** (mandatory default). All other permissions **No access**.
   - Expiration: **30 days** (rotate on expiry).
   - Save as `CLPA_REPO_READ_TOKEN` in `lexagent-ai` GitHub Actions secrets (never inside Cloud Run or source code).
2. **Optional draft-PR autonomous repair access (only when explicitly approving V5 edits)**:
   - Grant the Antigravity GitHub App access to **only** `ishadarinag3-png/crimimal-law-updation-v5-antigravity` (not all repositories), or issue a separate short-lived fine-grained PAT with **Contents: Read and write**, **Pull requests: Read and write**, **Metadata: Read-only** — zero **Workflows**, **Administration**, **Actions**, or **Environments** permissions.
   - Keep branch protection enabled on V5 `main` (require owner PR review before any merge).
