# Phase 3 — Secure Bidirectional LexAgent–CLPA V5 Integration

Status: isolated branches only. V5 PR #1 (`feat/lexagent-owner-status`),
LexAgent PR #2 (`fix/security-remediation-2026-12-27`). Nothing merged,
deployed, paid, or credit-consuming. Execution is mocked by default.

## Independent review / conflict analysis
- OpenHands offline delegation exists as LexAgent draft PR #3
  (`feat/openhands-supervised-delegation`, head `5e31a72`): owner-only
  proposal/status/pause-cancel routes behind `LEXAGENT_OPENHANDS_MODE=offline`,
  dummy-bearer MockTransport adapter, versioned SQLite state, duplicate-dispatch
  prevention, cold-restart quarantine; 68 passed incl. 32 delegation tests
  (PR-reported, not re-run here).
- Overlap PR #2 ∩ PR #3: only `lexagent/api.py`. Known merge conflict around
  imports/route installer: preserve both OpenHands route installer and the
  expanded security imports (`hash_token`, `verify_scoped_token`) plus the
  Phase 3 service-task routes. `chief.py` is OpenHands-touched in PR #3 and
  untouched by PR #2/Phase 3 (planner imported, never modified).
- No other overlapping files. Dot lane (`legal_research.py`, judgment data)
  untouched by all three PRs.

## Scoped credentials (no scope implies another)
| Scope | Env hash (LexAgent) | V5 server env | May |
|---|---|---|---|
| read | LEXAGENT_READ_TOKEN_HASH | LEXAGENT_READ_TOKEN | sanitized health/agents/tasks/runs, get service task |
| worker | LEXAGENT_WORKER_TOKEN_HASH | — | cloud claim/progress/ingest |
| task:submit | LEXAGENT_TASK_SUBMIT_TOKEN_HASH | LEXAGENT_TASK_SUBMIT_TOKEN | POST /api/service/tasks only |
| task:approve | LEXAGENT_TASK_APPROVE_TOKEN_HASH | LEXAGENT_TASK_APPROVE_TOKEN | approve/reject/pause/cancel only |
Optional `*_EXPIRES_AT` per scope, past/malformed fail-closed. Generate with
`lexagent generate-service-token --scope read|worker|task-submit|task-approve`.
Owner bearer/session still works on owner endpoints; scoped tokens never act
as owner (tested). Session revocation/rotation unchanged; emergency-stop
control mode blocks approval/dispatch (tested).

## Task lifecycle
Submit (idempotency_key required, injection-screened, ≤2000 chars) →
`pending_owner_approval` with deterministic Chief plan + estimate (₹0) →
approve (atomic, budget-reserved fail-closed, replay 409) → deterministic
mock execution (`LEXAGENT_EXECUTION_MODE=mock` default; real dispatch needs
`LEXAGENT_REAL_DISPATCH_ENABLED=true` and still launches nothing from this
module) → `completed` with report/test results, actual 0 tokens/₹0/0 credits.
Reject/pause/cancel atomic; terminal transitions 409. Duplicate
idempotency_key returns the same task (200 vs 201), including after restart.

## Persistence / restart / Cloud Run honesty
`service_tasks` table in the existing SQLite DB: proposals, approvals,
idempotency and reports survive process restart with a durable DB file
(restart-recovery tested). It is deliberately NOT in Firestore SYNC_TABLES
(instructions may be sensitive; sessions likewise excluded), while legacy
tasks/runs/approvals do sync. Cloud Run container replacement without a
durable volume/DB therefore loses service_tasks — owner decision required
(durable volume vs redacted Firestore sync) before production reliance.
Lease/claim guards on cloud runs unchanged.

## Adapter contracts
- Bob: local stdio MCP, 4 sanitized read tools (verified). No task submit.
- Muse: scoped HTTPS read connector after deploy; submit/approve only via
  V5 owner admin or owner-held scoped tokens, never owner token in connector.
- OpenHands: PR #3 offline contract; integration point is the approved
  service task → OpenHands proposal, only after PR #2/#3 conflict resolution,
  combined regression, and owner enabling real dispatch. Mock until then.
- Dot: legal DB owner. No duplication of judgment infrastructure here.

