# LexAgent AI — Hybrid RAG + GraphRAG V2 Integration Acceptance Checklist

> **Honesty Policy:** Six status stages are kept **strictly separate** — never collapse "Implemented" or "Deterministically Tested" into "Live-Model Tested", "Independently Verified", or "Production Ready".
> Snapshot date: `2027-01-01` | Expenditure: **`₹0.00`** (`LEXAGENT_FREE_TIER_ONLY=true`)

| Capability | Implemented | Integrated into `lexagent-ai` | Deterministically Tested | Live-Model Tested | Independently Verified | Production Ready | Notes / Exact Evidence |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | --- |
| PR #45–#50 read-only source audit & divergence report | ✅ | N/A | N/A | N/A | ⏳ Pending | ⏳ Pending | Caught PR #50 (`cff4d4e`) behind PR #49 (`6001b60`) |
| Indic Unicode norm (`NFC`, digits `੦-੯`/`०-९`, nukta, ZWJ, danda) + separate `raw_text`/`raw_sha256` | ✅ | ⏳ Pending | ✅ | N/A | ⏳ Pending | ❌ No | `hybrid_retrieval_v2.py`; wire via `integrate-linux-mint.sh` |
| Safe SQLite FTS5 citation query builder (`AIR`/`INSC`/`O.VII R.11`) | ✅ | ⏳ Pending | ✅ | N/A | ⏳ Pending | ❌ No | Verified malformed quotes/operators don't crash FTS5 |
| Pre-index prompt-injection quarantine (EN/PA/HI + policy bypass) | ✅ | ⏳ Pending | ✅ | N/A | ⏳ Pending | ❌ No | 4/4 blocked in fixture eval; zero FTS5 leak |
| RRF (`k=60`), DBSF, CombSUM fusion + overlap/hierarchy reranker | ✅ | ⏳ Pending | ✅ | ⏳ Pending | ⏳ Pending | ❌ No | Dense leg awaits local E5/BGE-M3 or verified Gemini free-tier |
| Bounded multi-hop temporal GraphRAG + cycle detection + provenance | ✅ | ⏳ Pending | ✅ | N/A | ⏳ Pending | ❌ No | `TemporalCitationGraphV2` (`max_hops=3`, `valid_from`/`valid_to`) |
| **End-to-end GraphRAG → retrieval expansion → ranking → final verification** | ✅ | ⏳ Pending | ✅ | ⏳ Pending | ⏳ Pending | ❌ No | `run_graph_rag_pipeline()` flips 2027 verdict from verified → `rejected_superseded_authority` |
| Statutory saving clauses (`BNSS s.531(2)`, `BNS s.358`, `BSA s.170`) | ✅ | ⏳ Pending | ✅ | ⏳ Pending | ⏳ Pending | ❌ No | Cutoff `2024-07-01` enforced; pre-cutoff saved |
| Proposition-level abstention & false-premise rejection | ✅ | ⏳ Pending | ✅ | ⏳ Pending | ⏳ Pending | ❌ No | Wrong citations & unanswerable queries abstain safely |
| Selective A2A retries + immutable `original_claim_sha256` | ✅ | ⏳ Pending | ✅ | ⏳ Pending | ⏳ Pending | ❌ No | GraphRAG node/edge/alert metadata logged on handoffs |
| Held-out EN/PA/HI datasets (synthetic, zero fake real citations) | ✅ | ⏳ Pending | ✅ | ⏳ Pending | ⏳ Pending | ❌ No | 16 corpus chunks, 30 queries (`en`/`pa`/`hi`) |
| Multilingual embedding benchmark (E5-Large vs BGE-M3 vs Gemini free-tier) | ✅ | ⏳ Pending | ✅ (BM25 only) | ❌ Not run here | ⏳ Pending | ❌ No | All 3 dense models report `runnable: false` in AI Studio container |
| Idempotent Linux Mint integration script (`integrate-linux-mint.sh`) | ✅ | ⏳ Pending | ✅ (mock repo) | N/A | ⏳ Pending | ❌ No | Tested syntax + idempotency + conflict/branch guard locally |
| Secure live-agent free-tier smoke-test runbook | ✅ | N/A | N/A | ❌ Not run here | ⏳ Pending | ❌ No | Requires Owner manual billing-disabled verification |
| AI Studio downloadable handoff bundles + SHA-256 manifest | ✅ | ✅ (AI Studio UI) | ✅ | N/A | ⏳ Pending | N/A | Downloadable via `/api/downloads/:key` & UI panel |
| Full `lexagent-ai` CI (`pytest`, `verify-audit`, `cloud_progress.mjs`) | N/A | ⏳ Pending | ⏳ Pending | ⏳ Pending | ⏳ Pending | ❌ No | Execute on Linux Mint / Codex after applying patch |
| Legal counsel / independent human sign-off (Gate 0) | N/A | N/A | N/A | N/A | ❌ Open | ❌ No | Required before real-world or commercial legal use |

## Legend
- **✅ Done / Verified in scope**
- **⏳ Pending integration or workstation run**
- **❌ Not yet verified / Blocked** (requires weights, free-tier billing check, GitHub push credentials, or human legal sign-off)
- **N/A** Not applicable to this stage
