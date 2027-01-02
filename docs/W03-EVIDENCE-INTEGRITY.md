# W03 evidence integrity

The Codex lane starts from draft PR #56 at `85463035b3151ed634d45e5c4ef77e039a4cce82`, with CI run `53340887285`. Gate 0 is open and publication is disabled.

## Acceptance criteria

| Task | Acceptance criteria |
|---|---|
| Ingestion | Reject invalid formats, identifiers, source/host pairs, schema, references and supplied SHA-256 values before creating searchable records. Owner uploads and external envelopes cannot assert primary-source authority. Quarantined text stays out of indexes. |
| Evidence | Bind original bytes, normalized indexed content, chunk identifiers and locations, source and versioned extraction/index metadata. A changed row, original, index or audit receipt is unable to support a verified answer. |
| Integration | Check both primary and context chunks before use. Preserve legal abstention, authority boundaries and synthetic benchmark outcomes. Exercise all 21 existing roles with rejected ownership, fencing and duplicate events. |
| Checkpoint | Run focused and full offline regressions, benchmark comparison, audit verification, independent review and re-review. Record exact draft head and CI receipt. Stop a task after at most five repair attempts. |

## Trust boundaries

The owner-authenticated upload accepts PDF, UTF-8 text, HTML and structured JSON. It checks the source code against the named host and can compare a supplied SHA-256. A URL in an upload is a provenance claim. The upload therefore enters discovery or quarantine. Existing internal primary ingestion can attest a registered source; that boundary still trusts the approved caller's source-acquisition process. Source validation and legal authenticity remain separate. NEVA bill intake and the compatibility aliases used by older adapters are discovery-only, pending source review with Muse.

External bundles preserve provenance and their claimed document hash in a distinct evidence namespace so a claimed hash cannot reserve the identity of a real original. Caller-supplied treatment status and primary authority cannot enter evidence. The in-process structured seeder is for vetted text and synthetic fixtures. Its manifest identifies this provenance and has no original-document SHA-256. The standalone Hybrid V2 reference index applies schema, text, identity and FTS consistency checks without asserting original source verification.

The primary manifest binds all persisted document metadata, ordered normalized chunks, and per-chunk text, document ID and references using SHA-256. Insertion and the audit receipt share a transaction. Retrieval compares the current document, original bytes, chunks, manifest, audit receipt and sparse index, and returns adjacent context from the same checked WAL read snapshot. It writes quarantine separately and checks that the manifest generation still matches. Dense vectors remain ranking hints. A mismatch creates a durable quarantine record and an audit event. Legacy records without a seal abstain. A checksum-pinned internal re-extraction from an approved source can rebuild a matching legacy record from original bytes while preserving its historical position, or replace a discovery copy. Quarantined records require separate review. This sprint does not certify any pre-existing corpus.

The SQLite audit chain and manifest detect inconsistent or isolated changes. A privileged actor able to rewrite the complete database and audit chain is outside the trust boundary. Production rollback detection needs an independently retained checkpoint. File, extraction, and malware scanners have limits. Legal evidence still requires source verification and human approval.

## Coordination and integration

Muse's PR #55 at `e3d7afe` owns `GRAPH-VAL-002` and graph source resolution. PR #54 at `bc5b167` owns Colab embeddings and reranking. W03 leaves both graph validation and embedding internals alone. The shared RAG and HTTP files have narrowly scoped evidence-boundary edits.

The sprint follows the selection and verification gates in Muse's existing autonomous loop. Its current ledger has no Codex lane. The draft branch and this checkpoint record W03 work while leaving the shared ledger under Muse ownership. The checked-out Muse loop passed seven tests and selected `GRAPH-VAL-002` with Gate 0 open, publication false and a five-repair cap.

The all-role test rejects another worker, an invalid fence and duplicate begin for every role. Existing suites exercise lease expiry, persisted resume on a new worker, concurrent claim and independent auditor access to negative evidence. No live agent activation is part of these checks.

## Distributed security assessment

| Option | Evidence and blocker |
|---|---|
| W02 SQLite | Existing process-concurrency and restart tests establish a shared-file limit. Independent ephemeral volumes each have independent quotas. |
| Existing Firestore state | A conditional transaction could atomically increment a rate bucket or consume a bound, time-limited challenge across replicas. Reads, conditional writes, stale-record cleanup and contention require capacity and cost evidence. Free-tier availability alone cannot guarantee strict ₹0. |
| Existing ingress | A platform limit could cap requests before the application, subject to verified routing and free quota. It cannot supply atomic WebAuthn challenge consumption. |

Keep SQLite for one persistent volume. A future distributed challenge must bind the owner session, RP and ceremony purpose, and atomically consume the one-use value before issuing a session. No shared backend is enabled or certified by W03. Live passkey enrollment stays disabled pending physical-device verification and explicit approval. Native scheduling capability alone does not establish a zero-additional-cost autonomous runner.

## Independent review and replayable checks

The read-only review initially passed 29 focused tests and identified compatibility, recovery, read-lock and export issues. The repair re-review passed 47 tests and identified a historical version regression. W03 then preserved the legacy version and parent and added a regression with an older original and a newer authoritative successor. Final independent re-review passed 48 tests in 6.28 seconds and found no remaining code blocker for this draft checkpoint.

The final frozen synthetic benchmark output was byte-identical to the starting commit across 17 retrieval queries and 11 verification claims. SHA-256 of each JSON output was `f802464424d065cf2c6c0be629f1fced5eb9510755b208f0ac31c1cb34f3c830`. Synthetic citation accuracy and supported recall were 100%, false verification was 0%, and abstention was 9.09%. These results measure the offline fixture, not live legal accuracy.

Before production evaluation, rehearse the source and corpus migration, load-test RAG on the expected corpus size, and retain an independent audit checkpoint. Review discovery-only legacy adapters with Muse. Separately validate distributed limits and challenge storage without incurring charges. The next unblocked engineering task is an offline corpus migration and throughput rehearsal using approved fixtures. GitHub records the exact draft head and CI receipt.
