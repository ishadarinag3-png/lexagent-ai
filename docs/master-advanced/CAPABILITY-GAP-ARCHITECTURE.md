# LexAgent Master Order — Lane C: Capability Gap, Architecture & Implementation Candidates

**Date:** 2027-01-02 · **Mode:** read-only inspection, no repo edits, ₹0, no live calls
**Repo inspected:** `~/workspace/projects/lexagent-ai`, branch `feat/agentic-hybrid-graphrag-integration`, head `c190d54`, working tree clean (verified locally)
**Reports read:** `~/workspace/your_files/lexagent-sprint01…10-*-report-*.md`
**Standing gates:** `publication_allowed=false`, Gate 0 OPEN (2/12), Level A 0, live-LLM 0/21 — unchanged by anything proposed here.

---

## 0. PR / branch state — NEWER than the task brief (connector-verified 2027-01-02)

| PR | State | Head | Base | Note |
|---|---|---|---|---|
| #51 | open, draft | `feat/agentic-hybrid-graphrag-integration` @ `c190d54` | `feat/legal-engine-real-ai-sprint` @ `6001b60` | Sprint 01–10 RC1, as briefed |
| #52 | open, draft | `feat/live-agent-cloud-readiness` @ **`aea7342`** | **`feat/agentic-hybrid-graphrag-integration` @ `c190d54`** | **Rebased since brief** (was `393b781` on `25d05cc`). PR body still says HEAD `bf4786f` — body is stale vs actual head `aea7342`. 25 files (below). |
| #53 | **closed, merged** | `chore/register-phase1-workflow-only` @ `e513ec8` | `main` @ `d9bdebc` | 1 file: `.github/workflows/phase1-live-activation.yml` now on `main`. Workflow registration only; no live dispatch implied. |
| #54 | **open, draft (new)** | `feat/sprint11-rag-graph-reliability` @ `090f782` | `feat/agentic-hybrid-graphrag-integration` @ `c190d54` | Sprint 11: reliability v3, E5-Large offline eval, selective 2-hop GraphRAG, Colab/Drive checkpoints. CI success per PR body; 801 passed. Fresh challenge n=162: hybrid_v3 R@1 0.9012, FP13/FN1; graph delta 0.0000. |
| #50 | open, draft | `review/controlled-civil-activation-20270101` @ `aea7342` | `feat/legal-engine-real-ai-sprint` @ `22d2e6d` | Same head SHA as PR52 — shared tip, watch for divergence. |
| #22–#49 (older stack) | open, mostly draft | — | chained bases | 26 open PRs total; dependabot #23/#24/#25 non-draft vs `main`. |

**Implication for Lane C:** PR54 already occupies reliability-v3 + 2-hop graph + `runtime_pipeline.py`/`legal_engine_api.py` edits. Candidates below are ranked to avoid duplicating PR54 and PR52; anything hooking `runtime_pipeline.py` must sequence **after** PR54 lands or rebase onto `090f782`.

---

## 1. Capability-gap matrix (current @ `c190d54` vs target)

Legend: **R** = in runtime path (`legal_engine_api → runtime_pipeline → legal_rag/legal_graph/legal_verifier`) · **E** = eval/benchmark only · **P** = partial · **A** = absent.

### 1.1 Retrieval

