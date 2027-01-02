# W02 production security readiness

Reviewed the CI-green PR #56 checkpoint `5eb85f01d2993c60d73de786e6b7e9099cb575b5`. The implementation touches authentication and its tests. The A2A and legal evidence review uses the existing runtime and offline fixtures.

## Rate limits and passkeys

`lexagent/auth_rate_limits.py` uses SQLite transactions to check and record a rolling 60-second limit. Independent processes on the same database serialize updates. Login keeps the 10-failure threshold and clears the bucket after an accepted owner credential. Privileged API failures retain the 30-event threshold, and each valid service credential has a 120-request limit across client addresses. Expired events are removed, each policy has a capacity ceiling, and limiter storage errors return 503. An availability trade-off is that a full policy denies new events until entries expire. Monitor saturation and maintain trusted proxy configuration. The app continues to rely on the ingress to sanitize forwarded headers.

Persistence requires a stable SQLite volume and applies to workers opening the same file on one host. Separate replicas with separate disks, including Cloud Run replicas, each have their own limit. A shared enforcement point is still required before treating these limits as fleet-wide. SQLite adds no service, provider call or third-party quota.

`lexagent/passkey_store.py` prepares owner- and RP-bound storage for verified public keys and counters. It applies atomic counter updates and audited targeted revocation. Revoked IDs stay reserved. Recovery tests sign in with the existing owner credential and exercise the storage revocation operation separately. The store trusts its eventual caller to authorize mutations and consume a fresh one-use WebAuthn challenge. Zero-counter authenticators depend on challenge replay prevention. Live enrollment and assertion endpoints remain disabled. A shared credential and challenge store, fresh owner and CSRF binding, rollback protection for restored credential state, and physical-device testing are prerequisites for future enablement.

## A2A permission audit

Cross-checked `lexagent/agents.py`, `lexagent/agent_handoffs.py`, `lexagent/queue.py`, `lexagent/durable_execution.py`, `lexagent/chief.py`, and `lexagent/antigravity_adapter.py`. Every agent declares the common denials and has disjoint listed allow and deny sets. Counts below describe the logical registry. Runtime tool availability is the subset mapped by the adapter and its policy callbacks.

Cloud handoffs come from server-selected completed steps, bind to a run and target, and enforce the worker lease and next-step order. Ordinary agents receive successful Chief, predecessor and role-relevant evidence within a five-receipt limit. The independent auditor can see negative outcomes. The table shows additional cloud sources by role. Chief is the only declared delegator.

| Agent | Listed tools | Approval categories | Additional cloud sources |
|---|---:|---|---|
| chief-supervisor | 8 | `production_deploy`, `merge_to_main`, `destructive_operation`, `financial_commitment`, `credential_change`, `publish_judgment` | None listed |
| software-architect | 5 | `major_refactor`, `dependency_addition` | None listed |
| frontend-dev | 7 | `dependency_addition`, `merge_to_main` | software-architect |
| backend-dev | 7 | `credential_change`, `dependency_addition` | software-architect |
| database-engineer | 5 | `sensitive_db_write`, `destructive_operation`, `firestore_rules_deploy` | software-architect, backend-dev |
| fullstack-integrator | 7 | `credential_change`, `permission_change` | software-architect, frontend-dev, backend-dev, database-engineer |
| ui-ux-designer | 5 | `brand_palette_change` | frontend-dev, software-architect |
| qa-testing | 6 | None listed | fullstack-integrator, backend-dev, frontend-dev |
| debugging-repair | 7 | `merge_to_main`, `production_deploy` | qa-testing, backend-dev, software-architect |
| sci-research | 7 | `publish_judgment` | None listed |
| phhc-research | 7 | `publish_judgment` | None listed |
| judgment-verifier | 5 | `publish_judgment` | sci-research, phhc-research |
| statutory-research | 5 | `publish_judgment` | judgment-verifier, sci-research, phhc-research |
| rag-engineer | 4 | None listed | judgment-verifier, statutory-research, database-engineer |
| legal-content | 4 | `publish_judgment` | judgment-verifier, statutory-research, rag-engineer |
| cybersecurity | 6 | `permission_change`, `credential_change` | database-engineer, backend-dev, fullstack-integrator |
| devops-deployment | 7 | `production_deploy`, `merge_to_main`, `credential_change` | cybersecurity, qa-testing, fullstack-integrator |
| website-monitor | 6 | None listed | devops-deployment, cybersecurity, qa-testing |
| performance-optimizer | 6 | `dependency_addition` | website-monitor, qa-testing, software-architect |
| resource-cost-manager | 4 | `financial_commitment` | performance-optimizer, website-monitor, devops-deployment |
| independent-auditor | 8 | None listed | None listed |

The local queue tests cover same-run dependency and worker binding, concurrent claims, and rollback when the message write fails. Cloud fixtures cover all 21 roles, stale leases, wrong run, ordering, receipt mutation and auditor fan-in. The general `TaskQueue.send_message` helper accepts caller-supplied identities and is trusted internal code. It is separate from the fenced handoff path. A2A receipt digests detect unexpected changes during canonical comparison. Sender identity comes from the server's lease and checkpoint, since an unkeyed digest provides no sender authentication on its own. Live SDK permission behavior was outside the offline checks.

## Legal evidence audit

| Area | Verified with offline fixtures | Remaining gap |
|---|---|---|
| Prompt injection | Primary ingestion recognizes the fixture, quarantines it and leaves the independent verifier's evidence selection and verdict unchanged. Hybrid GraphRAG has an independent quarantine test. | Structured insertion in `HybridLegalRAG.add_document_chunks` assumes its callers supply trusted chunks and initializes the safety flag. Review and separate trusted fixtures from external ingestion before broadening that interface. |
| Malicious-document quarantine | Primary ingestion stores the quarantine collection consistently for the document, chunks, sparse index and embeddings. Default evidence retrieval excludes quarantine and Academy collections. The proposition guard ignores unsafe evidence. | Treat the explicit quarantine review path as untrusted content. A pattern scan cannot establish document safety for every format or attack class. |
| Evidence tampering | PDF signature tests reject changed signed bytes. The audit-chain fixture detects a changed event. Receipt tests reject changed handoff evidence. | The independent RAG verifier reads indexed text and carries document SHA-256 metadata into the evidence span. It does not recompute source-byte or chunk integrity on each retrieval. A database mutation therefore falls outside the verified integrity boundary. A separately trusted manifest or verified chunk lineage is still needed. |

## Branch boundaries

PR #52 is the ancestor for this work. The #54 reliability lane at `bc5b167` and the #55 Muse research lane at `ab1b976` have no file overlap with W02. The comparison with #54 still carries the earlier add/add conflicts inherited from #52 in `lexagent/colab_embeddings.py` and `tests/test_colab_embeddings_checkpoint.py`. The controlled Phase 1 workflow is outside the change set.
