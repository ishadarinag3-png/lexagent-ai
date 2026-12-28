# Durable cloud execution candidate — 2026-12-28

Base: Codex PR #5, 8bc69cff353ea4f0dded583b806814ba6c0bf193.
This is a stacked, offline-tested candidate, not a release or a deployment.

## Authority and semantics

When the dedicated LexAgent Firestore adapter is configured, the GitHub cloud
run routes use canonical execution documents rather than SQLite's mirrored
runs table. The canonical collections are deliberately outside SYNC_TABLES.
No changes to Firebase rules, project credentials, configuration, agent
registry, or legal/educational data. Existing SQLite-only local test mode
remains available; real HTTP workers will not execute without a fenced claim.
Unleased local model access is denied by default, including legacy CLI use.

* lex_execution_control/global: owner initializes paused/stopped, then
  explicitly resumes; monotonically increasing epoch invalidates older leases.
* lex_execution_jobs/<run-id>: bounded state, committed agent checkpoints,
  monotonically increasing fence, 3-minute lease, current in-flight step.
* lex_execution_monthly/<UTC YYYY-MM>: independently provisioned monthly cap
  and conservative reservations; every successful claim charges 12 minutes
  (chief-cloud-agent.yml timeout). No automatic refund, reset or top-up.
* lex_execution_attempts/<random-receipt>: immutable reservation evidence.
* lex_budget_authority/<UTC YYYY-MM-DD> and lex_budget_attempts: PR #5 daily
  limits; each daily provider reservation is now conditioned on the job,
  control and monthly document versions in the same atomic REST commit.

All canonical execution records use a JSON string in Firestore field 'state'
except the existing daily budget fields. Atomic conditional commits check
all document updateTime/create preconditions, including the control doc;
contention, missing data, malformed data and ambiguous responses deny work.
The control document is deliberately written unchanged as a conflict guard.
This serializes updates across workers; no automatic retries after an
ambiguous commit. A lease is invalid if worker, fence, epoch, current month,
expiry or status mismatch. Expiry between completed steps permits recovery;
expiry during an in-flight step quarantines it as needs_review. Cancel fences
the old worker and quarantines uncertain in-flight work. No automatic replay
of uncertain effects. An in-progress external call cannot be revoked by a
Firestore transaction; stop prevents subsequent authorization/checkpoints.

The V5 read-only API returns only canonical job metadata (id, status,
created_at, completed_at); no worker identities, instructions, fence, raw
outputs or tokens. Agent registry is unchanged. Raw specialist evidence and
result strings are not copied into canonical job documents; only bounded
telemetry is retained. This intentionally reduces detail in the cloud
execution trace. Queued goals must pass existing PII guard and redaction;
no confidential legal data should be submitted. Do not place secrets in jobs.

## Owner-only provisioning — not performed

Before a non-production exercise, verify IAM, default-deny client rules and
separate LexAgent project. Provision monthly authority only after verifying
actual account entitlement, reconciled consumption, and total available
allowance, with state JSON:
{"month":"YYYY-MM","enabled":true,"free_tier_verified":true,"cap":1500,"reserved_minutes":0}
The cap must equal settings and reserved_minutes must reflect prior account
usage; zero is illustrative only, not an instruction to reset usage.
Provision PR #5 daily authority under equivalent reconciliation rules.
Initialize canonical control paused/stopped through the owner API; explicitly
resume only after verification. Never set either verification flag from a
guess. No authority document is auto-created by a worker.

## Release blockers

* This covers GitHub cloud runs, not durable Firestore-backed V5 service-task
  proposals or offline OpenHands jobs. Their local persistence and approval
  recovery remain separate blockers; live OpenHands remains disabled.
* Firestore REST mocks exercise atomic conditional writes, not live Firestore
  transactions, IAM, latency, quota/clock-skew, true cold starts or network
  partitions. A three-minute lease has no independent heartbeat during an
  individual long call; uncertain steps quarantine instead of replaying.
* The 12-minute reservation is internal accounting, **not** provider-enforced
  spend control. GitHub Actions starts before the worker claims; idle/failed
  startup, other workflows/accounts, concurrent or repeated manual dispatch
  can consume minutes outside this ledger. Owner reconciliation and
  pre-launch/provider controls are mandatory before unattended operation.
* Initial queue creation is not an Actions dispatch authorization/receipt.
  Legacy mirrored cloud runs are not automatically migrated; inspect and
  reconcile them before rollout. Canonical listing is bounded by the
  adapter's pagination limit and fails closed on overflow.
* V5 integration is scoped metadata-compatible under local test transport;
  V5 full release CI, transport origin allowlisting, deployed credentials,
  persistence, and PC-off operation require separate verification.
* No production merge/deployment, provider API request, paid activation,
  or actual Firestore write performed. Do not deploy the candidate until
  these gates are reviewed. Rollback before merge: close this stacked draft.
  After any future deployment, stop workers first and reconcile the durable
  authority/receipts; never restore a stale mirror or reset counters.

## Verification

Test suite is executed with internet sockets disabled. The independent REST
fixture simulates document versions, atomic precondition failure, competing
workers, commit-response loss, Firestore replacement, stop/claim and
stop/reservation races, exact-once checkpoint acceptance (not external
exactly-once side effects), monthly exhaustion, scoped 401/409 rejection
and actual HTTP bridge/FastAPI contract using only internal mock transports.
