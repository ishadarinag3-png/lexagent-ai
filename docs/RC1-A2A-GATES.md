# RC1 supervised 21-agent communication checkpoint

Draft only; not production approval. Parents: combined RC1 PR #13
`66e9741bbd1ad39b8a17fa06849b2c136dfa24a2`, communication PR #14
`05de994804e0d9cd05ffbad726691dca537a9fe5`. Nonoverlapping RC1 changes
preserved; no workflow, security/config, agent registry, Firestore rules, or legal
corpus edits. No live service, billing, deployment, migration or merge.

## Protocol

- Local Chief claims a run-bound prerequisite receipt batch and exact lease
  attempt/control stamp. Before dispatch, checkpoint only under that claim.
  Outcome and digest-only Chief report commit together; reject expired, replaced,
  stopped/resumed, disabled, or no-longer-approved claims. Recovered lease updates
  are serialized. Existing local DAG constraints and auditor negative evidence remain.
- Durable cloud begin-step commits the canonical job, in-flight agent, receipt
  batch and append-only audit in a single conditional Firestore REST commit.
  Queued/test-all runs enforce the server-selected order. Ordinary specialists see
  successful Chief plus latest successful predecessor; independent auditor sees
  every prior outcome (including failures). The receipt binds version, run,
  sender, recipient, outcome, usage, and allowlisted numeric metrics by SHA-256.
  The real CloudBridgeClient validates the batch and passes it to the actual
  worker step. Receipts reference sanitized telemetry, not raw prompts or responses.
  A successful receipt proves the stored result exists, not its factual accuracy
  or an independent cryptographic signature by a specialist.
- Bounded at 21 identities and finite selected steps. Cloud committed checkpoints
  permit new fenced worker recovery; ambiguous in-flight steps are quarantined,
  not automatically delivered twice. Local retries remain bounded. Fixed V5
  deterministic audit/repair authorization is preserved; no provider authority added.

## Offline evidence (2026-12-29)

All 114 RC1 base-tree blobs accounted for, including 3 files supplied from
the independently verified communication branch; exact 115 fetched combined blobs.
Existing combined baseline: 266 passed, exit 0. New cloud tests: 8 passed,
including all 21 identities through actual local CloudBridgeClient/FastAPI
with a versioned synthetic Firestore REST transport and fixture tools.
New SQLite fence tests: 5 passed. Final complete reconstructed source-tree suite:
`pytest -v --disable-socket --allow-unix-socket`: 279 passed, 1 blocked-DNS warning,
exit 0 (31.67s). `compileall` exit 0. Fresh SQLite `verify-audit`: exit 0,
GENESIS/zero records (nonempty chain tested by the local Chief suite).
No live provider calls or CI initiated by this implementation.

## Acceptance gates

| Gate | Evidence |
| --- | --- |
| All 21 registered; Chief-to-specialist and specialist-to-specialist | Offline local + REST bridge fixtures pass |
| Canonical durable receipt and delivery | Offline versioned conditional commit test passes |
| Run/recipient isolation and typed metadata; negative auditor evidence | Offline regression tests pass |
| Duplicate/concurrent claim, expired/replaced worker, emergency stop | Offline local and cloud regression tests pass |
| Bounded ordered cloud run + local retries | Offline tests pass |
| Restart/reclaim and ambiguous-effect quarantine | Offline versioned fixture and temporary SQLite pass |
| Combined regression and audit | 279 passes; compile/audit exit 0 |
| Independent review + actual production Firestore/IAM/time/cold-start | Not verified |
| Real LLM semantic collaboration, live external Muse/Bob/Dot/etc. integration | Not verified; separate authorization |
| V5 release validation at the exact new combined candidate | Not verified; existing V5 points at an earlier head |

The offline protocol is not an arbitrary multi-agent chat system: receipts are
bounded, allowlisted evidence, not unreviewed instructions or free-form result text.
Legacy internal SQLite generic queue methods are not a remote authenticated
messaging API; only the Chief supervised path uses the new local result fences.
Fencing does not undo already-started tool side effects. No independent review
or real distributed infrastructure validation is claimed. A worker and server
must use compatible receipt protocol revisions; do not deploy either separately.
Rollback before acceptance: close the isolated draft; previous branches unchanged.
