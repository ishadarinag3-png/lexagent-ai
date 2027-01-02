# LexAgent AI — Sprint A02: Secure Zero-Cost Activation Package

Date: **2027-01-02 UTC** · Branch: `feat/live-agent-cloud-readiness` (Draft **PR #52**)
Base commit: `40ca834c2ee70170514e1424de948032800a91a9` · Reconciled with PR #51: `522b85cca85a03035863d434cdadd012d75117a5` (Sprint 04, CI green)
Strict **₹0 additional expenditure** · **NO** production merge · **NO** deployment · **NO** billing changes · **NO** IAM changes · **NO** `gcloud services enable` · **NO** credential changes · **NO** live Gemini API calls · **NO** schedule resumption · `publication_allowed=false` · **Live verified LLM agents: `0/21`**.

---

## 1. Parallel Development Reconciliation (Priority 1)

| Ref | Commit | CI Status | Integration Decision |
| --- | --- | --- | --- |
| PR #52 base (`feat/live-agent-cloud-readiness`) | `40ca834c2ee70170514e1424de948032800a91a9` | [success (run 53242477527)](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53242477527) | Preserved intact |
| PR #51 Sprint 04 (`feat/agentic-hybrid-graphrag-integration`) | `522b85cca85a03035863d434cdadd012d75117a5` | [success (run 53241882993)](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53241882993) | **Merged cleanly** (`ee69101`) — **0 overlapping files** |
| PR #51 Sprint 05 (`feat/agentic-hybrid-graphrag-integration`) | `f8003df85407ce9202c66ab03280ae78d2b718c6` | [failure (run 53243260353)](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53243260353) | **Intentionally held out** — see note below |

**Why Sprint 05 (`f8003df`) was held out (single-writer ownership preserved):**
- File overlap check (`522b85c..f8003df` vs `4cf4d76..40ca834`) is empty, so there is no merge conflict.
- However, GitHub CI run `53243260353` on `f8003df` failed (`649 passed, 1 failed, 1 skipped, 3 subtests passed`): `tests/test_pilot500_sprint05.py::test_verbatim_vs_manuscript_lines` (line 73) skips missing external manuscript files via `if not p.exists(): continue` and then fails `assert checked >= 490` (`assert 0 >= 490`).
- Rather than editing Muse's test file across lanes, PR #52 is pinned to the latest **CI-green** PR #51 head (`522b85c`) until the owning lane adds a clean skip/presence guard for absent external manuscripts.

**Sprint 04 Codex-lane proposal reconciliation:**
- Reviewed `docs/AGENT-LIVE-BLOCKERS-SPRINT04.md` and `docs/CHIEF-APPROVAL-MAPPING-PROPOSAL-SPRINT04.md` imported from `522b85c`.
- Sprint A01 (`40ca834`) had already implemented `TaskQueue.enqueue(requires_approval=True)` approval-row parity and task-kind `ACTION_APPROVAL_MAP`, **but** natural-language instructions producing read-only `task_kind`s (e.g., `"deploy the website to production"` → `devops_readiness`) were **not yet stamped**.
- Sprint A02 closes that exact gap in `lexagent/chief.py` with `_APPROVAL_INTENTS`, `_clause_requests_action`, `_approval_stamp`, and import-time drift check `_validate_approval_intents` covering all **12** registry `requires_approval_for` actions across all **21** agents (Section 6).

---

## 2. Read-Only Billing Investigation: `intelligent-cosine-kghtt` (Priority 2)

All checks below were strictly read-only. No billing, resource, or IAM setting was modified.

### Verified facts (direct `gcloud` output)

- **Project**: `intelligent-cosine-kghtt` (number `626961294297`), created `2026-09-04T15:06:46.455Z`, parent folder `785001410739`, labels `{firebase: enabled, firebase-core: disabled}`.
- **Effective system tags**:
  - `google/system:managedBy/GCP-SaaS` (project `761204549127`) — **definitive Google-managed Starter Tier classification**.
  - `433637338589/gcp-product/easy_apis`
  - `433637338589/gcp-environment/prod`
  - `google/system:ai-builder-preferred-region/asia-southeast1`
- **`billingInfo`**: `billingEnabled: true`, `billingAccountName: "billingAccounts/01A4EE-6BA0E2-DF82BA"`.
- **User-accessible billing accounts** (`gcloud billing accounts list`): `[]` (empty — caller has **zero** customer-owned billing accounts).
- **Cloud Run service `lexagent-ai`** (`asia-southeast1`, latest ready revision `lexagent-ai-00016-tkc`):
  - `run.googleapis.com/maxScale: "1"`, `cpu: "1000m"`, `memory: "512Mi"`, `startup-cpu-boost: "false"`, `execution-environment: gen2`.
  - Source archive bucket: `gs://run-sources-626961294297-ift-asia-southeast1/services/lexagent-ai/app.tar.gz#1798696457661331` (`-ift-` indicates Google Starter Tier managed backing infrastructure).
  - Public service URLs: `https://lexagent-ai-626961294297.asia-southeast1.run.app`, `https://lexagent-ai-yx4bttgxnq-as.a.run.app`.
- **Firestore databases** (10 `FIRESTORE_NATIVE` databases in `asia-southeast1`):
  - **Only** `ai-studio-compsciacademy-b7e3c740-ee20-46fc-b6ea-318fe43911e6` holds **`freeTier: true`**.
  - **`lexagent-ai-db`** (created `2026-12-27T08:00:04.652265Z`) has **`freeTier: false`**, `DELETE_PROTECTION_DISABLED`, `POINT_IN_TIME_RECOVERY_DISABLED`.
  - All other 8 AI Studio databases also show `freeTier: false`.

### Conclusion & honest API limitations

- **Classification**: `intelligent-cosine-kghtt` is **Google-managed Starter Tier sandbox backing** (`GCP-SaaS`, `easy_apis`, `-ift-` source bucket, zero user-accessible billing accounts) — **not** an ordinary user-billed account.
- **Important upgrade caveat**: Because `lexagent-ai-db` has `freeTier: false` (the single free-tier Firestore slot is already occupied by `ai-studio-compsciacademy-b7e3c740-ee20-46fc-b6ea-318fe43911e6`), upgrading `intelligent-cosine-kghtt` to a customer billing account would make `lexagent-ai-db` potentially billable above free allowances. **Keep Starter Tier; never upgrade without reviewing Firestore usage first.**
- **What could NOT be read via API**: Actual invoices, promotional credits, Cloud Run SKU charges, and Firestore charges on `billingAccounts/01A4EE-6BA0E2-DF82BA` cannot be retrieved via CLI/API because the caller lacks `billing.accounts.describe` and `billingbudgets.googleapis.com` is `SERVICE_DISABLED` on this project. Do **not** run `gcloud services enable` on Starter Tier. Owner may manually verify in Cloud Billing Console if desired (`https://console.cloud.google.com/billing?project=intelligent-cosine-kghtt&utm_source=antigravity`).

---

## 3. Dedicated Gemini Project & Credential-Binding Evidence (Priority 3)

### Project `gen-lang-client-0205198126` (number `287835767854`, "Default Gemini Project")

| Check | Live Verified State | Status |
| --- | --- | --- |
| `billingEnabled` | `false` (`gcloud billing projects describe`) | CONFIRMED |
| `billingAccountName` | `""` (completely unlinked) | CONFIRMED |
| Effective system tags | Empty (not Starter Tier) | CONFIRMED |
| Enabled APIs (full list) | **Only `generativelanguage.googleapis.com`** | CONFIRMED |
| `apikeys.googleapis.com` | Not enabled (`SERVICE_DISABLED`) | NOT ENABLED (needs approval) |
| `iam.googleapis.com` / `iamcredentials.googleapis.com` / `sts.googleapis.com` | Not enabled | NOT ENABLED (needs approval) |
| `cloudbilling.googleapis.com` / `cloudresourcemanager.googleapis.com` | Not enabled | NOT ENABLED (needs approval) |
| Dedicated API key binding (`keys:lookupKey`) | Not verifiable while `apikeys.googleapis.com` is disabled and key is absent | **MISSING** |
| API key restriction (Generative Language API only) | Not verifiable yet | **MISSING** |
| Available free-tier model identifiers (`/v1beta/models`) | Not queried (no live API calls authorized) | **MISSING** |
| No paid fallback in code | Verified: `ModelRouter` blocks `paid_blocked`, `paid`, `unverified_blocked_under_zero_budget` (incl. `gemini-4-helium`), and `cost_per_1k_inr > 0` under `free_tier_only=True`; `confirm-free-gemini.py` blocks `GOOGLE_API_KEY`, Vertex AI, and custom base URLs | CONFIRMED |

### GitHub repository & redacted secret/variable audit

- **Repository**: `ishadarinag3-png/lexagent-ai` (`id=1513476393`, owner `ishadarinag3-png`, `owner_id=328594058`, **`visibility=public`**, `private=false`, default branch `main`).
  - Because the repo is public, zero secrets, client PII, or unapproved data may ever be committed or logged.
- **Protected environment**: `lexagent-isolated-smoke` (`id=32879318680`):
  - `can_admins_bypass: false`
  - `required_reviewers: ["ishadarinag3-png"]` (`prevent_self_review: false` — single owner)
  - `custom_branch_policies: true`, **only allowed branch**: `review/controlled-civil-activation-20270101`
  - Environment `/secrets` and `/variables` endpoints return **HTTP 403** (`Resource not accessible by integration`) to this session's token — existence/values cannot be read here.
- **Repository secret *names* (values never inspected or printed)**: `CLPA_REPO_READ_TOKEN`, `GEMINI_API_KEY`, `LEXAGENT_GITHUB_DISPATCH_TOKEN`, `LEXAGENT_OWNER_TOKEN`, `LEXAGENT_WORKER_TOKEN`.
- **Repository variable *names* / non-secret values**: `LEXAGENT_APP_URL`, `LEXAGENT_WORKER_ID=gha-lexagent-worker`, `LEXAGENT_WORKER_TOKEN_EXPIRES_AT=2027-01-29T15:51:00Z`, `LEXAGENT_WORKER_TOKEN_HASH` (SHA-256 verifier). All `LEXAGENT_SMOKE_*` variables remain unset.
- **Workflow `GEMINI_API_KEY` audit**:
  - `daily-health-security.yml` (lines 34, 38) — `disabled_manually`, still references `secrets.GEMINI_API_KEY`.
  - `weekly-audit-report.yml` (line 33) — `disabled_manually`, still references `secrets.GEMINI_API_KEY`.
  - `daily-legal-research.yml` (line 38) — `disabled_manually`, already sets `GEMINI_API_KEY: ""`.
  - `staging-verify.yml` (line 115) — `active` (manual dispatch), references `secrets.GEMINI_API_KEY`.
  - `chief-cloud-agent.yml` (lines 87, 96) — `active` (manual dispatch, `main` only), references `secrets.GEMINI_API_KEY`.
  - `chief-cloud-agent.yml` (**line 184**, `isolated-smoke` job) — **already maps `GEMINI_API_KEY: ${{ secrets.LEXAGENT_SMOKE_GEMINI_API_KEY }}`** cleanly! No workflow mismatch exists.

---

## 4. Exact Minimum-Permission WIF IAM Approval Package (Priority 4 — NOT EXECUTED)

> **DO NOT RUN until Babbu separately approves Decision D3.** No IAM policy, service account, pool, provider, or API enablement has been executed. All flags below were verified against `gcloud --help` output in this session.

### Target project & numeric bindings

- Project ID / Number: **`gen-lang-client-0205198126` / `287835767854`** (`billingEnabled: false`, `billingAccountName: ""`).
- GitHub repo numeric ID: **`1513476393`**, owner ID: **`328594058`**, actor ID: **`328594058`**.
- Allowed branch (matches live `lexagent-isolated-smoke` deployment branch policy): **`review/controlled-civil-activation-20270101`**.
- Protected environment: **`lexagent-isolated-smoke`**.
- Workflow: `ishadarinag3-png/lexagent-ai/.github/workflows/chief-cloud-agent.yml@refs/heads/review/controlled-civil-activation-20270101`.

### Proposed commands (owner approval required before running)

```bash
PROJECT_ID="gen-lang-client-0205198126"
PROJECT_NUMBER="287835767854"
POOL_ID="lexagent-smoke"
PROVIDER_ID="github-review"
SA_NAME="lexagent-smoke-reader"
SA_EMAIL="${SA_NAME}@${PROJECT_ID}.iam.gserviceaccount.com"
ROLE_ID="lexagentSmokeReadOnly"

# 1. Enable ONLY the 6 APIs needed for keyless OIDC WIF + read-only key/billing verification.
#    (Billing remains UNLINKED; none of these attach a billing account.)
gcloud services enable \
  iam.googleapis.com \
  iamcredentials.googleapis.com \
  sts.googleapis.com \
  apikeys.googleapis.com \
  cloudbilling.googleapis.com \
  cloudresourcemanager.googleapis.com \
  --project="${PROJECT_ID}" --quiet

# 2. Create dedicated WIF pool (do NOT reuse any existing pool).
gcloud iam workload-identity-pools create "${POOL_ID}" \
  --project="${PROJECT_ID}" \
  --location="global" \
  --display-name="LexAgent Isolated Smoke WIF Pool" \
  --description="Dedicated OIDC pool for single-call free Gemini smoke verification" \
  --quiet

# 3. Create OIDC provider pinned with ALL 8 exact CEL conjuncts (zero wildcards).
gcloud iam workload-identity-pools providers create-oidc "${PROVIDER_ID}" \
  --project="${PROJECT_ID}" \
  --location="global" \
  --workload-identity-pool="${POOL_ID}" \
  --display-name="GitHub Actions lexagent-ai review branch" \
  --issuer-uri="https://token.actions.githubusercontent.com" \
  --attribute-mapping="google.subject=assertion.sub,attribute.repository_id=assertion.repository_id" \
  --attribute-condition="assertion.repository_id == '1513476393' && assertion.repository_owner_id == '328594058' && assertion.ref == 'refs/heads/review/controlled-civil-activation-20270101' && assertion.event_name == 'workflow_dispatch' && assertion.workflow_ref == 'ishadarinag3-png/lexagent-ai/.github/workflows/chief-cloud-agent.yml@refs/heads/review/controlled-civil-activation-20270101' && assertion.environment == 'lexagent-isolated-smoke' && assertion.actor_id == '328594058' && assertion.run_attempt == '1'" \
  --quiet

# 4. Create dedicated service account (NO service-account keys created).
gcloud iam service-accounts create "${SA_NAME}" \
  --project="${PROJECT_ID}" \
  --display-name="LexAgent Smoke Read-Only Verifier" \
  --quiet

# 5. Create custom least-privilege role: ONLY apikeys.keys.lookup + resourcemanager.projects.get.
gcloud iam roles create "${ROLE_ID}" \
  --project="${PROJECT_ID}" \
  --title="LexAgent Smoke Read-Only" \
  --description="Read-only lookupKey and project billingInfo check only" \
  --permissions="apikeys.keys.lookup,resourcemanager.projects.get" \
  --stage="GA" \
  --quiet

# 6. Bind the custom role to the SA on project gen-lang-client-0205198126 ONLY.
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="projects/${PROJECT_ID}/roles/${ROLE_ID}" \
  --quiet

# 7. Bind ONLY roles/iam.workloadIdentityUser on the SA to repo ID 1513476393 in pool lexagent-smoke.
gcloud iam service-accounts add-iam-policy-binding "${SA_EMAIL}" \
  --project="${PROJECT_ID}" \
  --role="roles/iam.workloadIdentityUser" \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${POOL_ID}/attribute.repository_id/1513476393" \
  --quiet
```

### Expected effects

- Enables 6 free control-plane/verification APIs on `gen-lang-client-0205198126` (`billingEnabled` stays `false`).
- Allows **only** the owner (`actor_id=328594058`) running `workflow_dispatch` attempt `1` of `chief-cloud-agent.yml` on branch `review/controlled-civil-activation-20270101` inside protected environment `lexagent-isolated-smoke` to mint a 300-second read-only access token (`create_credentials_file: false`, `export_environment_variables: false`).
- That token can **only** call `apikeys.googleapis.com/v2/keys:lookupKey` and `cloudbilling.googleapis.com/v1/projects/287835767854/billingInfo`. It has **no** Viewer/Editor/Owner, billing admin, Secret Manager, Firestore, Cloud Run, or API-key creation rights.
- Official IAM docs confirmed: `billing.projects.getBillingInfo` requires `resourcemanager.projects.get`; `apikeys.keys.lookupKey` requires `apikeys.keys.lookup`.

### Exact rollback procedure (if revoked or after smoke test)

```bash
PROJECT_ID="gen-lang-client-0205198126"
PROJECT_NUMBER="287835767854"
POOL_ID="lexagent-smoke"
PROVIDER_ID="github-review"
SA_EMAIL="lexagent-smoke-reader@${PROJECT_ID}.iam.gserviceaccount.com"
ROLE_ID="lexagentSmokeReadOnly"

gcloud iam service-accounts remove-iam-policy-binding "${SA_EMAIL}" \
  --project="${PROJECT_ID}" \
  --role="roles/iam.workloadIdentityUser" \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${POOL_ID}/attribute.repository_id/1513476393" \
  --quiet

gcloud projects remove-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="projects/${PROJECT_ID}/roles/${ROLE_ID}" \
  --quiet

gcloud iam service-accounts delete "${SA_EMAIL}" --project="${PROJECT_ID}" --quiet
gcloud iam roles delete "${ROLE_ID}" --project="${PROJECT_ID}" --quiet
gcloud iam workload-identity-pools providers delete "${PROVIDER_ID}" \
  --project="${PROJECT_ID}" --location="global" --workload-identity-pool="${POOL_ID}" --quiet
gcloud iam workload-identity-pools delete "${POOL_ID}" \
  --project="${PROJECT_ID}" --location="global" --quiet

# Optional: disable the 6 APIs again so only generativelanguage.googleapis.com remains enabled.
gcloud services disable \
  iam.googleapis.com \
  iamcredentials.googleapis.com \
  sts.googleapis.com \
  apikeys.googleapis.com \
  cloudbilling.googleapis.com \
  cloudresourcemanager.googleapis.com \
  --project="${PROJECT_ID}" --quiet
```

*(Note: deleting a WIF pool or custom role marks it soft-deleted in GCP for 30 days; binding removal takes effect immediately.)*

---

## 5. Single-Call Smoke-Test Approval Package (Priority 5 — NOT EXECUTED)

> **DO NOT RUN until Decisions D2 & D3 are separately approved and Section 4 + key binding succeed.**

- **Script**: `scripts/isolated-gemini-smoke.py` + `scripts/confirm-free-gemini.py` (invoked by `.github/workflows/chief-cloud-agent.yml` job `isolated-smoke`).
- **Environment variable mapping (verified at `chief-cloud-agent.yml:184`)**:
  - Secret in protected environment `lexagent-isolated-smoke`: **`LEXAGENT_SMOKE_GEMINI_API_KEY`** (dedicated key in project `287835767854`, restricted to Generative Language API only; never stored in code/PR/chat/logs).
  - Mapped inside job env to: **`GEMINI_API_KEY: ${{ secrets.LEXAGENT_SMOKE_GEMINI_API_KEY }}`**.
  - Repo Actions variables (non-secret; currently unset):
    - `LEXAGENT_SMOKE_PROJECT_NUMBER=287835767854`
    - `LEXAGENT_SMOKE_WIF_PROVIDER=projects/287835767854/locations/global/workloadIdentityPools/lexagent-smoke/providers/github-review`
    - `LEXAGENT_SMOKE_WIF_SERVICE_ACCOUNT=lexagent-smoke-reader@gen-lang-client-0205198126.iam.gserviceaccount.com`
    - `LEXAGENT_SMOKE_MODEL=gemini-3.5-flash-lite` *(only after confirming free-tier availability in AI Studio / `/v1beta/models`)*
    - `LEXAGENT_SMOKE_READY=true` *(set immediately before dispatch; reset to `false` immediately after!)*
- **Exact synthetic request**:
  - URL: `https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent`
  - Payload: `{"contents":[{"parts":[{"text":"Reply with exactly OK."}]}],"generationConfig":{"maxOutputTokens":16,"temperature":0}}`
  - Tools: **none** · Retries: **0** · Fallback: **none** · Redirects: **disabled** · Proxies: **disabled** · Legal data / PII: **none**.
  - Pass criterion: non-thought `parts[].text.strip() == "OK"`.
- **Two-step execution (after D2 + D3)**:
  1. Preflight (no Gemini call): dispatch `chief-cloud-agent.yml` on branch `review/controlled-civil-activation-20270101` with `mode=discover_models`, `run_id=cloud_isolated_gemini_preflight`.
  2. Single smoke call: dispatch `chief-cloud-agent.yml` on `review/controlled-civil-activation-20270101` with `mode=discover_models`, `run_id=cloud_isolated_gemini_smoke`, and approve the `lexagent-isolated-smoke` environment gate once.
  3. **Mandatory immediate reset**: set repository variable `LEXAGENT_SMOKE_READY=false` immediately after completion (whether pass or fail).
- **Hard abort criteria**: any HTTP non-200, redirect, `billingEnabled != false`, non-empty `billingAccountName`, key parent mismatch, missing readiness flag, unexpected model, or thought-only response → stop immediately, zero retries, record `BLOCKED`.

---

## 6. Security Regression Fixes & Verification (Priority 6)

### Code fix added in Sprint A02 (`lexagent/chief.py`)
- Added **`_APPROVAL_INTENTS`** mapping all **12** registry `requires_approval_for` actions across all **21** agents to whole-word affirmative intent patterns and responsible agents (`production_deploy`, `merge_to_main`, `publish_judgment`, `credential_change`, `financial_commitment`, `destructive_operation`, `firestore_rules_deploy`, `permission_change`, `dependency_addition`, `sensitive_db_write`, `major_refactor`, `brand_palette_change`).
- Added **`_validate_approval_intents()`** (import-time drift check verifying every entry matches `ACTION_APPROVAL_MAP` and `AGENT_BY_ID[agent_id].requires_approval_for`).
- Added **`_clause_requests_action()`** with clause-scoped negation (`do not ...`, `never ...`, `without ...`, including optional verbs like `"do not enable paid billing"`) and read-only status guards (`"check deployment status / CI health"`, `"check billing status"`, etc.), while ensuring mixed clauses (`"do not merge, deploy to production now"`) still gate affirmative actions.
- Added **`_approval_stamp()`** invoked at the end of `ChiefSupervisor.plan_instruction`:
  - Checks live `AGENT_BY_ID[agent_id].requires_approval_for` (registry supremacy).
  - Stamps existing responsible-agent tasks (concatenating multiple intents on one task without duplicating).
  - If the responsible agent is absent from the keyword-selected plan (e.g., `"drop table users"`), inserts a gated task right before `independent-auditor` and wires its key into `audit["depends_on"]` (preserving `admit_supervised_run` fan-in invariants; unhandled gated kinds fail closed at `chief.py:966`).
  - Never stamps `independent-auditor` itself.
- Exposed `intent_actions` inside `ChiefSupervisor.approval_policy_report()` (returned by `GET /api/control-centre/readiness` under `approvals.policy.intent_actions`).

### New test suite (`tests/test_sprint_a02_security_regression.py` — 28 tests, ₹0 deterministic/mocked)
- All 21 agents' `requires_approval_for` ⊆ `ACTION_APPROVAL_MAP` and `_APPROVAL_INTENTS` (exact equality).
- All 12 actions parametrized end-to-end through `plan_instruction` + `admit_supervised_run` (`awaiting_approval`, unclaimable, 1 pending `approvals` row, auditor unstamped with complete fan-in).
- 11 read-only / negated instructions verified unstamped (incl. `"do not enable paid billing"` and `"check deployment status / CI health"`).
- Mixed clause, multi-intent same agent, registry supremacy (monkeypatched `AGENT_BY_ID`), and drift exception.
- Multi-gate isolation (approving `devops-deployment` does not unblock `judgment-verifier`), replay rejection, emergency stop after approval, direct `enqueue(requires_approval=True/False)` + `idempotency_key` parity.
- Persistent 429 cooldown across fresh `ModelRouter` instances, expired worker token rejection, owner-auth + redaction on `GET /api/control-centre/readiness`.
- `scripts/isolated-gemini-smoke.py` & `scripts/confirm-free-gemini.py` exact payload/URL/thought-only/8 bad-env-or-billing aborts with 0 generate calls + `chief-cloud-agent.yml:184` secret mapping check.

*(Full suite results are recorded in the PR #52 description and CI run link after push.)*

---

## 7. Remaining Activation Blockers (Honest State)

1. **D1 (partially satisfied via read-only CLI, owner confirmation pending)**: `gen-lang-client-0205198126` (`287835767854`) is verified `billingEnabled: false`, `billingAccountName: ""`. Invoices/credits on Starter Tier `intelligent-cosine-kghtt` (`01A4EE-6BA0E2-DF82BA`) remain API-unreadable; owner should note `lexagent-ai-db` is `freeTier: false` before any future upgrade.
2. **D3 (IAM + key binding pending)**: `apikeys`, `iam`, `iamcredentials`, `sts`, `cloudbilling`, `cloudresourcemanager` are disabled on `287835767854`. No WIF pool/provider/SA/custom role exists yet. No dedicated restricted key is bound or verified via `keys:lookupKey` in `lexagent-isolated-smoke`.
3. **D2 (smoke test pending)**: Zero live Gemini calls executed; available free-tier model IDs (incl. `gemini-3.5-flash-lite`) not yet verified from `/v1beta/models`.
4. **D5 (post-smoke activation scope pending)**: No agent is authorized for live LLM execution yet.
5. **Cron workflow secret hygiene**: `daily-health-security.yml` and `weekly-audit-report.yml` (both `disabled_manually`) still reference `secrets.GEMINI_API_KEY`; resolve or confirm before adding/reusing any broad repo key.
6. **Public repo + single-owner self-review**: `lexagent-ai` is `PUBLIC`, and `lexagent-isolated-smoke` has `prevent_self_review: false` (single owner account).
7. **Branch alignment**: `lexagent-isolated-smoke` and `chief-cloud-agent.yml:125` currently pin `review/controlled-civil-activation-20270101`. Do **not** loosen that pin without explicit owner approval.
8. **Muse Sprint 05 CI failure**: `f8003df` failed `tests/test_pilot500_sprint05.py:73` in CI (`assert 0 >= 490`); held out of PR #52 pending Muse's fix.

**Current honest status**: **live `0/21` · deterministic/mock tests passing · `publication_allowed=false` · Gate 0 OPEN · ₹0 spent.**
