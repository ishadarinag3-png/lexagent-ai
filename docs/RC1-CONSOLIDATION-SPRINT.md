# RC1 Consolidation Sprint — verification, merge map, E2E readiness (2026-12-30)

Owner direction: work on LexAgent alongside ChatGPT; consolidate, do not add
features. Freeze: new features, cosmetic work, new agents, nonessential
architecture. Success metric: LexAgent completes real work on the Criminal Law
V5 website independently while the owner's PC is off, ending in a verified PR.
Nothing in this document authorises merge, deployment, live delegation, or
spending — those remain owner decisions.

## 1. Stack verification (executed 2026-12-30, offline)

Ancestry verified by `git merge-base --is-ancestor`, linear chain:

`#13 66e9741 -> #14 05de994 -> #15 a020209 -> #16 06ef713 -> #17 49baf6b
-> #18 de0f80e -> #19 0968f67 -> #20 98d51ec`

- PR #14 (agent handoffs) IS included in PR #20; it is not a separate stack.
- Codex PR #5-#9 heads (`8bc69cf`, `b89737b`, `8f735e4`, `5f06800`,
  `e45398b`) are all ancestors of PR #20 via the PR #13 consolidation.
  They must not be merged separately.
- Stale PR #1 (`9bef8f9`) preserved untouched, per owner rule.
- Full suite at PR #20 head `98d51ec`, pinned venv, offline:
  **316 passed, exit 0** (38.9s). Claimed counts (258 at #13, 286 at #16,
  targeted-only after) are superseded by this run.
- `python -m lexagent.cli verify-audit`: sqlite_ok true, chain ok,
  checked 0, head GENESIS, exit 0. `compileall lexagent`: exit 0.
- CI: `.github/workflows/ci.yml` already triggers on push/PR to `review/**`;
  PR #15-#20 never ran CI because every commit carried `[skip ci]`. This
  branch's commit omits it, so the full stack gets real CI.

### Review findings (PR #15-#20 diff, 27 files, +2442/-193)

- No P0/P1 defect found in: owner device sessions (keyed digests only, CAS
  single document, prev-token grace cannot pass CSRF or step-up, rotation
  capped at created+TTL, HTTPS required when shared authority configured,
  fail-closed 503 with no local fallback), handoff/observation fencing,
  atomic admission/audit transactions, lease clock (response Date anchor,
  updateTime CAS-only), ambiguous-create full-payload match.
- P2 (recorded, not fixed here — freeze): `model_router.py` catalog asserts
  named Gemini models are "verified free tier" in code; that is a claim, not
  evidence. `discover_gemini_models()` must confirm live eligibility before
  any live mission relies on a model name or quota.
- Emergency pause/cancel/reject remain immediate (no step-up); resume,
  approval and publication transitions now require fresh owner auth. This
  matches owner rules.

## 2. Consolidation / merge map (owner approval required)

One candidate already exists: PR #20 head. Landing order if owner approves:

1. Merge PR #13 into its base chain first (it carries Codex #5-#9 + Lane A/B).
2. Then #14 -> #15 -> #16 -> #17 -> #18 -> #19 -> #20 in stack order,
   retargeting each to the merged base; each is a fast-forward descendant of
   the previous, so no content conflicts are expected within the stack.
3. Close Codex #5-#9 and #14 as superseded-by-ancestry only after their
   content is confirmed in the merged tree (ancestry proof above).
4. PR #1 stays open until its unique slices are accounted for (standing rule).
5. V5 side: PR #9 (`edc250a`) + bounded branch `8a07696` are the V5
   candidate; V5 connector returns 404 until the repository is selected in
   the GitHub App, so V5 CI/PR state cannot be verified from Muse.

Expected conflicts: none inside the LexAgent stack (linear). Risk is not
conflict but unverified live behaviour (Firestore IAM, HTTP Date through
proxy, cold start) — merge does not equal deploy; deployment is a separate
owner decision.

## 3. E2E mission readiness (8-step workflow)

| Step | State | Evidence / gap |
|---|---|---|
| 1. iPhone instruction | implemented-untested live | V5 admin task flow + LexAgent service-task submit/approve exist in draft branches; not deployed together |
| 2. Chief decomposes | implemented-verified offline | `chief.py` atomic DAG admission, 21 roles, tests in 316 |
| 3. Specialists, live models | implemented-untested | `model_router.py` free-tier routing + budget reserve/settle; no live provider call verified; model/free-quota claims unverified (P2 above); ₹0 ceiling enforced in code |
| 4. Inspect actual V5 repo | implemented-untested | `cloud_worker.py` repo allowlist + checkout guard tested on synthetic checkout only; V5 access token/GitHub App selection outstanding |
| 5. Modify/repair code | implemented-untested | repair candidate + fenced handoffs offline; no real V5 edit yet |
| 6. Testing Agent runs actual tests | implemented-untested | tool metrics/receipts offline; V5 test suite not yet run by LexAgent |
| 7. Independent Auditor verifies | implemented-verified offline | receipt batches, hash-chain audit, auditor fan-in in tests; independence is structural (separate role/fence), same model provider |
| 8. Verified PR | missing live | PR creation path exists via worker; no end-to-end PR produced by LexAgent yet |

