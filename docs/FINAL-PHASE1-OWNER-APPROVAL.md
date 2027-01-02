# Final Phase 1 Owner Approval Checklist (Minimal, ₹0)

Date: **2027-01-02 UTC** · Draft **PR #52** (`feat/live-agent-cloud-readiness`, base `393b781`, reconciled with PR #51 Sprint 09 `9766a3b1153c93e102af62d0e0e67e7bd2d9d1b0`, CI [run 53248393669](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53248393669) = `success`).
**No IAM change, merge, deploy, or live Gemini call was executed.** `publication_allowed=false` · `real_dispatch_enabled=false` · Live Phase 1 agents: **`0/3`** (`0/21` total).

---

## 1. Workflow Audit Findings & Fixes Applied

| Area | Gap Found | Fix Applied |
| --- | --- | --- |
| **Stale readiness flag** | Reusable `LEXAGENT_PHASE1_READY=true` could authorize a newer SHA if owner forgot to reset it | Added commit-bound **`LEXAGENT_PHASE1_AUTHORIZED_SHA == inputs.expected_sha`** in workflow `if:`, shell check, `scripts/phase1-wif-runner.py`, and `lexagent/phase1_activation.py` (`preflight` also warns when `READY=true`) |
| **Local reset marker honesty** | Marker alone must never look like proof of GitHub reset | Both `phase1_receipt.json` and `phase1_reset_marker.json` explicitly set **`readiness_reset_verified: false`** with plain notice; workflow summary warns owner to reset BOTH variables |
| **Replay pagination** | First-page `per_page=100` check could miss older runs past 100 | Paginates up to 10 pages (`1,000` runs) and **fails closed** if `total_count > 1000`, incomplete, or API errors |
| **Concurrent dispatch** | Double-click dispatch could queue/race | `concurrency: lexagent-phase1-isolated` (`cancel-in-progress: false`) **plus** explicit check blocking any other active `phase1_live` run (`queued`/`in_progress`/`waiting`/`pending`/`requested`) |
| **Token budget ceiling** | Pre-call estimate alone could miss post-call tokenizer spike | `SharedBudgetGuard(3 calls, 10,000 tokens)` pre-call **plus** post-call actual `total_tokens >= 10_000` halt after Agent 1 and Agent 2 |
| **Immutable commit binding** | Already enforced | `expected_sha` (40-char hex) == `GITHUB_SHA` checked before OIDC token mint + `actions/checkout` pins `ref: ${{ inputs.expected_sha }}` |

---

## 2. Can We Register `workflow_dispatch` Without Merging Full PR #52 into `main`?

