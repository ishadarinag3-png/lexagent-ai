# Durable V5 owner tasks and deterministic repository audit
Stacked on PR #6, b89737bdba5df30243ee32dc55f46f75b1464ef9.
This is a draft candidate, not a live deployment.

## Implementation
- When the dedicated Firestore adapter is configured, owner-admin service proposals
  use canonical service_proposals documents and a version-guarded pending index.
  Raw instructions, idempotency keys and approval nonces are not stored. The
  rule-based mock plan and hashes are retained. The local SQLite path is unchanged.
- Conditional atomic commits bind the pending index, one-use five-minute approval,
  proposal version, control epoch and (for audit mode) creation of the execution job.
  Ambiguous commits fail closed; resubmitting the same idempotency key reconciles
  an already committed proposal. A different payload conflicts. Stop invalidates
  outstanding nonces. Pending proposals have a cap and expiry.
- The read scope lists metadata and fetches sanitized status. No approval secret
  or original instruction is returned. Linked cancellation fences the job;
  an ambiguous in-flight step is quarantined rather than automatically replayed.
- Default mode remains mock. Only explicit LEXAGENT_EXECUTION_MODE=audit plus
  LEXAGENT_REAL_DISPATCH_ENABLED=true, free-tier control and current monthly
  authority can approve the exact fixed read-only audit instruction available
  at GET /api/service/task-capabilities. No provider reservation is permitted.
- The existing cloud worker handles the linked job using the durable lease,
  verifies the local V5 Git origin and cleanliness, and checks the same revision
  before and after each step. It runs existing deterministic specialist tools:
  repository map sample, test inventory (NOT test execution), static scan,
  budget snapshot and audit-chain check. It does not call Gemini, edit a file,
  push a branch, schedule a workflow or deploy.
- Durable output contains zero provider tokens, exact revision and bounded
  numeric evidence, not raw source, file names or private logs. Failure cannot
  be reported as completed. The exact local revision is not independently
  authenticated as the remote branch head.

## Verification
205/205 pytest tests passed offline with --disable-socket --allow-unix-socket
(17.43 seconds); 9 new tests exercise REST-mocked Firestore including replacement,
concurrent approval, nonce expiry/stop/pause, idempotency ambiguity, pending cap,
mode enforcement, wrong/dirty checkout and cancellation. In the audit test actual
local Git and specialist tools run on a synthetic local V5 fixture, against a
mocked bridge/Firestore. Model discovery and completion are asserted not called.
No production credential or legal data used. No live Firestore or GitHub Actions
run, billing check, deployed restart or real V5 checkout audit established.
Fresh local audit verification and Python compile run separately.

## Release gates
Requires approved release-bound CI, a dedicated Firestore IAM and quota check
and owner-enabled authority, live non-production restart/stop/lease verification,
and a correctly pinned V5 checkout. The V5 UI still requires capability-aware
presentation of revision/metrics; its draft transport remains separately reviewed.
No arbitrary engineering command/patch writer, automatic PR, live external
delegation, verified corpus recovery, or production deployment was added.
GitHub Actions pre-claim consumption and other account workloads are not bounded
by the internal reservation alone; free-tier operation must be confirmed before
running an actual worker. Offline OpenHands jobs still require durable storage.
Rollback: leave this draft unmerged; if later approved and merged, revert the
commit through review and disable audit mode. Keep records for forensic review.