Cloud execution with PC off: Cloud Run service documented, Firestore durable
execution implemented; live IAM/cold-start/proxy-Date unverified. Schedules
remain paused; nothing here re-enables them.

Readiness fractions (honest): offline-verified steps 2/8; implemented but
live-untested 5/8; missing live 1/8. Integration checklist unchanged:
deployed 8.5/27, branches 11.5/27, projected 13.5/27 (forecast).

## 4. First E2E mission spec (ready on owner go; NOT executed)

Mission: LexAgent adds one missing unit test + fixes any defect it exposes in
a single bounded V5 utility module (owner picks module), on an isolated V5
draft branch, ending in a draft PR for owner review. No education content,
no legal data, no deployment.

- Success: draft PR opened by LexAgent; V5 unit suite + tsc green in CI;
  auditor receipt batch complete; audit chain verifies; cost ₹0.
- Gates: fresh owner approval nonce; scoped tokens only (submit/approve
  separate); free-tier model confirmed by live discovery first; budget cap
  reserved before calls; emergency stop armed; PII guard on.
- Rollback: close draft PR / delete branch; V5 default branch untouched.
- Evidence required: run id, agent receipts, model/provider + token ledger,
  test commands + exit codes, CI links, diffstat.

## 5. Owner decisions needed (batched)

