# LexAgent AI — Sprint A03: First Live Gemini Smoke Receipt, WIF Evidence & D5 Activation Proposal

Date: **2027-01-02 UTC** · Branch: `feat/live-agent-cloud-readiness` (Draft **PR #52**)
Base commit: `dfeb6ab34b838a8eef563f456851a3a807393031` · Reconciled with PR #51 Sprint 05: `0dc584bf4cb484ab8e26503bc2dc38e191ccc201` (CI green)
Strict **₹0 additional expenditure** · **NO** production merge · **NO** deployment · **NO** `intelligent-cosine-kghtt` modifications · **NO** schedule resumption · `publication_allowed=false` · **Specialist agents live-activated: `0/21`** · **Standalone synthetic provider smoke calls executed: `1` (HTTP 200, `"OK"`, 6 total tokens)**.

---

## 1. Parallel Development Reconciliation (Sprint 05 + Sprint 06 Check)

- **Integrated**: `0dc584bf4cb484ab8e26503bc2dc38e191ccc201` (Sprint 05 CI-green checkpoint, [run 53243475267](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53243475267)) merged cleanly (`0a9c858`) — **0 overlapping files** with PR #52.
- **Newer Muse commits detected on PR #51** (`0dc584b..bfba072`):
  - `948112a` `feat(sprint06): 500-claim adjudication awaiting 422->340, evidence auth manifest`
  - `5969571` `feat(sprint06): authentic 156-query benchmark, graph 30 edges verified 17`
  - `ed75d69` `feat(sprint06): prioritized iPhone review queues, exports, offline package`
  - `bfba072` `docs(sprint06): Civil coverage inventory 5/118 chapters, 1985 eligible claims`
  - Zero file overlap with PR #52. CI run [`53244434579`](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53244434579) concluded `success`; held out of this merge solely to match the explicitly authorized `0dc584b` checkpoint.

---

## 2. Billing-Disabled Confirmation (`gen-lang-client-0205198126` / `287835767854`)

Verified via `gcloud billing projects describe gen-lang-client-0205198126 --format=json` **before D3 IAM setup, before key creation, immediately before the single `generateContent` call, and immediately after**:

```json
{
  "billingAccountName": "",
  "billingEnabled": false,
  "name": "projects/gen-lang-client-0205198126/billingInfo",
  "projectId": "gen-lang-client-0205198126"
}
```

- **Zero billing account attached.**
- **`intelligent-cosine-kghtt` (`626961294297`) untouched** — no billing, Cloud Run, or Firestore modification. Starter Tier classification remains **provisional** pending owner-verified billing records (note: `lexagent-ai-db` has `freeTier: false`).

---

## 3. Redacted D3 IAM & Credential-Binding Evidence

### Enabled APIs on `gen-lang-client-0205198126` (exact full list, 7 total)
- `generativelanguage.googleapis.com` *(pre-existing)*
- `iam.googleapis.com`
- `iamcredentials.googleapis.com`
- `sts.googleapis.com`
- `apikeys.googleapis.com`
- `cloudbilling.googleapis.com`
- `cloudresourcemanager.googleapis.com`

*(All 6 added APIs are identity/lookup/control-plane APIs; `billingEnabled` remained `false` throughout.)*

### Workload Identity Federation & Least-Privilege IAM (verified via readback)
- **Pool**: `projects/287835767854/locations/global/workloadIdentityPools/lexagent-smoke`
- **Provider**: `projects/287835767854/locations/global/workloadIdentityPools/lexagent-smoke/providers/github-review` (`state: ACTIVE`, issuer `https://token.actions.githubusercontent.com`)
- **Attribute mapping**: `google.subject=assertion.sub`, `attribute.repository_id=assertion.repository_id`
- **Attribute condition (all 8 exact conjuncts, zero wildcards)**:
  ```cel
  assertion.repository_id == '1513476393' &&
  assertion.repository_owner_id == '328594058' &&
  assertion.ref == 'refs/heads/review/controlled-civil-activation-20270101' &&
  assertion.event_name == 'workflow_dispatch' &&
  assertion.workflow_ref == 'ishadarinag3-png/lexagent-ai/.github/workflows/chief-cloud-agent.yml@refs/heads/review/controlled-civil-activation-20270101' &&
  assertion.environment == 'lexagent-isolated-smoke' &&
  assertion.actor_id == '328594058' &&
  assertion.run_attempt == '1'
  ```
- **Service account**: `lexagent-smoke-reader@gen-lang-client-0205198126.iam.gserviceaccount.com`
- **User-managed persistent SA keys**: `[]` (**zero**)
- **Custom role**: `projects/gen-lang-client-0205198126/roles/lexagentSmokeReadOnly` (`stage: GA`) — **only 2 permissions**:
  - `apikeys.keys.lookup`
  - `resourcemanager.projects.get`
- **Project IAM bindings** (complete policy):
  - `roles/owner` → `user:BabbuShergill73@gmail.com` *(unchanged)*
  - `projects/gen-lang-client-0205198126/roles/lexagentSmokeReadOnly` → `serviceAccount:lexagent-smoke-reader@gen-lang-client-0205198126.iam.gserviceaccount.com`
- **Service-account IAM binding**:
  - `roles/iam.workloadIdentityUser` → `principalSet://iam.googleapis.com/projects/287835767854/locations/global/workloadIdentityPools/lexagent-smoke/attribute.repository_id/1513476393`

### Dedicated Restricted Gemini API Key (redacted metadata only)
- **Resource name**: `projects/287835767854/locations/global/keys/63022f13-baaa-48b2-995e-9516217f4976`
- **Display name**: `lexagent-isolated-smoke-key`
- **Created**: `2027-01-02T04:04:05.100601Z`
- **API restriction**: `apiTargets: [{"service": "generativelanguage.googleapis.com"}]` *(only)*
- **Secret handling**: Key string was fetched purely in process memory for the single authorized call and **never** printed, logged, exported to env/files, committed, or written to reports.

### Model Availability & Free-Tier Pricing Check (metadata only, 0 generation tokens)
- **Official pricing docs** (`gemini-api` MCP `pricing.md#gemini-3.5-flash-lite`): Standard Free Tier input = **Free of charge**, output (including thinking tokens) = **Free of charge** *(note: Free Tier prompts may be used by Google to improve products — acceptable only for synthetic non-PII, non-confidential data)*.
- **Live metadata check** (`GET /v1beta/models/gemini-3.5-flash-lite`):
  - HTTP `200`, `57.3 ms`
  - `version`: `"3.5-flash-lite-07-2026"`
  - `supportedGenerationMethods`: `["generateContent", "countTokens", "createCachedContent", "batchGenerateContent"]`
  - `inputTokenLimit`: `1048576`, `outputTokenLimit`: `65536`, `thinking`: `true`

---

## 4. Actual Single-Call Smoke Test Receipt (D2)

- **Execution path (honest note)**: Executed **directly in memory** via Python `urllib` (no redirects, no retries, no fallback, no tools, 20s timeout) using the dedicated restricted key after live `billingEnabled=false` and `apiTargets` verification. It was **not** executed via GitHub Actions WIF job `isolated-smoke` because this integration token receives **HTTP 403** on `environments/lexagent-isolated-smoke/{secrets,variables}` and cannot populate `LEXAGENT_SMOKE_GEMINI_API_KEY`.
- **Exact payload sent**:
  ```json
  {
    "contents": [{"parts": [{"text": "Reply with exactly OK."}]}],
    "generationConfig": {"maxOutputTokens": 16, "temperature": 0}
  }
  ```
- **Redacted provider receipt**:
  ```json
  {
    "http_status": 200,
    "latency_ms": 457.0,
    "timestamp_utc": "2027-01-02T04:04:29Z",
    "project_id": "gen-lang-client-0205198126",
    "project_number": "287835767854",
    "billing_enabled": false,
    "billing_account_name": "",
    "key_resource_name": "projects/287835767854/locations/global/keys/63022f13-baaa-48b2-995e-9516217f4976",
    "endpoint": "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent",
    "requested_model": "gemini-3.5-flash-lite",
    "model_version": "gemini-3.5-flash-lite",
    "response_id": "TXc4a6Fd-vyOsQ_78_GQAg",
    "finish_reason": "STOP",
    "candidate_text": "OK",
    "exact_ok_match": true,
    "thought_parts_count": 0,
    "usage_metadata": {
      "promptTokenCount": 5,
      "candidatesTokenCount": 1,
      "totalTokenCount": 6,
      "promptTokensDetails": [{"modality": "TEXT", "tokenCount": 5}],
      "serviceTier": "standard"
    },
    "model_requests_attempted": 1,
    "tools_enabled": false,
    "retries": 0,
    "fallback": false
  }
  ```
- **Smoke-test readiness flag (`LEXAGENT_SMOKE_READY`)**: Never set to `true`; verified absent (`[]`) among GitHub repository Actions variables matching `LEXAGENT_SMOKE*` immediately after execution.
- **Count honesty**: This confirms **1 live provider smoke call** succeeded on `gemini-3.5-flash-lite` at ₹0. **No specialist agent ran live yet (`0/21`).**

---

## 5. Phased 21-Agent Activation Proposal — D5 (NOT EXECUTED; Separate Approval Required)

**Do NOT run any phase below without separate explicit owner approval per phase.**

### Shared Mandatory Safeguards Across All Phases
- **Project lock**: ONLY `gen-lang-client-0205198126` (`287835767854`) with automated `billingEnabled === false` + `billingAccountName === ""` preflight check before every run.
- **Model lock**: `gemini-3.5-flash-lite` (Free Tier verified). Any other model (e.g. `gemini-3.6-flash`, `gemini-3.8-flash`, `gemini-4-helium`) requires separate pricing verification and owner approval — **no silent fallback**.
- **Privacy lock (DPDP / Free-Tier Terms)**: Because Free Tier permits Google to use inputs/outputs to improve products, **zero client PII, case files, credentials, or privileged data** may be sent. Only public law, synthetic tests, and non-sensitive repo metadata.
- **Hard local caps**: Global `LEXAGENT_FREE_TIER_ONLY=true`, `monthly_budget_inr=0.0`, `daily_token_cap=50000` (Phase 1) → `120000` (Phase 2–4), `retries_per_provider=0` initially, HTTP 429 persistent SQLite cooldown active.
- **Emergency stop**: Before each phase, verify `system_control.mode = 'emergency_stop'` halts `ready_tasks()`, `claim_lease()`, and `finish_supervised()` atomically (already regression-tested in `test_sprint_a01_live_readiness.py` and `test_sprint_a02_security_regression.py`).
- **Mutation & publication lock**: `publication_allowed=false`, `real_dispatch_enabled=false`; all 12 registry actions in `ACTION_APPROVAL_MAP` / `_APPROVAL_INTENTS` remain hard-gated.

### Per-Phase & Per-Agent Caps Table

| Phase | Agent ID | Role | Max In / Out Tokens per Call | Daily Req Cap | Daily Token Cap | Permitted Task Boundary | Genuine A2A / Verification Check |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **P1** | `chief-supervisor` | Orchestration & category planning | 2,000 / 400 | 10 | 20,000 | Read-only JSON category selection (`_select_plan`) | Produces valid JSON categories; hands off to P1 auditor with digest |
| **P1** | `resource-cost-manager` | ₹0 budget & quota audit | 1,500 / 350 | 6 | 10,000 | Summarize local usage ledger + cooldowns | Matches SQLite `usage_ledger` exact numbers |
| **P1** | `independent-auditor` | Oversight & defect flagging | 2,500 / 450 | 10 | 20,000 | Review handoff evidence digests + flag failures | Verifiably flags injected synthetic failure (`issues_flagged`) |
| **P2** | `sci-research` | Supreme Court public discovery | 2,000 / 500 | 5 | 12,000 | Query planning on public metadata only | Cites only retrieved candidates; 0 fabricated citations |
| **P2** | `phhc-research` | P&H High Court research | 2,000 / 500 | 5 | 12,000 | Public metadata/status summary only | Respects Gate 0 / CAPTCHA limits |
| **P2** | `judgment-verifier` | Citation & hash verification | 2,500 / 500 | 6 | 15,000 | Evidence-grounded comparison (`publish_judgment` gated) | Abstains when primary PDF absent |
| **P2** | `statutory-research` | Statutory & proviso research | 2,500 / 500 | 5 | 12,000 | Analyze retrieved statutory snippets only | Preserves provisos & exceptions |
| **P2** | `rag-engineer` | Hybrid RAG & GraphRAG quality | 2,000 / 400 | 4 | 8,000 | Retrieval diagnostics & query reformulation | Handoff includes retrieved passage IDs |
| **P2** | `legal-content` | Study-material drafting (draft only) | 2,500 / 600 | 4 | 10,000 | Bilingual draft suggestions (unpublished) | Never modifies website or publishes |
| **P3** | `software-architect` | Repo architecture analysis | 2,500 / 500 | 4 | 10,000 | Read-only architecture notes | No dependency/refactor execution |
| **P3** | `frontend-dev` | UI inspection & draft patches | 2,500 / 600 | 4 | 10,000 | Isolated branch/worktree drafts only | Checked by `qa-testing` + auditor |
| **P3** | `backend-dev` | API inspection & draft patches | 2,500 / 600 | 4 | 10,000 | Isolated branch/worktree drafts only | No credential changes; tests required |
| **P3** | `database-engineer` | Schema/SQLite/integrity checks | 2,000 / 400 | 4 | 8,000 | Read-only integrity audit | `destructive_operation`, `sensitive_db_write`, `firestore_rules_deploy` gated |
| **P3** | `fullstack-integrator` | Cross-layer wiring check | 2,000 / 400 | 4 | 8,000 | Read-only contract verification | Reports exact route/schema mismatches |
| **P3** | `ui-ux-designer` | Mobile UX & a11y review | 2,000 / 400 | 3 | 6,000 | Read-only CSS/a11y critique | `brand_palette_change` gated |
| **P3** | `qa-testing` | Test baseline analysis | 2,500 / 500 | 5 | 12,000 | Interpret real pytest outputs | Cannot fabricate pass counts |
| **P3** | `debugging-repair` | Failure triage & root-cause | 2,500 / 600 | 5 | 12,000 | Analyze real stack traces | Draft isolated repair only |
| **P4** | `cybersecurity` | Static security & secret review | 2,500 / 500 | 4 | 10,000 | Read-only findings on sanitized diffs | `credential_change`, `permission_change` gated |
| **P4** | `devops-deployment` | CI/workflow readiness | 2,000 / 400 | 3 | 6,000 | Read-only CI status review | `production_deploy`, `merge_to_main` gated |
| **P4** | `website-monitor` | Health & integration status | 1,500 / 350 | 4 | 6,000 | Summarize real probe statuses | Never spoofs green health |
| **P4** | `performance-optimizer` | Size/hotspot analysis | 2,000 / 400 | 3 | 6,000 | Read-only profiling notes | No dependency additions |

*(Total worst-case if all 4 phases are later approved: 109 req/day, 223,000 tokens/day — clamp global `daily_token_cap` to `120,000` so daily budget enforces hard stop well below free-tier ceilings.)*

**Phase exit gate before advancing:** 100% nonempty responses with valid `responseId`, `modelVersion`, `usageMetadata`; verified A2A handoff SHA-256 receipts in `agent_messages`; 1 successful `emergency_stop` abort drill; zero unapproved mutations; owner sign-off.

---

## 6. Remaining Blockers

1. **GitHub Actions WIF secret binding (owner UI step)**: Because this integration token receives HTTP `403` on `environments/lexagent-isolated-smoke/{secrets,variables}`, the owner must manually store the restricted key (`63022f13-baaa-48b2-995e-9516217f4976` from [Cloud Credentials Console](https://console.cloud.google.com/apis/credentials?project=gen-lang-client-0205198126&utm_source=antigravity)) as `LEXAGENT_SMOKE_GEMINI_API_KEY` in `lexagent-isolated-smoke` and set the non-secret `LEXAGENT_SMOKE_*` repo variables if desiring a GitHub Actions WIF-path smoke run as well.
2. **D5 owner approval**: Required before any specialist agent (`0/21` live) makes a live LLM request.
3. **D1 billing transparency on `intelligent-cosine-kghtt`**: Starter Tier invoices/credits remain API-unreadable; `lexagent-ai-db` has `freeTier: false`.
4. **Disabled cron workflows**: `daily-health-security.yml` and `weekly-audit-report.yml` still reference `secrets.GEMINI_API_KEY` (keep disabled until audited).
5. **Public repo + single-owner self-review**: `lexagent-ai` is `PUBLIC`, and `lexagent-isolated-smoke` allows single-owner self-review (`prevent_self_review: false`).
6. **Branch pin**: `lexagent-isolated-smoke` and `chief-cloud-agent.yml:125` remain pinned to `review/controlled-civil-activation-20270101`.
7. **Sprint 06 reconciliation**: PR #51 moved to `bfba072` (held out pending Sprint 06 CI completion and separate reconciliation).

---

## 7. Complete Rollback Instructions (`gen-lang-client-0205198126` ONLY)

```bash
PROJECT_ID="gen-lang-client-0205198126"
PROJECT_NUMBER="287835767854"
POOL_ID="lexagent-smoke"
PROVIDER_ID="github-review"
SA_EMAIL="lexagent-smoke-reader@${PROJECT_ID}.iam.gserviceaccount.com"
ROLE_ID="lexagentSmokeReadOnly"
KEY_NAME="projects/287835767854/locations/global/keys/63022f13-baaa-48b2-995e-9516217f4976"

# 1. Delete the dedicated smoke API key (if no longer needed)
gcloud services api-keys delete "${KEY_NAME}" \
  --project="${PROJECT_ID}" --billing-project="${PROJECT_ID}" --quiet

# 2. Remove WIF impersonation binding
gcloud iam service-accounts remove-iam-policy-binding "${SA_EMAIL}" \
  --project="${PROJECT_ID}" --billing-project="${PROJECT_ID}" \
  --role="roles/iam.workloadIdentityUser" \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/${POOL_ID}/attribute.repository_id/1513476393" \
  --quiet

# 3. Remove custom project role binding
gcloud projects remove-iam-policy-binding "${PROJECT_ID}" \
  --billing-project="${PROJECT_ID}" \
  --member="serviceAccount:${SA_EMAIL}" \
  --role="projects/${PROJECT_ID}/roles/${ROLE_ID}" \
  --quiet

# 4. Delete SA, custom role, OIDC provider, and WIF pool
gcloud iam service-accounts delete "${SA_EMAIL}" \
  --project="${PROJECT_ID}" --billing-project="${PROJECT_ID}" --quiet
gcloud iam roles delete "${ROLE_ID}" \
  --project="${PROJECT_ID}" --billing-project="${PROJECT_ID}" --quiet
gcloud iam workload-identity-pools providers delete "${PROVIDER_ID}" \
  --project="${PROJECT_ID}" --billing-project="${PROJECT_ID}" \
  --location="global" --workload-identity-pool="${POOL_ID}" --quiet
gcloud iam workload-identity-pools delete "${POOL_ID}" \
  --project="${PROJECT_ID}" --billing-project="${PROJECT_ID}" \
  --location="global" --quiet

# 5. Disable the 6 added APIs (omit --billing-project on gcloud services commands)
gcloud services disable \
  iam.googleapis.com \
  iamcredentials.googleapis.com \
  sts.googleapis.com \
  apikeys.googleapis.com \
  cloudbilling.googleapis.com \
  cloudresourcemanager.googleapis.com \
  --project="${PROJECT_ID}" --quiet
```

*(Deleting a WIF pool, API key, or custom role soft-deletes it for 30 days in GCP; IAM binding removals take effect immediately.)*
