# LexAgent AI — Sprint A05: Protected Phase 1 Workflow Approval Package

Date: **2027-01-02 UTC** · Branch: `feat/live-agent-cloud-readiness` (Draft **PR #52**)
Base commit: `a7412b0c3598cb25a8334cd2b5f2d890b1fc4058` (Sprint A04 CI [run 53247109617](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53247109617) = `success`)
Reconciled PR #51 head: `25d05ccbb0b62171e034ac07347954e6457b9c4e` (Sprint 08 CI [run 53246746983](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53246746983) = `success`)
Strict **₹0 additional expenditure** · **NO** live Gemini calls executed in Sprint A05 (`0/3` Phase 1 agents live; `0/21` total agents live) · **NO** production merge · **NO** deploy · **NO** Cloud Run / Firestore / website / schedule changes · `publication_allowed=false` · `real_dispatch_enabled=false`.

---

## 1. What Sprint A05 Resolved (No Duplicate Prep Modules)

- **Protected Phase 1 workflow added**: [`.github/workflows/phase1-live-activation.yml`](../.github/workflows/phase1-live-activation.yml)
  - Separate from `chief-cloud-agent.yml` so existing `isolated-smoke` invariants (`test_isolated_wif_workflow.py`: single `id-token: write` job, zero `pip install`) remain **100% intact**.
  - `workflow_dispatch` only (zero `schedule:`, `cron:`, `push:`, `pull_request:`).
  - Preserves ALL restrictions: public repo `ishadarinag3-png/lexagent-ai`, branch `refs/heads/review/controlled-civil-activation-20270101`, `github.actor == github.repository_owner`, `github.run_attempt == 1`, `environment: lexagent-isolated-smoke`, pinned `google-github-actions/auth@9f7340860df7cdfaba9f643d21e26ff0024a5e77` (`300s`, `create_credentials_file: false`, `export_environment_variables: false`, read-only scopes).
  - **Zero broad/privileged credentials**: references ONLY `secrets.LEXAGENT_SMOKE_GEMINI_API_KEY` (no `LEXAGENT_OWNER_TOKEN`, `LEXAGENT_WORKER_TOKEN`, or `GEMINI_API_KEY`); zero `contents: write` or `actions: write`.
  - **Immutable commit binding**: requires 40-char `inputs.expected_sha == github.sha` and checks out `ref: ${{ inputs.expected_sha }}`.
  - **Single-use replay guard**: `phase1-live` uses read-only `actions: read` to reject any second `phase1_live @ <expected_sha>` run for the same immutable commit.
  - **Two modes**: `preflight` (default, zero generation requests, stdlib only) and `phase1_live` (gated additionally by `vars.LEXAGENT_PHASE1_READY == 'true'`).
- **Protected WIF CLI runner added**: [`scripts/phase1-wif-runner.py`](../scripts/phase1-wif-runner.py)
  - `--mode preflight`: verifies `confirm-free-gemini.py` (`keys:lookupKey` + `billingInfo`) and `GET /v1beta/models/gemini-3.5-flash-lite` metadata with **0 generation calls / 0 tokens**.
  - `--mode live`: invokes existing `lexagent/phase1_activation.py` (`run_phase1_controlled`) with thread-safe atomic `SharedBudgetGuard(max_calls=3, max_tokens=10_000)`, zero retries, zero fallback, pinned `gemini-3.5-flash-lite`, emergency-stop preflight, synthetic defect detection, and mandatory `phase1_reset_marker.json` written inside `finally`.
- **Direct GitHub workflow link** *(visible in Actions UI once committed onto `main` or approved dispatch ref)*:
  `https://github.com/ishadarinag3-png/lexagent-ai/actions/workflows/phase1-live-activation.yml`

---

## 2. Live Verification Snapshot (Verified `2027-01-02T04:23Z`)

- **Project `gen-lang-client-0205198126` (`287835767854`)**: `billingEnabled: false`, `billingAccountName: ""`.
- **Restricted API key**: `projects/287835767854/locations/global/keys/63022f13-baaa-48b2-995e-9516217f4976` → `apiTargets: [{"service": "generativelanguage.googleapis.com"}]`.
- **Existing WIF provider `github-review`**: `ACTIVE`, pinned strictly to `chief-cloud-agent.yml@refs/heads/review/controlled-civil-activation-20270101` (untouched).
- **GitHub env secret binding**: `GET /environments/lexagent-isolated-smoke/secrets` still returns **HTTP `403 Forbidden`** to this token; `LEXAGENT_SMOKE*` / `LEXAGENT_PHASE1*` repo variables remain **`[]`** (unset).
- **Free-tier quota API**: `serviceusage.googleapis.com` is `SERVICE_DISABLED` on `gen-lang-client-0205198126` (left disabled; Service Usage also does not expose dynamic AI Studio remaining RPM/RPD counters). Owner check required at [Google AI Studio Rate Limits](https://aistudio.google.com/rate-limit).

---

## 3. Exact Owner Approval Package (NOT Executed)

### Step A — Create dedicated second WIF provider `github-phase1` (no wildcard, leaves `github-review` untouched)

```bash
PROJECT_ID="gen-lang-client-0205198126"
POOL_ID="lexagent-smoke"

gcloud iam workload-identity-pools providers create-oidc "github-phase1" \
  --project="${PROJECT_ID}" \
  --billing-project="${PROJECT_ID}" \
  --location="global" \
  --workload-identity-pool="${POOL_ID}" \
  --display-name="GH lexagent-ai phase1" \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository_id=assertion.repository_id" \
  --attribute-condition="assertion.repository_id == '1513476393' && assertion.repository_owner_id == '328594058' && assertion.ref == 'refs/heads/review/controlled-civil-activation-20270101' && assertion.event_name == 'workflow_dispatch' && assertion.workflow_ref == 'ishadarinag3-png/lexagent-ai/.github/workflows/phase1-live-activation.yml@refs/heads/review/controlled-civil-activation-20270101' && assertion.environment == 'lexagent-isolated-smoke' && assertion.actor_id == '328594058' && assertion.run_attempt == '1'" \
  --quiet
```

**Rollback (`github-phase1` only):**
```bash
gcloud iam workload-identity-pools providers delete "github-phase1" \
  --project="gen-lang-client-0205198126" --billing-project="gen-lang-client-0205198126" \
  --location="global" --workload-identity-pool="lexagent-smoke" --quiet
```

### Step B — Configure GitHub environment secret & non-secret repo variables (Owner GitHub UI)
1. In **Settings → Environments → `lexagent-isolated-smoke` → Environment secrets**, add:
   - `LEXAGENT_SMOKE_GEMINI_API_KEY` = key string of `projects/287835767854/locations/global/keys/63022f13-baaa-48b2-995e-9516217f4976` (from [Cloud Credentials Console](https://console.cloud.google.com/apis/credentials?project=gen-lang-client-0205198126&utm_source=antigravity)).
2. In **Settings → Secrets and variables → Actions → Variables**, add:
   - `LEXAGENT_SMOKE_PROJECT_NUMBER` = `287835767854`
   - `LEXAGENT_SMOKE_MODEL` = `gemini-3.5-flash-lite`
   - `LEXAGENT_SMOKE_WIF_SERVICE_ACCOUNT` = `lexagent-smoke-reader@gen-lang-client-0205198126.iam.gserviceaccount.com`
   - `LEXAGENT_PHASE1_WIF_PROVIDER` = `projects/287835767854/locations/global/workloadIdentityPools/lexagent-smoke/providers/github-phase1`
   - `LEXAGENT_PHASE1_READY` = `false` *(leave `false` during preflight!)*

### Step C — Promote reviewed immutable commit onto `review/controlled-civil-activation-20270101` *(and default branch `main` only if approved so GitHub Actions UI lists `workflow_dispatch`)*
- Record the exact 40-char SHA `<REVIEWED_SHA>`.

### Step D — Run Zero-Generation Preflight First
- Dispatch [`phase1-live-activation.yml`](https://github.com/ishadarinag3-png/lexagent-ai/actions/workflows/phase1-live-activation.yml) on branch `review/controlled-civil-activation-20270101` with:
  - `mode`: `preflight`
  - `expected_sha`: `<REVIEWED_SHA>`
- Approve the `lexagent-isolated-smoke` environment prompt. Confirm artifact `phase1-preflight-<run_id>` reports `preflight_passed_zero_generation`, `generation_requests_attempted: 0`, `billing_enabled: false`, `key_parent_verified: true`.

### Step E — Separately Authorize Single Phase 1 Live Run (`<=3` calls, `<=10,000` tokens)
1. Confirm remaining free-tier quota in [Google AI Studio Rate Limits](https://aistudio.google.com/rate-limit).
2. Set `LEXAGENT_PHASE1_READY=true` immediately before dispatch.
3. Dispatch `phase1-live-activation.yml` on `review/controlled-civil-activation-20270101` with `mode=phase1_live` and `expected_sha=<REVIEWED_SHA>`, approve environment prompt once.
4. **Immediately set `LEXAGENT_PHASE1_READY=false`** right after completion or failure (workflow holds no `actions: write` permission, so manual variable reset is mandatory; replay guard also blocks re-running `<REVIEWED_SHA>`).

---

## 4. Exact Remaining Blockers

1. **Owner-side GitHub UI setup**: `LEXAGENT_SMOKE_GEMINI_API_KEY` secret and 5 non-secret repo Actions variables cannot be read or written by this integration token (HTTP `403` on environment secrets).
2. **WIF provider for `phase1-live-activation.yml`**: Dedicated provider `github-phase1` (Step A) must be approved/created because existing `github-review` strictly pins `chief-cloud-agent.yml`.
3. **Branch / UI registration**: Reviewed immutable commit containing `phase1-live-activation.yml` and `scripts/phase1-wif-runner.py` must be promoted to `review/controlled-civil-activation-20270101` (and `main` for GitHub UI `workflow_dispatch` discovery — requires explicit merge approval).
4. **AI Studio free-tier quota check**: Must be viewed directly by owner in AI Studio console (`serviceusage.googleapis.com` intentionally not enabled).
5. **Atomic variable reset caveat**: Least-privilege `GITHUB_TOKEN` has no `actions: write` permission, so post-run `LEXAGENT_PHASE1_READY=false` requires owner action (mitigated by `phase1_reset_marker.json` + read-only `actions: read` replay guard per immutable SHA).
6. **Separate D2/Phase 1 live execution sign-off** after Step D preflight succeeds.
