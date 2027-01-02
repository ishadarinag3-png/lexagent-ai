# W04 production-scale reliability and evidence assurance

W04 starts at draft PR #56, commit `bb0ec93955ce96ed277579b3cbbf96ad2e6fff87`, with successful CI run `53343068761`. The Codex lane owns the staging migration, checkpoint journal, shared-file challenge store, synthetic load harness and assurance tests. Muse retains `GRAPH-VAL-002` and the autonomous-loop ledger. Antigravity retains Colab embeddings and reranking. W04 uses the existing bounded development cycle and records its work and review in the same draft branch. Gate 0 stays open, publication stays false, and the 21-agent registry is unchanged.

## Acceptance and checkpoint record

| Task | Acceptance checks | Failure and repair evidence |
|---|---|---|
| W04 corpus staging | Checksum-pinned source, no-write dry run, sparse index verification, preserved IDs/versions, bounded transactions, replay and rollback | The first crash fixture depended on nondeterministic version tie ordering. It now accepts any valid two-result checkpoint, and a separate test kills the process inside an uncommitted write. Independent review found version ambiguity, missing-marker and missing-result cases. Conflicting lineages now quarantine, and completed staging is reconciled against the pinned source. |
| W04 audit retention | Private journal contains counts and digests, rejects deleted/changed audit rows, stale database snapshots and wrong receipts | Re-review required binding staging outcomes to a completion receipt. The final staging transaction records that audit event, and reopening recomputes its binding. |
| W04 shared security | One atomic challenge consumer and the expected login limit across processes sharing a volume. Isolated replicas show separate state. | Existing lease, stale-fence and duplicate-worker suites remain in the gate. Live passkey handlers remain disabled. |
| W04 adversarial integration | Malicious documents and forged provenance never become authority. Modified chunks and stale indexes abstain. A fenced handoff carries only bounded telemetry. | Frozen evaluation remains byte-identical to W03. |
| W04 scale | Report actual throughput, read latency, verification cost, memory, FTS growth, writer waits and migration reload time across three fixture sizes | Largest run is synthetic. Its throughput is not an authenticated legal-corpus capacity result. |

The release checkpoint is the draft branch head with its GitHub CI receipt. Unresolved production gates remain open. The next unblocked offline task is to rehearse custody transfer of a completion receipt to a differently owned verifier and repeat the load test with an approved fixture shaped like the target corpus.

## Staging operations

Use only a standalone, closed SQLite snapshot for a synthetic or explicitly authorized test corpus. Create snapshots through SQLite's backup facilities. Supply the SHA-256 obtained at the trusted export boundary and keep originals in a private flat directory. Dry run performs read-only validation and returns aggregate outcomes without creating staging. An example for a synthetic snapshot uses the recorded digest.

```bash
python -m lexagent.corpus_migration snapshot.sqlite3 --sha256 "$SNAPSHOT_SHA" --scope synthetic
python -m lexagent.corpus_migration snapshot.sqlite3 --sha256 "$SNAPSHOT_SHA" --scope synthetic \
  --staging ./w04-stage --batch-size 16 --max-batches 1
python -m lexagent.corpus_migration snapshot.sqlite3 --sha256 "$SNAPSHOT_SHA" --scope synthetic \
  --staging ./w04-stage --batch-size 16
python -m lexagent.corpus_migration ./w04-stage --sha256 "$SNAPSHOT_SHA" --rollback
```

Use `--scope authorized-test --originals-root PATH` only for approved fixtures with original files. The staging pipeline copies checksum-verified originals, preserves document/chunk IDs and version numbering, and rebuilds the sparse index with new evidence seals. Unsealed legacy rows are discovery-only. Ambiguous competing versions and unavailable parent lineages are quarantined. Dense vectors and graph relationships stay out of migration. The rollback transaction removes installed evidence and retains the journal, audit events and private copied originals for review.

A private staging database with one filesystem link and a matching source/scope claim is required. The operation is resumable by source ID. Interrupted writes roll back as a unit. Incomplete staging cannot supply evidence. The completion receipt binds the source SHA, scope, ordered outcomes and manifest roots. Reopen through the migration command to validate that binding before cutover. Retrieval checks the completed receipt's local hash and the selected document seals. The audit checkpoint below can protect the receipt externally. Production cutover and disposal of staging originals require separate approval.

## Independent audit retention

Append and verification support a journal outside the database directory. An owner-only directory (0700), single-link owner-only file (0600), append mode, exclusive writer lock and fsync form the local zero-cost implementation. Entries contain audit head, event count, prior receipt and checkpoint hashes. No record text or credentials are stored. Journal mutation, a database fork at an anchored prefix, a deleted suffix and an older database restore fail verification against the latest retained receipt.

