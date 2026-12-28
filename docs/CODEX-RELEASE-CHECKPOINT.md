# Codex integration checkpoint (28 December 2026)

**Not approved for deployment.** Combined PR #4 at c31b4ae2f1e7f834c1edcaa69f2154a04ed208b6
with the newer PR #2 head ac0579ed5a547a26ba44cae8a43539b0a58689c3 using a
three-way reconciliation from their common ancestor. PR #1 and #3 are already
ancestors of PR #4. V5 #1 a0172ea0327e26caaf1c0f92c0433b42532b13bc and QA #2
f5e2230037551649990a72c5d3da4544c94282c9 are pinned existing work; no V5
content or active branches modified. No IBM Bob sign-off is represented.

## Implemented
- Strict cloud budget evidence, fresh UTC day/month, integer nonnegative counts,
  before initialization, discovery, and subsequent specialists; all CLI aliases
  use the same worker. No credentialed standalone fallback.
- Real default Gemini / external compatible HTTP transports require shared
  reservation before each attempt, including retries; direct model discovery
  likewise requires a shared request reservation. Injected mock client/transport
  remains available for offline tests only. Live SDK Gemini execution is locked
  because its individual requests do not have the verified reservation boundary.
- The reserved budget uses a dedicated Firestore authority document and an
  atomic conditional commit with both the counter update (updateTime) and an
  immutable reservation receipt (exists=false). Contention, missing evidence,
  ambiguous commit response, missing permission, and caps fail closed.
  No production documents were created or accessed.
- Default authority search and list filter before ranking/limiting. A record needs
  non-sample status verified/approved/published AND explicit boolean authenticity
  and injection-safety evidence. Legacy status alone does not qualify. Owner
  review and internal educational scopes preserve records. Publication transitions
  also require the evidence. No legal authenticity claim is made for synthetic
  fixtures, and no real corpus was read. MCP remains status-only.

## Required deployment prerequisites (not performed)
The dedicated LexAgent Firestore database would need owner-provisioned and
independently reconciled daily authority documents in lex_budget_authority with
document ID UTC YYYY-MM-DD. Required fields are date (string), enabled and
free_tier_verified (boolean), calls, tokens, request_cap and token_cap (Firestore
integers matching server settings). Do not set counters to zero without checking
existing usage. Missing document is intentional denial; there is no auto-reset.
Reservations are conservative and never auto-refunded after ambiguous delivery.
The token estimate is not a provider guarantee, and neither the provider's
billing mode nor a provider hard spend cap has been proven. The Actions snapshot
still uses local accounting; durable monthly CI reservation/reconciliation and
distributed emergency-stop fencing remain release blockers.

This change stores only reservation metadata, not instructions, credentials,
legal material or full execution records. OpenHands and service-task job
metadata, atomic distributed claim/approval/state transitions, persistent
scheduling, cross-instance stop/cancel/resume, true Firestore integration and
cold-instance production recovery remain incomplete. A passing simulated
cold-start limitation test is not proof of recoverability. Do not enable live
OpenHands. Existing 21-agent functionality remains covered by regression tests.

## Verification and rollback
Use pinned requirements, pytest with socket blocking, compileall, and verify-audit
on a fresh temporary DB. Release CI and V5 cross-service tests must be rerun at
the final candidate SHA; no remote CI claim is made here. V5 #2's separate
aggregate test fix is not duplicated. Existing educational content is unchanged.
Roll back before merge by abandoning this candidate branch; no production
migration was performed. After authorized release, use normal revert commits
and preserve all audit receipts. Never delete real data to reset a budget.