| Capability | Status | Evidence (file) | Gap vs target |
|---|---|---|---|
| Sparse BM25 | R/P | FTS5 `legal_chunks_fts` + `bm25()` rank-decay `1/(1+0.16·rank)`, top-10 query tokens only, LIMIT 120 — `lexagent/legal_rag.py:_patched_search` | Real BM25 ordering, but score is rank-decay pseudo-score; query truncated to 10 tokens (expansion terms beyond 10 dropped from FTS); no field weighting (section_ref vs text), no BM25F |
| TF-IDF cosine | R | `_cosine_tfidf`, `semantic_tfidf` weight 0.08–0.14 — `legal_rag.py` | Third sparse signal, largely redundant with FTS5; candidate for ablation removal |
| Dense (neural) | P | `FastEmbedMultilingualEmbedder` (MiniLM-L12-v2 default, 384d; E5 supported, query/passage prefixes) — `lexagent/legal_embeddings.py:219`; **default runtime embedder is non-neural** `SubwordDenseEmbedder` 256d hash projection (`legal_rag.py:HybridLegalRAG.__init__`, `get_best_local_embedder(prefer_neural=False)`) | Neural dense is opt-in injection, not wired as runtime default; E5-small proven in eval (R@1 0.96 held-out, ~545 MB RSS), E5-Large eval-only in PR54. Target: explicit embedder selection config + stored-vector model pinning (partly present: dims-mismatch fail-closed) |
| Dense storage/search | R/P | SQLite `legal_chunk_embeddings` BLOBs, full-matrix numpy cosine if available else Python loop; cache keyed by (collection, model) + count/max-rowid stamp — `legal_rag.py` | Brute-force exact search; fine at current corpus scale, no ANN (HNSW/IVF), no quantization; stamp invalidation misses same-count updates |
| **RRF fusion** | **E only — absent from runtime** | `reciprocal_rank_fusion` + DBSF + CombSUM in `lexagent/hybrid_v2/hybrid_retrieval_v2.py:289`, used by benchmarks (`benchmark_sprint03/04/06/08`, `retrieval_sprint05`, reliability evals). Runtime uses hand-weighted linear sum: neural `0.24·cite+0.16·sec+0.14·bm25+0.08·tfidf+0.34·dense+0.04·hier` (`legal_rag.py`) | **Headline gap:** the fusion method validated in every benchmark (RRF k=60, weights 1.0/1.15/1.35) is not the fusion serving runtime queries. Benchmark↔runtime ranking divergence is unmeasured |
| Cross-encoder rerank | A | No cross-encoder code/deps; only a gated future trial note `docs/agentic-hybrid-graphrag-sprint01.md:97`. Rerank today = rule-based `citation_rerank_hits` (pin exact citation, demote overruled/repealed by 6) — `runtime_pipeline.py:109`, `retrieval_sprint05.citation_rerank` | No learned pairwise reranking of top-N; rule rerank cannot fix semantic near-misses (PA R@1 weakest slice) |
| Late interaction (ColBERT/MaxSim) | A | No code, no deps | Absent; high storage/RAM cost per token — poor fit for ₹0/VM constraints; defer (see §3) |
| PA/HI/EN query handling | R/P | Dictionary expansion PA/HI↔EN + Gurmukhi↔Devanagari transliteration (`retrieval_sprint05.dictionary_expand`, `benchmark_sprint04.expand_query`, wired in `runtime_pipeline.expand_runtime_query` and inside `legal_rag` search); terminology expansion `legal_terminology.expand_multilingual_query`; multilingual tokenizer U+0A00–0A7F/U+0900–097F | Dictionary-bound (finite triples; PR54 adds 39 more); no Roman-Punjabi/Hinglish handling evident; expansion appends terms but FTS truncation (10 tokens) can cut them; no per-language routing/weighting |
| Query decomposition | A | No sub-query generation (grep: only Chief DAG decomposition in `agents.py`). PRF pseudo-relevance expansion exists eval-side: `retrieval_sprint05.prf_expand` | Multi-part legal questions ("limitation + court fee + jurisdiction") retrieved as one bag; no HyDE, no rewrite |
| Adaptive routing | P | `graph_route_decision` (selective graph: amendment/treatment/temporal/conflict/multi-hop signals, EN+PA/HI keywords) — `runtime_pipeline.py:173`; collection isolation + jurisdiction/as-of filters in `legal_rag.py` | Routing is graph on/off only; no retriever-weight adaptation by query type (citation-lookup vs conceptual vs temporal), no difficulty-based escalation |
| Parent–child / small-to-big | A (adjacent-window only) | `context_window` ±1–2 neighbouring chunks via `_adjacent_chunks` (`legal_rag.py:322`), opt-in, default 0; chunk schema has no `parent_id` (`legal_chunks`: doc_id, chunk_type section/paragraph/study_unit, section_ref, paragraph_no, page_no) | No hierarchical chunk tree (Act→Chapter→Section→Sub-section→Proviso/Explanation→Clause); retrieval unit = evidence unit, so precision/context trade-off unmanaged |
| Hierarchical retrieval | P | `hierarchy_rank` scalar boost (0.04–0.05 weight); TOC-chunk detection/penalty `is_toc_chunk` | Rank is a static prior, not structure-aware retrieval (no section-tree scoping, no sibling/parent expansion) |
| Corrective retrieval (CRAG-style) | A | Safeguard decision abstains (`runtime_pipeline.safeguard_decision`) but never re-retrieves with reformulated/expanded query; no retry loop in runtime | Abstention is terminal; recoverable misses (FN) stay FN. Sprint10 fresh challenge FP30/FN3, PR54 FP13/FN1 — both error types remain |
| Self-critique / abstention | R/P | Downgrade-only safeguard stack Sprint07 `decide_safeguarded` + Sprint10 `decide_v2` (PR54: v3), fail-closed on exception; demanded slots, numeric/negation/jurisdiction/temporal/citation checks — `verification_safeguards_sprint07.py`, `reliability_sprint09/10.py` | Strong deterministic abstention, but no calibrated confidence, no evidence-sufficiency score exposed for routing; generalisation gap proven (dev FP0 → fresh FP30 Sprint10) |
| Multi-hop retrieval | P/E | Runtime: graph route flag + verifier `_graph_evidence` bounded traversal; eval: graph expansion `graph_sprint07.expand_graph`, PR54 selective 2-hop `graph_sprint11` (not in `c190d54`) | No iterative retrieve→reason→retrieve; graph delta vs hybrid measured **0.0** repeatedly (Sprint06–10, PR54) — destination-doc absence, not traversal, is the binding constraint |

