# Sprint 10 — Missions Route Integration Proposal (not executed)

Status: proposal only. Antigravity owns live-agent activation (PR #52,
`feat/live-agent-cloud-readiness` @ `393b781`, base Sprint08 `25d05cc`);
Codex owns 21-agent orchestration. No missions code was modified in
Sprint 10.

## Current state (Sprint 09 audit)
- `legal_engine_api` search/verify route through
  `lexagent/runtime_pipeline.LegalRuntimePipeline` (deterministic
  proposer default, selective graph, FP safeguards, audit hash-only).
- Missions route still uses the pre-existing router proposer; it does
  not pass through the runtime pipeline safeguards/audit.

## Compatible integration proposal
1. Rebase PR #52 onto integrated PR #51 head (post-Sprint10) and
   re-review: live path must not bypass runtime safeguards,
   `publication_allowed=false`, or Gate 0.
2. Missions handler calls `LegalRuntimePipeline.verify_claim` /
   `search` for legal verification steps; live-agent steps remain
   Antigravity-owned behind WIF + exact-SHA dispatch + owner approval
   (P1-6 billing/credential binding still open).
3. Parity test: same claim via missions route and runtime pipeline
   yields same decision/reasons (downgrade-only).
4. Rollback: missions route flag off -> deterministic pipeline only.

Owner decisions required: rebase approval, billing proof, credential
binding, live dispatch approval. None granted or executed here.