**Yes.** GitHub Actions requires a workflow file to exist on the default branch (`main`) for `workflow_dispatch` triggers ([GitHub Docs](https://docs.github.com/actions/managing-workflow-runs/manually-running-a-workflow)). You do **NOT** need to merge full PR #52:
- **Recommended minimal path (not executed):** After owner approval, open a **1-file workflow-only PR** to `main` adding *only* `.github/workflows/phase1-live-activation.yml` (zero backend/frontend/app code). Both jobs require `ref == 'refs/heads/review/controlled-civil-activation-20270101'` and `expected_sha == github.sha`, so nothing can execute on `main`.
- Separately promote the reviewed immutable commit (containing `.github/workflows/phase1-live-activation.yml`, `scripts/phase1-wif-runner.py`, `lexagent/phase1_activation.py`, and `lexagent/model_router.py`) onto `review/controlled-civil-activation-20270101`.

---

## 3. Verified Least-Privilege IAM (Read-Only Live Check `2027-01-02T04:50Z`)

- **Project**: `gen-lang-client-0205198126` (`287835767854`) → **`billingEnabled: false`**, **`billingAccountName: ""`**.
- **Project IAM policy** (complete):
  - `roles/owner` → `user:BabbuShergill73@gmail.com`
  - `projects/gen-lang-client-0205198126/roles/lexagentSmokeReadOnly` (`apikeys.keys.lookup`, `resourcemanager.projects.get` **only**) → `serviceAccount:lexagent-smoke-reader@gen-lang-client-0205198126.iam.gserviceaccount.com`
- **Persistent SA keys**: `[]` (zero).
- **Existing WIF provider**: `github-review` (`ACTIVE`, pinned to `chief-cloud-agent.yml@refs/heads/review/controlled-civil-activation-20270101`) — **preserved unchanged**.
- **Restricted API key**: `projects/287835767854/locations/global/keys/63022f13-baaa-48b2-995e-9516217f4976` (`apiTargets: ["generativelanguage.googleapis.com"]`).

### Dedicated `github-phase1` WIF Provider Command (NOT Executed — Separate Approval Required)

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

## 4. Minimal iPhone-Friendly Owner Checklist & Direct Links

1. **Copy restricted API key string** (do not paste in chat):
   [Cloud Credentials (`gen-lang-client-0205198126`)](https://console.cloud.google.com/apis/credentials?project=gen-lang-client-0205198126&utm_source=antigravity) → key **`lexagent-isolated-smoke-key`** (`63022f13-baaa-48b2-995e-9516217f4976`).
2. **Add environment secret `LEXAGENT_SMOKE_GEMINI_API_KEY`**:
   [GitHub Environment `lexagent-isolated-smoke`](https://github.com/ishadarinag3-png/lexagent-ai/settings/environments) → Environment secrets → Add `LEXAGENT_SMOKE_GEMINI_API_KEY`.
3. **Add 6 non-secret repo Actions variables** *(leave `READY=false` and `AUTHORIZED_SHA` blank for preflight)*:
   [GitHub Actions Variables](https://github.com/ishadarinag3-png/lexagent-ai/settings/variables/actions)
   - `LEXAGENT_SMOKE_PROJECT_NUMBER` = `287835767854`
   - `LEXAGENT_SMOKE_MODEL` = `gemini-3.5-flash-lite`
   - `LEXAGENT_SMOKE_WIF_SERVICE_ACCOUNT` = `lexagent-smoke-reader@gen-lang-client-0205198126.iam.gserviceaccount.com`
   - `LEXAGENT_PHASE1_WIF_PROVIDER` = `projects/287835767854/locations/global/workloadIdentityPools/lexagent-smoke/providers/github-phase1`
   - `LEXAGENT_PHASE1_READY` = `false`
   - `LEXAGENT_PHASE1_AUTHORIZED_SHA` = *(empty until separate live execution approval)*
4. **Approve IAM creation of `github-phase1`** (Section 3 command above; zero impact on `github-review`).
5. **Approve 1-file workflow-only registration on `main`** + promote reviewed commit `<REVIEWED_SHA>` to `review/controlled-civil-activation-20270101`.
6. **Run zero-generation WIF preflight** (no live Gemini call):
   [Actions Workflow `phase1-live-activation.yml`](https://github.com/ishadarinag3-png/lexagent-ai/actions/workflows/phase1-live-activation.yml) → Run workflow → branch `review/controlled-civil-activation-20270101`, `mode=preflight`, `expected_sha=<REVIEWED_SHA>` → approve `lexagent-isolated-smoke`.
7. **Check remaining free-tier quota** (not readable via CLI/API):
   [Google AI Studio Rate Limits](https://aistudio.google.com/rate-limit).
8. **Separate live-execution approval (only after Step 6 passes):** Set `LEXAGENT_PHASE1_READY=true` and `LEXAGENT_PHASE1_AUTHORIZED_SHA=<REVIEWED_SHA>`, dispatch `mode=phase1_live` once, approve environment prompt once, then **immediately reset `LEXAGENT_PHASE1_READY=false` and clear `LEXAGENT_PHASE1_AUTHORIZED_SHA`**.