### 1.2 Graph (schema / traversal / provenance)

| Capability | Status | Evidence | Gap |
|---|---|---|---|
| Node types | P | `judgment, court, statute, section, order, rule, amendment, study_chapter, unknown` — `legal_graph.py:NODE_TYPES` | Missing: proviso, explanation, schedule, clause/sub-section, bench, judge, jurisdiction-as-node, notification/commencement instrument, chapter/part |
| Relations | P | `cites, overrules, distinguishes, follows, affirms, supersedes, amends, applies_to_chapter, decided_by, part_of, references, repeals` — `legal_graph.py:GRAPH_RELATIONS`; legacy `citation_edges` subset in `legal_rag.py:LEGAL_RELATIONS` | Missing: `commences_on`, `notified_by`, `explains/proviso_to`, `schedule_of`, `bench_of`, `appeal_from`, `referred_to_larger_bench`, `read_with`, `subject_to`, `notwithstanding`; two parallel edge stores (graph vs citation_edges mirror) = drift risk |
| Temporal validity | R/P | `effective_from/to` on nodes+edges, `_within_window`, `temporal_validity()`, as-of filter in search; `hybrid_v2` graph has `valid_from/to` + jurisdiction binding | No commencement-date semantics distinct from effective date; no amendment-chain versioning of a section's text (version/supersedes on documents only); hard-coded `as_of_date="2027-01-01"` in `runtime_pipeline._graph_evidence` |
| Treatment | R | Verified-treatment discipline: judicial-voice same-sentence rule, `unknown_incomplete` never good-law, unverified reported separately — `legal_graph.py` docstring + `classify_treatment`, `subsequent_treatment` | Treatment corpus = 0 verified treatment edges in eval graph (42 edges, 23 verified, treatment 0 — Sprint08); schema ready, data absent (Gate 0) |
| Citation extraction | R/P | `extract_references`, act abbrev/long-name maps (BNSS/BNS/BSA/IPC/CrPC/CPC/IEA), section/order/rule refs — `legal_graph.py:377` | Act coverage narrow (7 acts); PA/HI citation forms weak (PR54 v3 improves); reporter-citation coverage partial |
| Evidence traversal | R | `traverse` BFS depth cap 4, cycle-safe, path recorded; `impacted_chapters` depth 3; `graph_augmented_search` depth-decayed boost `0.5**depth` capped — `legal_graph.py:913,1105,1246` | Boost is additive score hack, not graph rerank with provenance-weighted paths; runtime search does not call `graph_augmented_search` (only verifier evidence path) |
| Graph rerank | E/P | Eval fusion in `graph_sprint07/08`, `hybrid_v2.run_graph_rag_pipeline`; measured delta 0.0 | No runtime graph rerank; selective routing prevents harm but adds no measured gain yet |
| Local/global (community) search | A | No community detection/summarisation | Absent; low priority until corpus/graph density exists |
| Incremental update | P | `upsert_node`, `add_edge` UNIQUE(from,to,relation,evidence_chunk), ingest from chunk text — `legal_graph.py:555,638,787` | No invalidation/versioning when source chunk changes; no tombstones; embedding stamp misses same-count edits (above) |
| Provenance | R/P | Edge `evidence_chunk_id, evidence_text, provenance, extractor, confidence, classification verified/unverified`; audit table hash-only queries `legal_runtime_audit` | `confidence` uncalibrated/unused in ranking; no source-document hash on edge (chunk→doc→sha256 join required); no extractor version |
| Schema validation | P | CHECK constraints on node_type/relation/classification; `add_edge` raises on verified treatment without evidence | No cross-field validation (e.g. `decided_by` must target court; section `part_of` statute; effective_from ≤ effective_to; jurisdiction consistency; orphan/dangling refs; duplicate canonical refs). Eval graph integrity check exists (`graph_sprint08.validate_integrity`) but eval-only |

