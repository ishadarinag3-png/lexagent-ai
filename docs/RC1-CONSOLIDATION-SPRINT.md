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
