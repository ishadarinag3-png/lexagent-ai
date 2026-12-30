# RC1 — Cloud lease clock and worker recovery (2026-12-29)

Parent: PR #19, 0968f676ff2623cdbf9d7dd8880d31181730131f. Recovered local Git tree matched 5f7556d6a0959887a13544aebafd967b2d3b398f.

## Defects and repair
- Firestore document updateTime describes a past modification, not the current read. Using it as the lease clock can keep expired leases alive across API/worker instances. It is now only used for CAS. Current authenticated HTTPS response Date advances a monotonic anchor, never rewinds it; when no such timestamp exists, use the execution authority host's UTC clock (not caller/worker time). HTTP Date has second precision. Live proxy/header behavior and server time synchronization are deployment gates.
- Ambiguous job creation must match the full goal, agent roster, mode, and worker assignment, not the goal alone. Exact duplicates still reconcile without a new job.
- Preserve fenced claims, quarantine of uncertain in-flight effects, ordered bounded receipts, strict free-tier controls, all 21 agents, existing rules/config and website data.

## Offline verification
Initial five regression cases against parent: 0 passed (4 failures, 1 error). After fix, seven targeted tests pass:
- Expired in-flight task is quarantined; expired stale heartbeat is denied.
- Current response Date, not old modification time, advances authority; old responses do not rewind it.
- All 21 roles complete via simulated REST conditional writes over separate execution-authority instances; replacement worker resumes after ten completed roles, stale fence rejected, independent auditor receives 20 receipts.
- Real local Git repository map and V5-target checkout guard on a synthetic checkout, with tool metrics delivered to the replacement worker; dirty source rejected. This is not the live V5 repository or a deployed agent.
- Ambiguous create rejects a different worker/roster, identical payload reconciles.

Existing offline tests: local execution audit 6/6, atomic delegation 7/7, handoffs 8/8, persistent owner sessions 10/10. Total 38 passing targeted tests. Compileall, diff check and isolated CLI audit pass (GENESIS; nonempty audit also tested). Full pytest unavailable; pinned dependency suite not run. Simulated Firestore HTTP transport and fixture specialist results, not live providers or a distributed deployment.

V5 PR #9 verified still draft/open at edc250adc2b1e417bdd94bc5e93c8f1de52d6cba; no website edits. Live IAM, HTTP Date behavior, full pinned suite, actual distributed provider execution, verified legal ingestion, actual website integration and schedules remain unverified. Do not merge, deploy, activate schedules, or invoke paid services. Rollback by closing draft. Parent untouched.