### 1.3 Verification & evaluation

| Capability | Status | Evidence | Gap |
|---|---|---|---|
| Claim verification | R | 3-stage proposer/blind-auditor/adjudicator, deterministic default, fabricated-citation + outdated-statute detection, numeric/negation checks, bilingual consistency, evidence spans — `legal_verifier.py` (1,273 lines) | Proposition-level entailment is lexical/deterministic; human-approved 0/500, Level A 0/500 (Sprint10); anchor-match ≠ proposition verification (known, disclosed) |
| Draft corrections | R | `CorrectionStore`, draft-only, owner review queue, unified diff — `legal_verifier.py:933`, `runtime_pipeline._draft_correction` | 0/15 human-approved; no correction-quality metric |
| Retrieval eval | E (strong) | Frozen held-out sets, R@1/5/10, MRR, nDCG@10, per-language slices, FP/FN/abstention, fab-rejection, overlap/Jaccard checks — `legal_eval.py`, `benchmark_sprint03–08`, `reliability_sprint09/10` | Human validation 0/162; benchmarks run RRF fusion ≠ runtime fusion (validity threat); corpus small/synthetic-heavy, destination docs missing |
| Regression/parity | R/P | 798 tests + 3 subtests @ Sprint10; safeguard parity tests; CI exact-head | No runtime-vs-benchmark ranking parity test; no latency/RAM budget test in CI |
| Calibration | A | Thresholds hand-set | No reliability diagram / threshold sweep on dev with frozen test; FP generalisation failures recur |

---

## 2. Ownership map — files Muse lane must NOT touch concurrently

### 2.1 Antigravity / PR52 changed files (connector `get_files`, 25 files @ `aea7342` vs `c190d54`)

