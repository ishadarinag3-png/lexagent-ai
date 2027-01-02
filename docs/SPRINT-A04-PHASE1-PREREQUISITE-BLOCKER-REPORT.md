# LexAgent AI — Sprint A04: Phase 1 Live Gate Audit & Controlled Harness Report

Date: **2027-01-02 UTC** · Branch: `feat/live-agent-cloud-readiness` (Draft **PR #52**)
Base commit: `2fe65bebc982ee60301b71bb5cca381afe97767a` (Sprint A03 CI [run 53246255480](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53246255480) = `success`)
Reconciled PR #51 head: `bf71880ad951b199c80fd06bedafe8651e2b11e4` (Sprint 07 CI [run 53245496367](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53245496367) = `success`)
Strict **₹0 additional expenditure** · **NO** live Phase 1 calls executed (`0/3` Phase 1 agents live; `0/21` total agents live) · **NO** production merge · **NO** deploy · **NO** Cloud Run / Firestore / website / schedule changes · `publication_allowed=false` · `real_dispatch_enabled=false`.

---

## 1. Prerequisite Audit Matrix (Hard Gate — Live Execution STOPPED)

Per Sprint A04 authorization rules (*"Do not bypass the protected workflow if authentication fails"* and *"If any prerequisite remains unresolved, stop live execution and report the exact blocker. Do not silently change the execution path"*), **zero** live Gemini requests were executed in Sprint A04.

| Prerequisite | Live Verified Result | Status |
| --- | --- | --- |
| Reconcile latest CI-green Muse PR #51 | Merged `bf71880ad951b199c80fd06bedafe8651e2b11e4` (run `53245496367` = `success`) cleanly (`8cf93c6`) | **PASS** |
| Dedicated project billing-disabled | `gen-lang-client-0205198126` (`287835767854`): `billingEnabled: false`, `billingAccountName: ""` | **PASS** |
| Restricted API key (GCP side) | `projects/287835767854/locations/global/keys/63022f13-baaa-48b2-995e-9516217f4976` → `apiTargets: ["generativelanguage.googleapis.com"]` | **PASS** |
| WIF provider (GCP side) | `.../workloadIdentityPools/lexagent-smoke/providers/github-review` → `ACTIVE`, all 8 exact CEL conjuncts intact | **PASS** |
| `gemini-3.5-flash-lite` availability & Free Tier | Confirmed in Sprint A03 (`GET` HTTP `200`, `3.5-flash-lite-07-2026`, 1 live smoke HTTP `200` `"OK"`, 6 tokens, ₹0) | **PASS** |
| Emergency-stop drill & Phase 1 runtime harness | Implemented in `lexagent/phase1_activation.py` + verified deterministically in `tests/test_sprint_a04_phase1_harness.py` | **PASS (mock)** |
| **GitHub environment secret binding & WIF auth** | `GET /environments/lexagent-isolated-smoke/secrets` and `/variables` returned **HTTP `403 Forbidden`**; repo vars matching `LEXAGENT_SMOKE*` = **`[]`** (all 5 unset) | **BLOCKED** |
| **Approved workflow, branch, & commit for 3-agent Phase 1** | `chief-cloud-agent.yml` on `review/controlled-civil-activation-20270101` (`cff4d4ebd00bad440c2f25d2a7ec692f85c28338`) only permits single-call `scripts/isolated-gemini-smoke.py`; `lexagent-isolated-smoke` branch policy pins ONLY `review/controlled-civil-activation-20270101` | **BLOCKED** |
| **Actual current remaining free-tier quota** | Remaining RPM/RPD/TPM cannot be queried via CLI/API on this unlinked project (requires authenticated AI Studio console view) | **UNVERIFIED** |

---

## 2. Engineering Completed (Zero Live Calls, Zero Cost)

1. **Strict Model Pinning & Zero-Fallback Support (`lexagent/model_router.py`)**:
   - Added backward-compatible `pinned_model: Optional[str] = None`, `allow_fallback: bool = True`, and `tokens_thinking: int = 0` (`ModelResult` + `_default_http_call` reading `usageMetadata.thoughtsTokenCount`).
   - When `pinned_model="gemini-3.5-flash-lite"` and `allow_fallback=False`, `ModelRouter.complete()` never falls back to `gemini-4-hydrogen` or `gemini-3.8-flash`, and fails closed (`pinned_model_unavailable`) if absent.
2. **Controlled Phase 1 Runtime Harness (`lexagent/phase1_activation.py`)**:
   - Scoped exclusively to `chief-supervisor`, `resource-cost-manager`, and `independent-auditor`.
   - Enforces `MAX_REQUESTS=3`, `MAX_TOTAL_TOKENS=10_000`, `retries_per_provider=0`, `allow_fallback=False`, `pinned_model="gemini-3.5-flash-lite"`, `free_tier_only=True`, `publication_allowed=False`, `real_dispatch_enabled=False`.
   - Runs an automated `emergency_stop` preflight probe (`ready_tasks() == []` and `claim_lease() is False`), uses real `TaskQueue.admit_supervised_run` / `claim_supervised` / `prepare_supervised` / `finish_supervised` / `agent_messages` SHA-256 handoffs / `usage_ledger`.
   - Injects `PHASE1_DELIBERATE_DEFECT_001` (`claimed_cost_inr: 42.5`, `claimed_requests: 99`) so `independent-auditor` must detect and flag `issues_flagged`.
   - Live mode fails closed unless `LEXAGENT_PHASE1_READY=true`, `GITHUB_ACTIONS=true`, `LEXAGENT_SMOKE_READONLY_ACCESS_TOKEN`, `LEXAGENT_CONFIRMED_FREE_PROJECT_NUMBER=287835767854`, `LEXAGENT_SMOKE_MODEL=gemini-3.5-flash-lite`, `billingEnabled=false` + empty `billingAccountName`, and zero test hooks are all present.
   - Always runs `on_reset_readiness()` in `finally` (including failure paths), and always reports `live_agents_verified_count=0` for mock/test-hook runs.
3. **Deterministic Test Suite (`tests/test_sprint_a04_phase1_harness.py`)**:
   - Verifies full 3-agent mock collaboration, real SHA-256 handoff messages, synthetic defect detection, zero retries / zero fallback on HTTP 429, pinned-model enforcement, emergency-stop verification, fail-closed live prerequisite rejection, and `finally` readiness reset.

---

## 3. Deliverables Status (Honest Counts)

- **Actual live-agent count (Phase 1 / total)**: **`0/3` (`0/21`)** — stopped at prerequisite gate without bypassing the protected workflow.
- **Sprint A03 standalone synthetic smoke call (prior sprint reference)**: `1` HTTP `200` (`responseId: TXc4a6Fd-vyOsQ_78_GQAg`, `gemini-3.5-flash-lite`, `5/1/6` tokens, ₹0).
- **Three genuine Phase 1 provider receipts**: **None yet** (blocked on GitHub environment secret binding, approved Phase 1 WIF workflow/branch/commit, and owner-checked AI Studio remaining quota).
- **Token consumption in Sprint A04**: **`0` live tokens** (`₹0.00`).
- **Billing-disabled confirmation**: `gen-lang-client-0205198126` (`287835767854`) verified `billingEnabled: false`, `billingAccountName: ""`.
- **Phases 2, 3, and 4**: Not activated (separate approval required).

---

## 4. Exact Steps Required to Unblock Protected Phase 1 Live Execution

1. **Owner GitHub UI secret/variable setup**:
   - Store the restricted key (`63022f13-baaa-48b2-995e-9516217f4976`) as secret `LEXAGENT_SMOKE_GEMINI_API_KEY` inside protected environment `lexagent-isolated-smoke`.
   - Set non-secret repo Actions variables:
     - `LEXAGENT_SMOKE_PROJECT_NUMBER=287835767854`
     - `LEXAGENT_SMOKE_WIF_PROVIDER=projects/287835767854/locations/global/workloadIdentityPools/lexagent-smoke/providers/github-review`
     - `LEXAGENT_SMOKE_WIF_SERVICE_ACCOUNT=lexagent-smoke-reader@gen-lang-client-0205198126.iam.gserviceaccount.com`
     - `LEXAGENT_SMOKE_MODEL=gemini-3.5-flash-lite`
2. **Owner quota confirmation**: Check current free-tier remaining RPM/RPD/TPM for `gemini-3.5-flash-lite` in Google AI Studio (`https://aistudio.google.com/rate-limit`).
3. **Approve immutable Phase 1 WIF workflow & commit**: Separately authorize adding a narrow `phase1-live` job (using `lexagent/phase1_activation.py` with `LEXAGENT_PHASE1_READY` gated via `lexagent-isolated-smoke` + `confirm-free-gemini.py`) pinned to an immutable commit on the approved branch (or update the WIF provider CEL condition + `lexagent-isolated-smoke` branch policy only with explicit approval).
4. **Reset immediately after**: Set `LEXAGENT_PHASE1_READY=false` and `LEXAGENT_SMOKE_READY=false` right after the single 3-request run completes or fails.
