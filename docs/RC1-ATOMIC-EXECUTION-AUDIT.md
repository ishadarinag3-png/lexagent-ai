# RC1 — Atomic local execution evidence (2026-12-29)

Parent: PR #18, de0f80ee325f7f7b9c2e46a2198ceb476a15948d. Local baseline tree matched its tested Git tree d819526fcfc769162447a09eb1d983fb79b5394e.

## Findings and repair
A SQLite audit insert may fail after a lease/handoff, supervised result/report, blocked state or expiry recovery has already committed. This permits unaudited state and evidence to be visible to subsequent agents. Also, Chief previously caught a result-commit exception as though the specialist tool had failed, attempting a second outcome.

- Append the corresponding hash-chain event inside the same write transaction as each of these transitions. Failure rolls back task change and any receipt/report.
- Distinguish exceptions from tool execution from exceptions committing the result. Propagate the latter; do not invent a second specialist outcome.
- Preserve earlier attempt/control/expiry fences, receipt data minimization, role identities, safety and budget controls. No cloud execution or generic completion/reassignment API redesign.

## Actual offline checks
- New targeted test_rc1_atomic_execution_audit.py: 0/6 on baseline, 6/6 after fix (SQLite trigger fault injection; valid result digest and audit chain; no duplicate outcome on commit failure).
- Existing test_rc1_atomic_delegation.py 7/7; test_rc1_agent_handoffs.py 8/8; test_persistent_owner_device.py 10/10. Total 31 passing targeted tests. Fixture specialists and mocked Firestore where applicable, not real model or deployed agents.
- compileall and diff check passed. Fresh isolated CLI verify-audit passed; nonempty chain tested in unit tests.
- Full pytest remains blocked by absent pytest/dependency-matched venv. No CI or external provider run requested. No paid calls.

This fixes local audit atomicity, not exactly-once external effects: a leased tool might run again following expiry/recovery after its result cannot commit. Live distributed Firestore/worker tests, full pinned-dependency suite, actual V5 integration and scheduled cloud operation remain release gates. No production merge, deployment, schedule changes, data migration or website modification. Rollback: close draft; parent PR #18 untouched.
