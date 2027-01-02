# Final Phase 1 Consolidated Owner Approval & Preflight Package (₹0)

Date: **2027-01-02 UTC** · Draft **PR #52** (`feat/live-agent-cloud-readiness`, reconciled with Muse PR #51 Sprint 10 `c190d5432f9084d435fb2c5753088adbe6de5f41`, CI [run 53251406289](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53251406289) = `success`).
Isolated 1-file workflow registration PR: **Draft PR #53** ([pull/53](https://github.com/ishadarinag3-png/lexagent-ai/pull/53), `chore/register-phase1-workflow-only` @ `e513ec8cba1b62c743666e1b60ef71538c1b3f80`, base `main` `d9bdebc`, **NOT merged**).
**Zero IAM changes, merges, deploys, billing changes, website edits, schedule resumptions, or live Gemini calls were executed.**
`publication_allowed=false` · `real_dispatch_enabled=false` · Live Phase 1 agents: **`0/3`** (`0/21` total).

---

## 1. Isolated One-File Workflow Registration PR (Not Merged)

- **PR**: [Draft PR #53](https://github.com/ishadarinag3-png/lexagent-ai/pull/53) — adds **only** `.github/workflows/phase1-live-activation.yml` (`sha256: a0a5a28cbd2e10eb7bb9907887b9afbe7b3514ca5be38ada229ffed765aca7e5`, byte-identical to PR #52, strict YAML + inline Python AST verified).
- **Zero app code merged**: Both jobs require `github.ref == 'refs/heads/review/controlled-civil-activation-20270101'` and `environment: lexagent-isolated-smoke`; nothing can execute on `main`.
- GitHub Actions requires `workflow_dispatch` files on the default branch (`main`). Note: after PR #53 is approved & merged (or instead of merging PR #52), promote the reviewed immutable `<REVIEWED_SHA>` containing `.github/workflows/phase1-live-activation.yml`, `scripts/phase1-wif-runner.py`, `lexagent/phase1_activation.py`, and `lexagent/model_router.py` onto `review/controlled-civil-activation-20270101`.

---

## 2. Exact Six GitHub Actions Variables (Verified Values)

Live check confirmed only 4 worker vars currently exist (`LEXAGENT_APP_URL`, `LEXAGENT_WORKER_ID`, `LEXAGENT_WORKER_TOKEN_EXPIRES_AT`, `LEXAGENT_WORKER_TOKEN_HASH`); zero `LEXAGENT_SMOKE*` / `LEXAGENT_PHASE1*` vars are set yet.

Add these **6 non-secret repository Actions variables** at [GitHub Actions Variables](https://github.com/ishadarinag3-png/lexagent-ai/settings/variables/actions):

| Variable Name | Value for Preflight | Change for Approved Live Run? |
| --- | --- | --- |
| `LEXAGENT_SMOKE_PROJECT_NUMBER` | `287835767854` | Keep same |
| `LEXAGENT_SMOKE_MODEL` | `gemini-3.5-flash-lite` | Keep same |
| `LEXAGENT_SMOKE_WIF_SERVICE_ACCOUNT` | `lexagent-smoke-reader@gen-lang-client-0205198126.iam.gserviceaccount.com` | Keep same |
| `LEXAGENT_PHASE1_WIF_PROVIDER` | `projects/287835767854/locations/global/workloadIdentityPools/lexagent-smoke/providers/github-phase1` | Keep same |
| `LEXAGENT_PHASE1_READY` | `false` | Set `true` **only** during single approved live run, then reset to `false` |
| `LEXAGENT_PHASE1_AUTHORIZED_SHA` | *(leave empty / blank)* | Set to exact 40-char `<REVIEWED_SHA>` during single approved live run, then clear |

*(Also keep `LEXAGENT_SMOKE_READY` unset or `false`.)*

---

## 3. iPhone-Friendly Credential-Binding Procedure (Zero Exposure)

The GitHub integration token receives HTTP `403` on environment secrets/variables; the owner must bind the secret directly in GitHub UI. **Never paste the API key in chat, Notes, commits, or logs.**

1. Open [Cloud Credentials (`gen-lang-client-0205198126`)](https://console.cloud.google.com/apis/credentials?project=gen-lang-client-0205198126&utm_source=antigravity) in iPhone Safari.
2. Locate **`lexagent-isolated-smoke-key`** (`projects/287835767854/locations/global/keys/63022f13-baaa-48b2-995e-9516217f4976`, restricted strictly to `generativelanguage.googleapis.com`).
3. Tap **Show key** → **Copy**.
4. Open [GitHub Environment `lexagent-isolated-smoke`](https://github.com/ishadarinag3-png/lexagent-ai/settings/environments) → select **`lexagent-isolated-smoke`** → **Environment secrets** → **Add environment secret**.
5. Name: **`LEXAGENT_SMOKE_GEMINI_API_KEY`** → Paste key → **Add secret**.
6. Clear your iPhone clipboard immediately (copy a single space or word) and close the Google Cloud key modal.

---

## 4. Verified Least-Privilege IAM & Dedicated `github-phase1` WIF Provider

Live read-only check (`2027-01-02T07:07Z`) confirmed on **`gen-lang-client-0205198126` (`287835767854`)**:
- **Billing**: `billingEnabled: false`, `billingAccountName: ""` (unlinked).
- **Project IAM policy (complete)**:
  - `roles/owner` → `user:BabbuShergill73@gmail.com`
  - `projects/gen-lang-client-0205198126/roles/lexagentSmokeReadOnly` (`stage: GA`, **only** `apikeys.keys.lookup`, `resourcemanager.projects.get`) → `serviceAccount:lexagent-smoke-reader@gen-lang-client-0205198126.iam.gserviceaccount.com`
- **Persistent SA keys**: `[]` (zero).
- **SA IAM policy**: `roles/iam.workloadIdentityUser` → `principalSet://iam.googleapis.com/projects/287835767854/locations/global/workloadIdentityPools/lexagent-smoke/attribute.repository_id/1513476393` (effective token minting is tightly gated by the 8-conjunct `attributeCondition` on each OIDC provider).
- **Existing provider**: `github-review` (`ACTIVE`, pinned to `chief-cloud-agent.yml@refs/heads/review/controlled-civil-activation-20270101`) — **untouched**.
- **Dedicated provider `github-phase1`**: **NOT created yet** (requires separate owner IAM approval).

### Exact `github-phase1` Creation Command (NOT Executed)

```bash
gcloud iam workload-identity-pools providers create-oidc "github-phase1" \
  --project="gen-lang-client-0205198126" \
  --billing-project="gen-lang-client-0205198126" \
  --location="global" \
  --workload-identity-pool="lexagent-smoke" \
  --display-name="GH lexagent-ai phase1" \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository_id=assertion.repository_id" \
  --attribute-condition="assertion.repository_id == '1513476393' && assertion.repository_owner_id == '328594058' && assertion.ref == 'refs/heads/review/controlled-civil-activation-20270101' && assertion.event_name == 'workflow_dispatch' && assertion.workflow_ref == 'ishadarinag3-png/lexagent-ai/.github/workflows/phase1-live-activation.yml@refs/heads/review/controlled-civil-activation-20270101' && assertion.environment == 'lexagent-isolated-smoke' && assertion.actor_id == '328594058' && assertion.run_attempt == '1'" \
  --quiet
```

**Rollback (`github-phase1` only; leaves `github-review` untouched):**
```bash
gcloud iam workload-identity-pools providers delete "github-phase1" \
  --project="gen-lang-client-0205198126" --billing-project="gen-lang-client-0205198126" \
  --location="global" --workload-identity-pool="lexagent-smoke" --quiet
```

---

## 5. Security Audit: Concurrency, Atomic Token Reservation & Replay Prevention

| Control | Mechanism | Hardening Verified in This Sprint |
| --- | --- | --- |
| **Concurrent dispatch** | `concurrency: lexagent-phase1-isolated` (`cancel-in-progress: false`) **+** API scan for any other active `phase1_live` run (`queued`/`in_progress`/`waiting`/`pending`/`requested`) | Serializes `preflight` and `phase1_live`; blocks duplicate active dispatches |
| **Replay prevention** | `run_attempt == 1`, commit-bound `LEXAGENT_PHASE1_AUTHORIZED_SHA == inputs.expected_sha`, `EXPECTED_SHA == GITHUB_SHA`, paginated `workflow_dispatch` scan (up to 1,000 runs, fails closed if `total_count > 1000`) | **Hardened**: removed `&branch=` filter so replays on *any* branch are scanned; added explicit `HTTPError`/exception fail-closed catches without leaking `GH_TOKEN` |
| **Atomic token reservation** | `SharedBudgetGuard(3, 10_000)` with `threading.Lock` + SQLite transactional `usage_ledger` reservation + post-call `daily_usage()["total_tokens"] >= 10_000` halt after Agent 1 & Agent 2 | **Hardened**: added `SharedBudgetGuard.reconcile(est, actual)` wired via `ModelRouter.shared_reconcile` (incl. `thoughtsTokenCount`, never refunds below estimate) and surfaced `tokens_actual` in `phase1_receipt.json` |
| **Thinking config & headroom** | Verified in `gemini-api` MCP docs (`thinking.md`): `gemini-3.5-flash-lite` supports `minimal, low, medium, high` | Tightened Agent 3 prompt to carry compact `ledger_at_agent2_check` + live `ledger_after_agent2`; max ASCII byte-estimate across 3 calls = **`7,315 / 10,000`** (`2,685` headroom) |
| **Reset marker honesty** | `phase1_receipt.json` & `phase1_reset_marker.json` emit `readiness_reset_verified: false` | Local marker is explicitly labelled reminder-only — NOT proof GitHub variables were reset |

---

## 6. Zero-Generation Preflight Execution Package (`0` Tokens, ₹0)

- **Trigger**: [Workflow `phase1-live-activation.yml`](https://github.com/ishadarinag3-png/lexagent-ai/actions/workflows/phase1-live-activation.yml) → **Run workflow**:
  - Branch: `review/controlled-civil-activation-20270101`
  - `mode`: **`preflight`**
  - `expected_sha`: **`<REVIEWED_SHA>`** (40-char lowercase hex matching promoted branch HEAD)
- **Approve environment gate**: `lexagent-isolated-smoke`.
- **Checks executed (zero `generateContent` calls)**: WIF short-lived 300s read-only access token, `keys:lookupKey` confirming key belongs to `projects/287835767854/locations/global`, `billingInfo` confirming `billingEnabled: false` and `billingAccountName: ""`, and `GET /v1beta/models/gemini-3.5-flash-lite` confirming `"generateContent"` support.
- **Expected passing artifact** (`phase1-preflight-<run_id>`, retained 30 days):
  ```json
  {
    "ok": true,
    "mode": "preflight",
    "status": "preflight_passed_zero_generation",
    "billing_enabled": false,
    "billing_account_name": "",
    "key_parent_verified": true,
    "wif_readonly_token_verified": true,
    "model": "gemini-3.5-flash-lite",
    "generation_requests_attempted": 0,
    "tokens_used": 0
  }
  ```

---

## 7. Reconciled Muse RAG & Colab GPU Compatibility

- **Muse PR #51 Sprint 10 merged cleanly** (`c190d5432f9084d435fb2c5753088adbe6de5f41`, CI [run 53251406289](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53251406289) = `success`, zero file overlap): includes `lexagent/civil_adapter.py`, `lexagent/reliability_sprint10.py` downgrade-only runtime safeguard layer, Sprint 10 dev/challenge/500-claim snapshots, and parity tests.
- **Google Colab GPU multilingual embedding compatibility added**: [`lexagent/colab_embeddings.py`](../lexagent/colab_embeddings.py) + [`docs/COLAB-GPU-EMBEDDING-CHECKPOINT-GUIDE.md`](./COLAB-GPU-EMBEDDING-CHECKPOINT-GUIDE.md) (stdlib-only, resumable `pending_chunks`, E5 `query:`/`passage:` prefixing, L2/NaN/dims validation, WAL-safe Drive checkpoints with SHA-256 + `PRAGMA integrity_check`, safe restore refusing corrupt backups, and embedding-only return import preserving operational tables, `publication_allowed=False`).

---

## 8. Single Consolidated Owner Approval Checklist

Approve/complete once in order (no live Phase 1 call runs until item 8):

- [ ] **1. Bind secret on iPhone** (Section 3): save `LEXAGENT_SMOKE_GEMINI_API_KEY` in [`lexagent-isolated-smoke`](https://github.com/ishadarinag3-png/lexagent-ai/settings/environments) and clear clipboard.
- [ ] **2. Set 6 Actions variables** (Section 2): leave `LEXAGENT_PHASE1_READY=false` and `LEXAGENT_PHASE1_AUTHORIZED_SHA` blank at [Actions Variables](https://github.com/ishadarinag3-png/lexagent-ai/settings/variables/actions).
- [ ] **3. Check remaining free-tier quota** (API-unreadable on unlinked project): [Google AI Studio Rate Limits](https://aistudio.google.com/rate-limit).
- [ ] **4. Approve IAM (`github-phase1` provider only)**: reply approving the Section 4 `gcloud ... create-oidc "github-phase1"` command (`github-review` untouched).
- [ ] **5. Approve 1-file workflow registration**: review & approve merging [Draft PR #53](https://github.com/ishadarinag3-png/lexagent-ai/pull/53) into `main` (workflow YAML only, zero app code).
- [ ] **6. Approve promoting reviewed commit `<REVIEWED_SHA>`** onto `review/controlled-civil-activation-20270101` (contains PR #52 runner/harness/router + workflow).
- [ ] **7. Run & review zero-generation preflight** (Section 6): confirm `phase1-preflight-<run_id>` shows `preflight_passed_zero_generation`, `generation_requests_attempted: 0`, `billing_enabled: false`.
- [ ] **8. Separate final Phase 1 live execution approval (after Step 7 passes)**: set `LEXAGENT_PHASE1_READY=true` and `LEXAGENT_PHASE1_AUTHORIZED_SHA=<REVIEWED_SHA>`, dispatch `mode=phase1_live` once (max 3 calls / 10,000 tokens across `chief-supervisor`, `resource-cost-manager`, `independent-auditor`, 0 retries, 0 fallback), approve environment gate once, inspect `phase1_receipt.json` (3 genuine provider receipts, handoffs, synthetic defect detection, actual token counts), then **immediately reset `LEXAGENT_PHASE1_READY=false` and clear `LEXAGENT_PHASE1_AUTHORIZED_SHA`**.
