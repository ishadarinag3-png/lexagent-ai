# RC1 — Atomic local Chief mission admission (2026-12-29)

Baseline: PR #17, 49baf6b66ab947707b123da0fed810ca64662163.
Cloud checkout previously blocked; recovered all 124 tracked regular-file blobs through the authorized GitHub connector. Each matched its Git object ID; reconstructed baseline tree matched b5cc8d70e2edb63c206e0cccaa01dc04ab37c66c. Local Git history is a snapshot only; remote candidate is based on the original commit.

## Changes
- Chief admits the entire validated DAG, delegations and hash-chain events in one SQLite write transaction. A failed write leaves no partially admitted run. Unknown/missing/forward dependencies, duplicate agents and incomplete independent-audit fan-in are rejected.
- The execution-control stamp captured before planning must still match at admission. A stop/resume while planning cannot silently authorize stale work.
- Incomplete pre-existing nonterminal checkpoints cannot automatically resume. Inspect them before submitting a new mission.
- Existing 21 identities, scoped tools, security/config/rules, cloud receipts, educational material and workflows preserved. No new permissions or model calls. This change addresses **local** admission, not distributed Firestore transactions.

## Verification
Initial four regression tests: one passed, three failed against recovered baseline. Final targeted offline runs:
- test_rc1_atomic_delegation.py: 7/7 (including Chief + 20 specialists, 19 independent-audit handoffs through fixture tools; real SQLite atomic rollback; restart after checkpoint failure; actual deterministic cost plan).
- test_rc1_agent_handoffs.py: 8/8.
- test_persistent_owner_device.py: 10/10 (mock Firestore transport).
- Python compileall: passed. Git diff --check: passed.
- Fresh isolated CLI verify-audit: SQLite OK, empty GENESIS chain; nonempty chains separately verified in tests.
- Full pytest suite not runnable: pytest absent in this execution environment. Existing dependency lock unchanged. No live provider, remote Firestore or CI run requested; no paid calls.

Current Academy target: crimimal-law-updation-v5-antigravity, default commercial-launch. V5 PR #9 remains an open integration candidate; no website changes were made. Keep Civil Academy isolated per AGENTS.md. Production acceptance requires full dependency-matched test suite, independently reviewed cloud concurrency/restart and real provider/tool execution, authorized website and legal ingestion integration, live auth/IAM, and verified scheduled operations. Do not merge, deploy or resume paused schedules from this candidate. Rollback: close isolated draft; PR #17 untouched.