```bash
python -m lexagent.audit_checkpoint append staging/corpus.sqlite3 /private/checkpoints/audit.jsonl
python -m lexagent.audit_checkpoint verify staging/corpus.sqlite3 /private/checkpoints/audit.jsonl \
  --expected-receipt "$LATEST_RETAINED_RECEIPT"
```

Subsequent appends also require the latest retained receipt. Retain that receipt and the journal under custody separate from the database writer before production evaluation. File permissions and locking do not make a journal immutable against its owner. A torn append fails closed and requires recovery from the independently retained copy. Uncheckpointed events after the last retained prefix cannot establish rollback protection on their own.

## Distributed security

The W02 SQLite rate limiter and W04 atomic challenge store work across processes that share a persistent file. Challenges store only digests and bind the session, RP and ceremony purpose, with expiry and one conditional consume. Live WebAuthn enrollment remains disabled. A second independent volume does not consume the first volume's challenge and has its own rate quota. This is a measured replica boundary, not shared enforcement.

The existing conditional worker-lease fixture covers stale fences, wrong owners, duplicate completions and restart recovery. Firestore transactions could provide shared conditional writes but introduce quota and availability dependencies. A single ingress limit could cover some request traffic without solving challenge consumption. Neither deployment has verified zero additional cost or genuine distributed acceptance results. Keep SQLite support and obtain separate shared-store architecture and physical-device approval before enabling live enrollment.

## Measured synthetic load

Measured in this Linux Cloud workspace using the committed `scripts/w04_load_assurance.py`. Each case uses a fresh database with two short chunks per synthetic document and local SubwordDenseEmbedder vectors. Two separate reader processes and two SQLite writer processes exercised the same file. Each case sampled 12 serial reads, 16 concurrent reads, and 20 writer lock attempts. Writers held transactions for 8 ms by design. Timing includes shared workspace activity during the test run. At these sample counts retrieval p95 is the slowest observation. Peak RSS is the largest observed process value in KiB, rather than the sum across processes.

| Documents / chunks | Ingest docs/s | Serial retrieval p50 / p95 ms | Concurrent retrieval p50 / p95 ms | Verify top eight p50 ms | Writer wait max ms |
|---|---:|---:|---:|---:|---:|
| 64 / 128 | 46.0 | 46.32 / 148.44 | 85.27 / 384.48 | 5.53 | 144.96 |
| 256 / 512 | 51.2 | 98.06 / 173.83 | 145.64 / 482.35 | 7.89 | 147.78 |
| 1,024 / 2,048 | 58.5 | 472.86 / 684.16 | 814.84 / 1,514.39 | 8.50 | 0.46 |

| Documents | SQLite bytes | Sparse FTS bytes | Peak RSS KiB | Full migration / resume after 16 docs (s) |
|---|---:|---:|---:|---:|
| 64 | 790,528 | 73,728 | 46,508 | 0.628 / 0.355 |
| 256 | 2,121,728 | 237,568 | 50,692 | 2.234 / 2.059 |
| 1,024 | 7,446,528 | 868,352 | 71,232 | 10.620 / 10.437 |

The restart timing reopens staging after a bounded first batch. Separate tests terminate workers both after a commit and during an uncommitted write. The verification timer measures another check of the returned evidence subset. It is a component measurement, not an estimate obtained by running an unverified legal answer. Lock wait varied with scheduling. The largest case had little observed writer-to-writer contention despite simultaneous reads. No legal corpus was used for this load test.

Full synthetic receipts are in [W04-SYNTHETIC-LOAD.jsonl](W04-SYNTHETIC-LOAD.jsonl). The 17-query, 11-claim frozen benchmark remained byte-identical to W03, with report SHA-256 `f802464424d065cf2c6c0be629f1fced5eb9510755b208f0ac31c1cb34f3c830`.

## Review and offline checks

The initial independent read-only pass passed 41 tests. The final independent re-review passed 51 tests in 42.14 seconds after the ambiguity, staging and completion receipt repairs. The broader focused suite passed 64 tests across migration, audit, evidence, handoff, leases and shared-file authentication.

The CLI `verify-audit` passed on fresh and populated databases. A separate owner-only journal round trip verified the populated database against its retained audit receipt. Python and JavaScript syntax checks passed. The branch and workflow receipts are recorded on draft PR #56. The #54 comparison retains the two earlier Colab conflicts. The W04 diff leaves Phase 1 and agent definitions untouched.
