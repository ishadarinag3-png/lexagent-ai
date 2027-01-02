# Sprint 09 Production-Path Architecture & Module Inventory

Date 2027-01-02 · PR #51 · `publication_allowed=false` · Gate 0 OPEN · Level A 0

## Production path (integrated Sprint 09)

```mermaid
flowchart TD
  A[FastAPI api.py:create_app] --> B[legal_engine_api routes<br/>search / claims-verify / corrections]
  B --> C[runtime_pipeline.LegalRuntimePipeline]
  C --> D[Query expansion<br/>PA/HI dictionary + transliteration]
  D --> E[legal_rag.HybridLegalRAG<br/>BM25 FTS5 + TF-IDF + dense fail-closed]
  E --> F[Citation-aware rerank<br/>exact pin, explicit superseded demote]
  C --> G{Selective graph route?<br/>amendment/treatment/temporal/<br/>conflict/multi-hop only}
  G -- yes --> H[legal_graph.LegalGraph<br/>bounded traversal, verified edges]
  G -- no --> I[Evidence sufficiency safeguards<br/>FP downgrade supported to abstain]
  H --> I
  I --> J[legal_verifier.IndependentLegalVerifier<br/>deterministic default, no live LLM]
  J --> K[Draft correction<br/>pending_owner_review, original preserved]
  K --> L[Human review queue / dashboard<br/>approve is not publish]
  C --> M[legal_runtime_audit<br/>query SHA-256 only, persistent]
  J --> M
```

Missions route still uses the pre-existing verifier with router proposer
wired; migrating it / any live-LLM default is an owner decision (Antigravity
lane), not done here. No publish endpoint exists.

## Module inventory (consolidation status)

| Module | Role | Status |
|---|---|---|
| `lexagent/runtime_pipeline.py` | Production facade: expansion, rerank, selective graph, safeguards, audit | **Runtime (new S09)** |
| `lexagent/legal_rag.py` | Hybrid retrieval, chunking, citation edges | Runtime |
| `lexagent/legal_graph.py` | Graph schema/traversal/treatment/temporal | Runtime |
| `lexagent/legal_verifier.py` | Claim extraction, 3-stage verifier, CorrectionStore | Runtime |
| `lexagent/legal_engine_api.py` | Authenticated legal routes via facade | Runtime |
| `lexagent/legal_embeddings.py` | e5 adapter, fail-closed, interchangeable config | Runtime (optional) |
| `lexagent/retrieval_sprint05.py` | Dictionary/transliteration/rerank source | Now imported by runtime; benchmark parts eval-only |
| `lexagent/verification_safeguards_sprint07.py` | FP safeguard source | Now imported by runtime/verifier |
| `lexagent/reliability_sprint09.py` | Proposition-slot safeguards + challenge evaluation | Eval; safeguards are the S10 runtime-import candidate |
| `lexagent/benchmark_sprint03/04/06/08.py` | Frozen benchmark generators/evaluators | Eval-only, frozen hashes preserved |
| `lexagent/graph_sprint07/08.py` | Graph delta/destination-doc evidence | Eval/evidence-only |
| `lexagent/hybrid_v2/` | Owner Patch V2 (saving clause wired in verifier) | Mostly eval; guard runtime |
| `lexagent/review_dashboard.py` | Local review UI, hash-chained audit | Local runtime |
| `scripts/review_package_sprint07/08.py` | Offline package builders | Local; S08 builder is current (latest-snapshot capable) |

Duplicate retrieval/graph stacks remain (audit P2-1): consolidation this
sprint is facade-level (single production entry), not deletion, because
frozen benchmark hashes depend on eval modules. Deleting eval modules
would destroy reproducibility evidence.

## Audit findings disposition

See `docs/AUDIT-SPRINT09-FINDINGS.md`: P1-3 (production divergence)
repaired by runtime integration; P1-4/P1-5 resolved; P1-1 retained
(dev near-twins, xfail kept); P1-2 partially repaired (fresh challenge
FP17→FP3, target zero missed, human validation 0). P2: CSV/dashboard
mostly resolved; duplication/dead-code/graph-standard/hash-scope/
dictionary-provenance documented retained; embed-env + regex-quarantine
proposals for owning lanes.
