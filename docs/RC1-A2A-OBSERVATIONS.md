# RC1: bounded observation handoffs
Date: 2026-12-29. Baseline: LexAgent PR #15, a0202092765e17dfcf9d24fb4fd13b471eff0891.
V5 compatibility reference: PR #9, edc250adc2b1e417bdd94bc5e93c8f1de52d6cba.

## Scope
- All 21 existing roles retain their identity and ordering. Existing evidence is projected to source-role-specific booleans and bounded integer counters. Raw text, URLs, citation strings, IDs, credentials and instructions are excluded. Observations are worker-reported advisory facts, not independent verification of legal authority, budget or tool authority.
- Version 2 receipts bind observations into the digest. Version 1 remains for outputs with no observations. Fixed role-aware fan-in allows at most five prior receipts for ordinary specialists; the independent auditor receives up to 20, including adverse statuses. No new dynamic delegation, execution permissions or cross-run access.
- Cloud worker independently reconstructs the expected ordered batch from acknowledged outputs before dispatch and fails closed if a receipt is dropped, substituted or reordered. Existing fencing, checkpointing and execution control remain in place.
- Court research findings can reach the judgment verifier from both SCI and PHHC; legal content receives relevant verifier, statutory and RAG findings. This is structured signal exchange, not raw legal research transfer.

## Evidence (offline)
- Exact baseline 119 tracked blobs matched.
- Initial regression run against baseline: 4 failed, 1 passed (missing fan-in, invalid evidence projection and incomplete batch accepted). After repair, focused 13 passed; added seven tests in total.
- Full Python suite: 286 passed, 1 warning, exit 0 (38.39 seconds). The warning is the socket-blocking plugin; provider networking was not permitted. Compilation and diff whitespace check passed.
- Fresh isolated SQLite audit CLI passed with an empty GENESIS chain; non-empty chain integrity and durable fixtures covered by the full test suite.
- All 21 roles emitted typed observations in a synthetic run, receipt batch bounds held, persisted run under 120 KB, the auditor received all 20 prior outputs, and an actual prompt builder consumed the safe observations using a mock router. Failure/restart and stale fence cases tested against a conditional-commit Firestore fixture.
- Exact V5 server-side sources and selected tests were blob-verified; 24 tasks/transport/provisions unit tests passed using mocked fetch. Separate local-only cross-language boundary check: actual FastAPI TestClient produced authorized and unauthorized service responses from the completed 21-role synthetic run, then the exact V5 status client consumed those captured responses; two Node tests passed (21 agents and completed run; wrong token returns 401). No V5 changes. Not a full V5 build or full suite.

## Release gates and rollback
No deployment, merge, paid provider invocation, live Firestore calls, credentials or permission changes. No new legal materials. This is a draft candidate, not production readiness. Independent regression review, deployed distributed concurrency/restart proof, actual authorized provider reasoning and end-to-end production checks remain unverified. Compatible v1 receipts do not imply mixed old/new worker-server rollout safety: use matched server and worker versions and drain/fence pending runs before deployment or rollback. If a regression occurs before rollout, discard this isolated branch and keep the PR #15 baseline. Do not resume observation-bearing jobs with old workers without a reviewed compatibility plan.
