# LexAgent AI — Backend Patch Integration Instructions (Codex / Antigravity / Linux Mint)

> **Scope:** Authoritative Python FastAPI backend (`ishadarinag3-png/lexagent-ai`). Do **not** replace Python persistence/security with JavaScript mocks. Do **not** cross-wire Civil Academy (PR #50) and Criminal Law V5 (`crimimal-law-updation-v5-antigravity`).

## 1. Bundle Contents
| Path | Purpose |
| --- | --- |
| `hybrid_retrieval_v2.py` | Indic Unicode normalization (`NFC`, Gurmukhi/Devanagari digits `੦-੯`/`०-९`, nukta folding, ZWJ/ZWNJ, danda), immutable `raw_text` + `raw_sha256`, pre-index prompt-injection quarantine, safe FTS5 query builder, RRF / DBSF / CombSUM fusion, overlap+hierarchy reranker, honest embedding backend probe |
| `graph_rag_v2.py` | `TemporalCitationGraphV2` bounded multi-hop BFS, cycle detection, temporal `valid_from`/`valid_to`, provenance SHA-256 trail, jurisdiction binding hierarchy, and **`run_graph_rag_pipeline()`** wiring GraphRAG directly into retrieval expansion, evidence ranking, and verification handoff |
| `verification_guard_v2.py` | `check_saving_clause()` (`BNSS s.531(2)`, `BNS s.358`, `BSA s.170`, `2024-07-01` cutoff), `verify_proposition_evidence(..., graph_context=...)` (rejects superseded/overruled authorities using GraphRAG!), `select_minimal_agents()`, and `AgenticLegalCoordinator` enforcing immutable `original_claim_sha256` across bounded retries |
| `test_hybrid_graphrag_v2.py` | Regression unit suite (`unittest`/`pytest`) proving Indic norm, injection quarantine, fusion, cycle detection, temporal overrules, end-to-end GraphRAG retrieval→ranking→verification flip, saving clauses, abstention, and dataset integrity |
| `eval_hybrid_graphrag.py` | Held-out EN/PA/HI deterministic fixture evaluation harness (Recall@K, MRR, nDCG@5, cross-lingual Top-1, injection block rate, GraphRAG baseline vs integrated comparison, abstention, saving clauses) |
| `benchmark_embeddings.py` | Genuine multilingual embedding benchmark comparing SQLite FTS5 BM25 baseline, `intfloat/multilingual-e5-large`, `BAAI/bge-m3`, and strictly gated `gemini-embedding-001` |
| `datasets/heldout_corpus_en_pa_hi.jsonl` | Synthetic EN/PA/HI legal corpus (real statutory refs + clearly labeled `[SAMPLE-*]` placeholders; zero fabricated real case citations) |
| `datasets/heldout_legal_en_pa_hi.jsonl` | 30 held-out EN/PA/HI queries incl. hard queries, wrong citations, temporal conflicts, false premises, malformed FTS inputs, and unanswerable questions |
| `scripts/integrate-linux-mint.sh` | Idempotent Linux Mint integration script with PR #49/`#50` divergence check, conflict detection, protected-file SHA-256 guard, and Markdown/JSON reporting |
| `LIVE-AGENT-SMOKE-TEST-RUNBOOK.md` | Safe free-tier-verified live smoke-test procedure |
| `ACCEPTANCE-CHECKLIST.md` | 6-stage honest status checklist (Implemented → Production Ready) |
| `TEST-RESULTS-20270101.json` | Executed container results (`deterministic_fixture_eval`, `live_llm_calls: 0`, `₹0.00`) |

## 2. Quick Automated Setup on Linux Mint
1. Verify SHA-256 integrity of the downloaded ZIP:
   ```bash
   sha256sum -c MANIFEST-SHA256.txt
   ```
2. Preview safely without modifying the repo (`--dry-run`):
   ```bash
   bash scripts/integrate-linux-mint.sh --repo-dir /path/to/lexagent-ai --dry-run
   ```
3. Run the idempotent integration on an isolated branch (`feat/hybrid-graphrag-v2-handoff`):
   ```bash
   bash scripts/integrate-linux-mint.sh --repo-dir /path/to/lexagent-ai
   ```
   Pass `--merge-pr50` only if you want the script to attempt a non-fast-forward merge of PR #50 (`cff4d4e`) onto PR #49 (`6001b60`); it automatically aborts cleanly on any conflict.

## 3. Manual Adapter Wiring (Zero Duplication with PR #49)
Keep existing PR #49 `legal_rag.py`, `legal_verifier.py`, and `legal_agent_bridge.py` intact, and delegate ONLY the missing capabilities to `lexagent.hybrid_v2`:
1. In `lexagent/legal_rag.py`:
   - Route incoming search queries through `normalize_legal_unicode()` and `build_safe_fts5_query()`.
   - Gate `add_document_chunks()` with `assess_injection_risk()` while storing untouched `raw_text` + `raw_sha256`.
   - Add `fusion="rrf" | "dbsf" | "combsum"` mode backed by `hybrid_fuse_and_rerank()`.
   - Pass retrieved seed chunks into `run_graph_rag_pipeline(graph=..., seed_chunks=..., chunk_by_ref_fn=..., as_of_date=...)` so GraphRAG expands linked/superseding chunks and adjusts rank scores.
2. In `lexagent/legal_verifier.py`:
   - Attach `check_saving_clause()` for `BNSS s.531(2)`, `BNS s.358`, `BSA s.170` (`2024-07-01` cutoff).
   - Pass `graph_context` from `run_graph_rag_pipeline()` into `verify_proposition_evidence(...)` so overruled/repealed authorities trigger `rejected_superseded_authority` instead of false verification.
3. In `lexagent/legal_agent_bridge.py`:
   - Wrap multi-round retries with `AgenticLegalCoordinator` so `original_claim_sha256` stays cryptographically identical across every query rewrite and audit handoff.

## 4. Verification & Draft PR Only
```bash
.venv/bin/pytest -v
.venv/bin/python -m compileall -q lexagent
.venv/bin/python -m lexagent.cli verify-audit
```
Open a **Draft PR only** targeting PR #49 (or reconciled PR #49+#50 branch). Do not push to `main`, merge, deploy, enable billing, or resume cron workflows without explicit Owner approval.