## Legal intelligence coordination (owner-reported, unverified)
Owner reports encrypted legal DB backups located in Google Drive, six
encrypted SQLite files SHA-256 verified, latest reports 13,145 full-text
judgments + 1,033 quarantined. Independent authentication is pending
decryption and corpus verification. This work did not access Drive, decrypt,
publish, or modify fictional educational material. Publication gates remain:
Gate 0 counsel/source-legality, Level A original-court-copy verification,
original source URL + document hash + paragraph-level evidence +
deduplication + verification before any publication; authenticated judgments
stay separate from fictional simulations (sample labelling preserved).

## Scores (27 items, never blended)
Deployed 8.5/27 = 31.5% · both branches 11.5/27 = 42.6% (bidirectional
submit/approve implemented+tested on branches; not deployed) ·
projected post-merge/deploy/token setup 13.5/27 = 50.0% projected.

## Rollback
Pre-merge: close PRs/delete branches. Post-deploy: revert commits, blank
submit/approve/read hash envs on LexAgent and token envs on V5 (panel shows
not_configured), execution returns to no-dispatch. No DB migration to undo
(`service_tasks` CREATE IF NOT EXISTS, droppable by owner decision).

## Gate criteria applied (Knight King Muse assessment; independent sign-off pending)
Credential separation with negative cross-use/expiry/revocation tests;
idempotency original-payload binding (mismatch 409); approval bound to
content_hash, single-use atomic, replay/tamper/double-approve fail closed
(concurrency tested); emergency stop survives restart, explicit resume
required; budget caps cannot be evaded by splitting (pending cap 20 +
reserved-sum incl. completed-today, release on reject/cancel/pause);
mock labelled in API report and V5 UI, no live credentials/data in tests;
append-only audit events (actor/time/outcome/content_hash, no secrets).
"Verified" still requires independent sign-off — branch evidence only.

## Known blockers / sequencing
- `service_tasks` not in Firestore SYNC_TABLES: Cloud Run replacement
  without durable DB loses idempotency/state. Options: durable volume, or
  metadata-only sync (id/status/content_hash/idempotency hash — never
  instruction text). Owner decision required; explicit blocker for
  production reliance.
- Approve token: expiry mandatory (fail-closed without), short-lived,
  holder separated from submit holder in production operations.
- LexAgent PR #1 (resume-verification) is stale, overlaps 7 files with
  PR #2: recommend owner close or rebase; not touched here.
- LexAgent PR #2 CI run 52145698290 was RED (1 failed/79 passed,
  test_cloud_worker_runs_all_21_agents blocked_pii vs completed); that test
  passes locally on rerun — treat as flake/under-investigation, no CI-green
  claim until a green run on the new head.
- Single-owner sequencing for api.py across PR #2/#3/#1; reuse OpenHands
  approval/offline patterns, do not duplicate.
- Legal DB verification protocol: owner-side document
  (legal-db-verification-protocol-2026-12-27); gates unchanged.

## Combined PR2+PR3+Phase3 test (scratch worktree, not merged)
Resolved api.py conflict preserving both installers/imports, restored PR3
chief/openhands files: **123 passed, 1 failed**. The failure is a real
incompatibility: OpenHands test approves then re-decides 'rejected' on the
same approval; PR2 replay guard correctly raises. Resolution (single-owner,
OpenHands lane): rejection after approval must use pause/cancel, never
re-decide; update that test at integration. Guard not weakened.
Approval authorization: minting scope + single-use nonce (5-min TTL,
task+content-hash bound, atomic consume) required for scoped approve;
owner direct approval remains fresh-authenticated. Live external execution
technically disabled (mock only; real-dispatch flag launches nothing here).
PII: cloud-worker blocked_pii diagnosed as tool-evidence containing
email/confidential markers entering the prompt; evidence now sanitized
(sanitize_for_llm) before prompting, PII guard unchanged (goals still block).
PR #1 accounting: single conflicting commit 9bef8f9, unique slices not
preserved (truthful outcomes, resume/checkpoints, lease guards, Firestore
integrity, legal-evidence safeguards [Dot], SCI discovery [Dot], maintenance
backup, bounded plan, schedule 503) — extract slices after PR2 single-owner,
coordinate OpenHands chief/queue + Dot legal; discard sw v5 (superseded v7)
and job-level owner-token workflow (reimplement scoped). PR #1 stays open;
no whole merge/cherry-pick.