- Workflows/scripts: `.github/workflows/phase1-live-activation.yml`, `scripts/phase1-wif-runner.py`, `scripts/confirm-free-gemini.py`
- Code: `lexagent/phase1_activation.py` (new), `lexagent/colab_embeddings.py` (new), `lexagent/chief.py`, `lexagent/api.py`, `lexagent/model_router.py`, `lexagent/queue.py`, `lexagent/cloud_worker.py`, `frontend/api.js`
- Tests: `tests/test_colab_embeddings_checkpoint.py`, `test_phase1_metadata_auth.py`, `test_sprint_a01_live_readiness.py`, `test_sprint_a02_security_regression.py`, `test_sprint_a04_phase1_harness.py`, `test_sprint_a05_phase1_workflow.py`
- Docs: `docs/FINAL-PHASE1-OWNER-APPROVAL.md`, `PHASE1-METADATA-AUTH-REPAIR.md`, `SPRINT-A01…A05-*.md`, `COLAB-GPU-EMBEDDING-CHECKPOINT-GUIDE.md`

### 2.2 PR54 (Sprint 11, Muse's own prior lane — sequence after it) changed files (16)

`lexagent/reliability_sprint11.py`, `retrieval_sprint11.py`, `graph_sprint11.py`, `sprint11_eval.py`, `colab_embeddings.py` (**overlaps PR52's new file — merge conflict guaranteed, needs owner-sequenced resolution**), `runtime_pipeline.py`, `legal_engine_api.py`, `scripts/colab_benchmark_embeddings.py`, `tests/test_sprint11_reliability.py`, `test_legal_engine_sprint.py`, data/docs sprint11.

### 2.3 Standing ownership (docs)

- **Codex:** 21-agent communication/orchestration/shared memory/delegation-recovery/free-tier routing/budget safeguards (`docs/SPRINT10-MISSIONS-PROPOSAL.md`; memory register). Implicated files: `agents.py`, `chief.py`, `queue.py`, `model_router.py`, `durable_*`, `agent_handoffs.py`, `agent_observations.py`.
- **Antigravity:** live-agent activation / cloud readiness (PR52), control centre.
- **OpenHands (per `docs/AGENT-ADAPTERS.md`):** `agents.py`, `chief.py`, queue DAG/lease, planner dispatch, frontend CSP.
- **Dot:** `legal_research.py`, judgment tables/schema, source-legality register inputs.
- **Shared/handoff-required:** `api.py`, `queue.py`, `model_router.py`, `dev_tools.py`, `pyproject.toml`, workflows (`docs/AGENT-ADAPTERS.md`).
- **Forbidden (repo `AGENTS.md`):** `security.py`, `config.py`, `firestore.rules`; no direct `main` push, no merge without approval, ₹0.

**Safe Muse-lane surface:** `legal_rag.py`, `legal_embeddings.py`, `legal_graph.py`, `legal_verifier.py`, `legal_terminology.py`, `hybrid_v2/*`, `retrieval_sprint05.py`, `verification_safeguards_sprint07.py`, `reliability_sprint09/10.py` (frozen — wrap, don't edit), plus **new modules** and new tests. `runtime_pipeline.py`/`legal_engine_api.py` only after PR54 sequencing.

---

## 3. Ranked non-overlapping implementation candidates

Scoring: measurable benefit (expected metric movement on existing frozen sets) × inverse RAM/licence risk × non-overlap. All ₹0, offline, deterministic-first.

### Candidate 1 — Runtime RRF fusion parity (highest benefit / zero RAM / zero licence)

**Problem:** benchmarks validate RRF; runtime serves weighted-linear. Every reported R@1/MRR number therefore describes a system users don't query.
**Change:** extract per-signal rankings in `legal_rag._patched_search` (FTS-BM25 rank, dense rank, exact cite/sec rank, TF-IDF rank), fuse with existing `hybrid_v2.reciprocal_rank_fusion` (k=60, weights tunable on dev only), keep citation pin/demote rerank and TOC penalty as post-steps; feature-flag `fusion="rrf"|"linear"` defaulting to current behaviour until ablation passes. Also fix FTS 10-token truncation (raise cap / prioritise original-query tokens over expansion tokens) as a separately-ablated sub-change.
**Files:** `lexagent/legal_rag.py` (search internals only), new `lexagent/fusion.py` (thin wrapper importing hybrid_v2 RRF — no copy), `tests/test_fusion_parity.py` (new). No PR52/PR54 files.
**Tests:** unit (RRF arithmetic vs hybrid_v2 reference, tie-breaking deterministic, flag-off = byte-identical current ranking on fixture DB); parity (runtime ranking on benchmark corpus vs benchmark ranking, Kendall-τ reported); regression full suite.
**Ablation:** frozen Sprint10 challenge + authentic-156, single-shot, systems: linear (current) / RRF k∈{30,60} dev-tuned / RRF+TF-IDF-dropped / RRF+FTS-cap-fix. Metrics R@1/5/10, MRR, nDCG@10, per-language R@1, FP/FN through unchanged safeguard stack, p95 latency. **Accept only if** R@1 or MRR improves on dev and does not regress fresh challenge; else keep linear and publish the negative result.
**RAM/licence:** none (pure Python, existing code).

### Candidate 2 — Parent–child (small-to-big) chunking with section-tree parents

**Problem:** retrieval unit = evidence unit; proviso/explanation fragments retrieve without governing section context (and vice versa), feeding FP/FN.
**Change:** additive schema migration (`parent_chunk_id`, `chunk_level` on `legal_chunks`, nullable, backward-compatible), ingest-time parent construction (section parent from section_ref grouping within doc; proviso/explanation as children via existing `proviso_re` patterns), search returns child hit + parent context block (bounded chars), safeguard/verifier evidence text includes parent. Default off via flag; adjacent-window retained.
**Files:** `lexagent/legal_rag.py` (schema + ingest + search context), new `lexagent/chunk_hierarchy.py`, `tests/test_chunk_hierarchy.py`. Verifier consumption via existing evidence dict keys (no `legal_verifier.py` edit needed initially; optional follow-up).
**Tests:** migration idempotence on existing DB fixture; parent linkage correctness on statute fixture (section/proviso/explanation/schedule headings); flag-off parity; context char bound; collection isolation preserved (parent never crosses collection).
**Ablation:** authentic-156 + Sprint10 challenge: child-only (current) / child+parent-context / parent-retrieval-child-evidence. Metrics as Candidate 1 + evidence-span completeness (proviso questions slice) + FP/FN. **Accept only if** proviso/temporal slice improves without overall R@1 regression.
**RAM/licence:** negligible (SQLite columns + string joins).

### Candidate 3 — Corrective abstention loop (bounded re-retrieval before abstaining)

**Problem:** safeguard abstention is terminal; FN misses from vocabulary mismatch (esp. PA/HI) are recoverable. PR54 still FN1/FP13; Sprint10 FN3.
**Change:** new standalone module wrapping current decision: on `abstain` with recoverable reasons (low coverage / missing slot, **not** fabricated-citation/contradiction), run **one** bounded corrective pass — dictionary/transliteration expansion widened + PRF expansion (`retrieval_sprint05.prf_expand`) + FTS token-cap raise — re-run search + safeguard; accept only if second decision is `answer` **and** demanded slots now covered; else abstain with both attempts audited. Downgrade-only preserved: corrective pass can never override fabricated-citation, contradiction, jurisdiction or temporal blocks. Hard cap: 1 retry, no live LLM.
**Files:** new `lexagent/corrective_retrieval.py`, `tests/test_corrective_retrieval.py`; runtime hook in `runtime_pipeline.py` **deferred until PR54 sequencing** (module ships testable standalone against `HybridLegalRAG` + safeguard fns).
**Tests:** recoverable vs non-recoverable reason routing; single-retry cap; audit record of both attempts; fabricated-citation never retried; determinism.
**Ablation:** dev set for reason-whitelist tuning, then single-shot fresh challenge: current / corrective-on. Primary metric FN↓ with FP not ↑ (FP is the safety metric — any FP increase rejects the change), abstention rate, latency ×retry-rate. Report per-language.
**RAM/licence:** none new.

### Candidate 4 — Graph schema validation + typed-edge integrity (runtime, not eval-only)

**Problem:** CHECK constraints only; semantically invalid edges (decided_by→statute, section part_of judgment, inverted dates, dangling refs, jurisdiction mismatch) can enter and later masquerade as evidence.
**Change:** new validator module: node/relation type-compatibility matrix, date-window sanity, canonical-ref dedupe, orphan report, verified-treatment evidence requirement re-check, jurisdiction/court-level binding check (reuse `hybrid_v2.jurisdiction_binding_status`), provenance completeness (evidence_chunk_id resolves, extractor+version present). Read-only report mode first; enforce-on-write behind flag in `LegalGraph.add_edge`/`upsert_node` (additive, default warn).
**Files:** new `lexagent/graph_validation.py`, small hook in `lexagent/legal_graph.py`, `tests/test_graph_validation.py`. No schema migration.
**Tests:** seeded-invalid graph fixture (one violation per rule), clean-graph pass, warn vs enforce modes, existing graph data (Sprint08 42 edges) validation report published honestly (violations counted, not hidden).
**Ablation/measurement:** violation census before/after; traversal result diff on authentic set (must be empty in warn mode); this is integrity, not ranking — benefit measured as invalid-edge rate → 0 in enforce mode with zero verified-edge loss.
**RAM/licence:** none.

### Candidate 5 — Cross-encoder rerank trial (gated, licence/RAM verification first)

**Problem:** rule rerank cannot fix semantic near-misses; PA slice weakest.
**Change:** offline trial only: small multilingual cross-encoder via existing fastembed/ONNX stack if a suitable model exists there; rerank top-20 → top-8. **Preconditions:** verify model licence permits commercial use (record in Gate 0 register style), measure RSS/latency on VM (e5-small precedent ~545 MB), confirm PA/HI tokenisation quality on dev slice before any fresh-set run.
**Files:** new `lexagent/rerank_cross_encoder.py` (fail-closed to current order), `tests/test_rerank_cross_encoder.py` (mocked scorer; no model download in CI).
**Ablation:** dev-tuned top-N, single-shot fresh: RRF (Candidate 1 winner) vs +cross-encoder; accept only on R@1/MRR gain with p95 latency and RSS inside stated budget; otherwise record negative result (as Sprint01 doc already gates).
**RAM/licence:** the risk — hence rank 5 despite potential gain. Late-interaction (ColBERT) explicitly **not** recommended: token-level storage + MaxSim cost incompatible with ₹0 VM profile; revisit only with measured cross-encoder ceiling.

### Candidate 6 — Query decomposition (deterministic, slot-driven)

Split multi-slot questions by demanded-slot detection (`reliability_sprint09.demanded_slots`) into per-slot sub-queries, retrieve per slot, merge with RRF, require per-slot evidence coverage before answering. Files: new `lexagent/query_decomposition.py` + tests; hook deferred like Candidate 3. Benefit real but narrower (multi-part slice only); sequence after 1+3.

**Explicitly not candidates now:** global/community GraphRAG (graph too sparse, delta 0.0), ANN index (corpus too small to matter), live-LLM self-critique (blocked by billing/credential gates + PR52 ownership), E5-Large runtime default (RAM; PR54 eval-only, Colab route is Antigravity/PR52-adjacent).

---

## 4. Target architecture (preserving existing system)

```
┌─ Control centre (Antigravity/Codex-owned, untouched) ─────────────────┐
│ frontend/ PWA · api.py · chief.py (21 agents, DAG) · queue.py         │
│ model_router.py (free-tier routing/budget) · phase1 activation (PR52) │
│ auth_sessions · security.py (forbidden to edit) · approvals/audit     │
└──────────────▲────────────────────────────────────────────────────────┘
               │ existing APIs only (/api/legal-engine/*, /api/chief/*)
┌─ Legal engine API (legal_engine_api.py — PR54 sequencing) ────────────┐
│ search · claims/verify · corrections · missions · interop · dashboard │
└──────────────▲────────────────────────────────────────────────────────┘
┌─ Runtime pipeline facade (runtime_pipeline.py) ───────────────────────┐
│ expand (dict+transliteration) → route (graph? corrective? decompose?) │
│ → safeguard stack (downgrade-only, fail-closed) → audit (hash-only)   │
│ → draft correction → owner review queue · publication_allowed=false   │
└───▲──────────────▲────────────────▲──────────────────▲────────────────┘
┌─ Retrieval (Muse lane) ─┐ ┌─ Graph (Muse lane) ─┐ ┌─ Verify ──────┐
│ legal_rag: FTS5 BM25 +   │ │ legal_graph: typed   │ │ legal_verifier│
│ TF-IDF + dense (subword/ │ │ nodes/edges, temporal│ │ 3-stage, deter-│
│ e5 fail-closed) → RRF    │ │ treatment discipline,│ │ ministic def., │
│ fusion [C1] → citation   │ │ traversal ≤4, valid- │ │ safeguards     │
│ rerank → parent context  │ │ ation [C4], selective│ │ S07+S10(+v3)   │
│ [C2] → corrective retry  │ │ evidence only        │ │ corrections    │
│ [C3] → (cross-encoder    │ │                      │ │ draft-only     │
│ trial [C5])              │ │                      │ │                │
└───▲──────────────────────┘ └──────────▲───────────┘ └───────▲───────┘
┌─ Data (SQLite, collection-isolated) ────────────────────────────────┐
│ legal_documents/chunks(+parent [C2])/fts5/embeddings · graph nodes/  │
│ edges · citation_edges (legacy mirror — freeze, graph is source)     │
│ claims/corrections/missions · legal_runtime_audit · hash-chain audit │
│ Collections: authoritative_source | academy_content |                │
│ unverified_discovery | quarantined — never cross as evidence         │
└──────────────────────────────────────────────────────────────────────┘
Gates (unchanged, wrap everything): Gate 0 OPEN 2/12 · Level A 0 ·
publication_allowed=false · ₹0 · no live LLM without verified billing +
credential binding + separate owner approval · Civil≠Criminal DBs.
```

**Preservation rules:** agents/Chief/APIs/control centre/security/DB/audit/gates keep current contracts; Muse-lane changes are additive modules + flagged behaviour inside retrieval/graph/verify, each flag-off = current behaviour, each accepted only on frozen-set ablation with FP non-regression. Benchmark and runtime must share one fusion implementation (Candidate 1) so reported metrics describe the served system. Legacy `citation_edges` frozen as mirror; `legal_graph_edges` becomes sole write path once Candidate 4 validation is enforced (separate owner-approved step).

**Sequencing:** (1) resolve PR52↔PR54 `colab_embeddings.py` overlap + stale PR52 body; (2) Candidate 1 + 4 in parallel (disjoint files); (3) Candidate 2; (4) Candidate 3/6 hooks after PR54 lands; (5) Candidate 5 trial only with licence/RAM evidence. No step merges/deploys/publishes without Babbu's approval.

---

## 5. Caveats

- Inspection at `c190d54`; PR54 Sprint11 improvements (reliability v3, 2-hop graph, E5-Large eval) are **not** in the inspected tree — matrix reflects RC1, PR54 noted where it changes a gap.
- PR52 head/body mismatch (`aea7342` vs body `bf4786f`) and PR50/PR52 shared head `aea7342` need owner/Antigravity confirmation; not investigated further (read-only lane).
- All benefit claims for candidates are hypotheses to be settled by the stated ablations on frozen sets; graph delta 0.0 and FP generalisation failures are the standing warnings against assuming gains.
- Human validation remains 0/162 and Level A 0 — no candidate here changes legal-verification status; they change retrieval/integrity only.