1. Approve merging the LexAgent stack (#13 then #14-#20) — yes/no?
2. Select V5 repository in the GitHub App (fixes connector 404)?
3. Approve live model use on verified free tier only, ₹0 cap — provider?
4. Provision scoped tokens + Firestore IAM for live run — yes/no?
5. Approve first E2E mission (section 4) after 1-4 — yes/no?
Deployment remains a separate later decision. Gate 0 open, Level A 0.

## 6. V5 candidate consolidation prep (2026-12-30, offline verified)

- Ancestry: `edc250a` (V5 PR #9, `integration/rc1-combined-v5`) is an ancestor
  of bounded branch `8a07696` (`fix/rc1-bounded-upstream-20261229`), exactly
  5 commits ahead, 0 behind: `32bbc5a, 9fc58a2, a9ba4db, 8d35936, 8a07696`.
  The single V5 candidate already exists at `8a07696`; no merge of PR #9 and
  the bounded branch is needed. Remote heads confirmed by `git ls-remote`
  (candidate `8a07696`, PR #9 `edc250a`, default `commercial-launch 1a2719e`).
- Local verification at `8a07696` (bun 1.4.4 / node 24; CI pins bun 1.2.19 /
  node 22): `bun test tests/unit` **265 pass / 0 fail, exit 0** (49 files);
  `tsc --noEmit` exit 0; eslint on 11 changed TS/TSX files exit 0. CI per-file
  test loop, full-repo lint and rules lint not replicated locally.
- Diff `edc250a..8a07696`: 12 files +330/-31 (bounded upstream JSON/sanitizers,
  CI standalone boot + HTTP integration, CI dedupe, bounded request bodies,
  API no-store). No P0/P1 found. P2: `health.version/mode` unsliced (body
  ceiling still bounds), no-store middleware not asserted over real HTTP on a
  non-AI route, CI boot/dedupe implemented but GitHub Actions behaviour
  unverified (V5 connector still 404 on 2026-12-30 retest).
- Candidate plan: one V5 draft PR `fix/rc1-bounded-upstream-20261229`
  (`8a07696`) -> base `commercial-launch`, opened after owner selects the V5
  repository in the GitHub App (connector 404 blocks PR creation/CI visibility
  from Muse; branch is already pushed). PR #9 then closes as
  superseded-by-ancestry. No V5 merge/deploy authorised here.

## 7. First E2E mission target (selected, NOT executed)

Target: V5 `lib/seo.ts` (33 lines, pure, env-injected). `getCanonicalSiteUrl`
and `getBaseRobotsMetadata` have zero test references; only callers
`app/robots.ts:12`, `app/sitemap.ts:23`. Reproduced defect (read-only):
missing/placeholder `APP_URL` -> `http://127.0.0.1:8080`; http URL accepted;
userinfo silently stripped (`https://example.com@evil.example/` ->
`https://evil.example`). With indexing enabled but APP_URL invalid, robots/
sitemap advertise loopback/insecure URLs — SEO path never fails closed,
contradicting `.env.example` https requirement.

Mission scope (only these files): `lib/seo.ts`, `app/robots.ts`,
`app/sitemap.ts`, new `tests/unit/seo-canonical.test.ts`. Fix: reject
userinfo and non-https (http only for loopback dev), return null when no
valid canonical, robots/sitemap fail closed; indexing-off unchanged.
Test pattern: `tests/unit/phase02-back-navigation.test.ts` (node:test +
assert/strict, injected env, never mutate process.env).
Success commands (all exit 0): `bun test tests/unit/seo-canonical.test.ts`;
`bun test tests/unit` (>=265 pass, 0 fail); `tsc --noEmit`; eslint on the 4
files. Follow-up flagged, out of scope: `app/layout.tsx:88-94` duplicates
loopback fallback for metadataBase.

## 8. Live-model readiness audit (offline, no provider calls)

Verified by code inspection at `e68e3c9`; live eligibility/quota NOT verified:

- P2 confirmed: `model_router.py:16-21` asserts three Gemini model IDs are
  "verified free tier" with no source/quota evidence in repo.
  `discover_gemini_models()` (`:243-296`) proves only that an ID exists and
  supports generateContent; classification is by hardcoded allowlist. It
  cannot prove free-tier/billing status. A billing-enabled project could
  incur charges regardless of the allowlist.
- ₹0 machinery is fail-closed in code: candidate filtering excludes
  paid/unverified/cost>0 (`:327-350`); local daily reserve (default caps
  250 requests / 200k tokens — self-chosen constants, not provider quota)
  blocks before any call (`:371-392`); per-attempt shared Firestore reserve
  before HTTP (`:414-419`); disabling free-tier-only blocks cloud calls
  rather than enabling paid ones (`:405`); PII block before call (`:507`).
- Gaps: `LOCAL_LLM_BASE_URL` not validated as actually local (paid remote
  endpoint would be treated free, exempt from shared reserve); test seams
  (`http_client`, `custom_transport`) bypass shared reserve — no production
  injection found, must stay test-only; post-call cost check (`:553`) fires
  after transport, candidate filtering is the real protection.
- Owner evidence required before live mission: dated official free-tier
  pricing/quota for exact model ID; confirmation the key's Google Cloud
  project has billing disabled; actual free RPM/RPD/TPM and caps set at or
  below them.

## 9. Token / Firestore provisioning checklist (names only, no values)

LexAgent server env (hashes + expiries): `LEXAGENT_READ_TOKEN_HASH`,
`LEXAGENT_TASK_SUBMIT_TOKEN_HASH`, `LEXAGENT_TASK_APPROVE_TOKEN_HASH`
(expiry mandatory), `LEXAGENT_WORKER_TOKEN_HASH`,
`LEXAGENT_STATUTORY_READ_TOKEN_HASH`, each with `*_EXPIRES_AT`; scope-collapse
guard fails closed on identical hashes. Raw holders: read -> connector
Secure Vault; submit/statutory -> V5 server env; approve -> owner separately;
worker -> GitHub Actions only. Gaps: no CLI generator scope or documented V5
env name for statutory_read (manual provisioning); `LEXAGENT_WORKER_CREDENTIAL_BINDINGS`
optional — unset means unbound worker token, set it.
Holder separation NOT yet achieved: worker falls back to owner token
(`cloud_worker.py:387-389`), workflows use
`secrets.LEXAGENT_WORKER_TOKEN || secrets.LEXAGENT_OWNER_TOKEN`,
`require_worker` falls back to owner (`api.py:498`). Owner token must be
removed from Actions (and rotated if ever present) before live mission.

Firestore: state DB separate from academy DB
(`LEXAGENT_STATE_FIRESTORE_PROJECT_ID`/`_DATABASE_ID`, hard refusal if equal
to academy); 24 `lex_` collections (13 sync + 11 canonical durable);
client rules deny-all but IAM/ADC bypasses rules. No IAM role is specified
anywhere in repo. Single runtime identity serves all collections; audit
create-only is a commit precondition, not IAM-enforced. Required: least-
privilege IAM on state DB only, delete denied, audit create-only via IAM
conditions or separate service account, cold-start validation.
Owner-provisioned authority docs: `lex_budget_authority/<date>`
(owner-attributed, verified_at within 24h, caps matching settings, counters
reconciled to real usage), `lex_execution_monthly/<YYYY-MM>`,
`lex_execution_control/global` initialised stopped.

Host/flags: exact `LEXAGENT_APP_URL` + `LEXAGENT_APP_HOST_ALLOWLIST`
(empty allowlist accepts any `*.run.app`); `LEXAGENT_ALLOW_PREVIEW=false`
(.env.example still says true — stale, do not copy); `LEXAGENT_FREE_TIER_ONLY=true`;
execution/dispatch flags set deliberately; V5 repo selected in GitHub App;
V5 token with PR-creation scope (read-only token cannot open mission PR);
fresh single-use owner approval; emergency stop armed.

Step order for owner: (1) select V5 repo in GitHub App; (2) supply Gemini
free-tier/billing-disabled evidence; (3) provision Firestore state DB + IAM;
(4) generate 5 scoped tokens into holders above, remove owner token from
Actions; (5) set host pinning + flags; (6) provision authority docs within
24h of run; (7) approve first mission (section 7). Deployment remains a
separate decision. Gate 0 open, Level A 0.
