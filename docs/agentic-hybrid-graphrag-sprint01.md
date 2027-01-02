# Sprint 01 — Agentic Hybrid RAG + GraphRAG foundation (1 Jan 2027)

Authorised by Babbu 2027-01-01, based on the read-only audit
`lexagent-hybrid-rag-graphrag-audit-2027-01-01.md`. Isolated integration
branch only; original PR branches (#48/#49/#50) untouched.
`publication_allowed=false` preserved. Strict ₹0: no live Gemini/paid API,
no billing, no deployment, no production merge, no schedule resumption.

## Consolidation

- PR #49 head `6001b609` (MISSION-007) + PR #50 head `cff4d4eb` reconciled
  by merge commit on `feat/agentic-hybrid-graphrag-integration`. PR #50's
  ancestry branched at `7a07164`, so it excluded both MISSION-004
  (`22d2e6d`) and MISSION-007 (`6001b60`); the combined tip is now tested.
  Clean merge, no conflicts. Note: PR #50 itself modified two workflow
  files; this sprint did not modify protected security/workflow files.
- PR #48 (Qwen local review) inspected and **excluded**: opt-in sidecar
  requiring separate venv with qwen-agent, qdrant-client, and (heavy)
  sentence-transformers/torch/docling/ragas/deepeval. Resource/licence
  review and hardware proof are prerequisites; its blind-opinion pattern
  is already covered by the existing Stage-2 blind auditor. No Qwen code
  integrated.

## Reproducible evaluation (`lexagent/legal_eval.py`)

Committed fixture `tests/fixtures/legal_eval_fixture.json`: 9 documents,
16 chunks, 17 queries (English + Punjabi Gurmukhi, exact citation,
statutory, negation, numeric, near-match), 11 claims. Only real text is
the short exact Constitution of India Articles 14 and 21 (public legal
text, source-labelled); all else is `[SYNTHETIC]`-labelled paraphrase with
obviously fictional citations (`2099 INSC 9001/9002 (SYNTHETIC)`).
Run: `.venv/bin/python scripts/run-legal-eval.py` (deterministic).

Results on this small synthetic fixture (all paths saturate — the fixture
proves reproducibility and plumbing, not real-world quality; a harder,
larger gold set is next-sprint work):

| Path | Recall@1 | Recall@5 | Recall@10 | MRR | Citation top-1 |
|---|---|---|---|---|---|
| BM25 (FTS5) | 0.9706 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| TF-IDF | 0.9706 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| Dense (subword-hash) | 0.9706 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |
| Hybrid | 0.9706 | 1.0000 | 1.0000 | 1.0000 | 1.0000 |

Verification (11 claims): false-verification rate 0.0000, abstention rate
0.0909, supported recall 1.0000. Fabricated citation blocked; numeric
contradictions and negation flips rejected. Supported claims end at
`verified_local_corpus_pending_authenticity` — never primary-source
verified (Gate 0 open, Level A 0).

Caveats: per-path rankings re-sort the hybrid candidate set by component
score (not independent full-corpus rankings); dense path is subword-hash
(`neural_transformer=False`); **neural embedding inference was NOT
executed** (`fastembed` not installed/pinned) and no neural accuracy is
claimed.

## GraphRAG foundation (`lexagent/legal_graph.py`)

SQLite only, reusing `citation_edges` (verified treatment + cites/
applies_to_chapter mirrored for verifier compatibility; unverified
treatment never mirrored, since the legacy table has no classification).

- Entity nodes: judgment, court, statute, section, order, rule,
  amendment, study_chapter (+ statute/constitution parents).
- Deterministic extraction: INSC/AIR SC/SCC citations, Section/s. of
  BNSS/BNS/BSA/IPC/CrPC/CPC/IEA (incl. long Act names), Order/Rule CPC,
  Constitution Articles, courts, Amendment Acts.
- Evidence-linked edges with provenance, extractor, confidence,
  effective-from/to temporal windows; verified vs unverified.
- **Treatment rule:** overrules/distinguishes/follows/affirms verified
  only on explicit judicial-voice evidence in the citation's own sentence
  ("is/stands overruled", "we overrule", "we distinguish", "we follow",
  "is affirmed"). Mere citation, bare third-person "X overrules Y", or a
  treatment phrase in another sentence => `cites`/`unverified`. Verified
  treatment edge without evidence text raises.
- Bounded multi-hop traversal (depth hard cap 4, max_nodes truncation,
  cycle detection, direction/relation/temporal/verified-only filters).
- Subsequent-treatment lookup with multi-hop chains (A←B←C), status from
  verified edges only, `unknown_incomplete` when evidence missing —
  never assumed good law.
- Impacted-chapter identification (multi-hop, incl. parent-Act sections).
- Graph-augmented retrieval: depth-decayed boost only on actual ref
  match in chunk citation/section/title/text, annotated per result.
  Demonstrated on synthetic fixture test (graph-linked chunk promoted);
  not yet measured on a real corpus.

This is a **foundation demonstrated on synthetic fixtures**, not a fully
operational GraphRAG system: 0 real graph edges, no real corpus ingested,
Gate 0 open, Level A 0, live-LLM verified 0/21.

## Next sprint (recommended)

1. Harder/larger committed gold set (more near-matches, Punjabi, numeric)
   so paths differentiate; independent per-path full-corpus rankings.
2. Pin + licence-check `fastembed` (or smaller ONNX model), execute genuine
   neural inference locally ₹0, compare on gold set; keep only if it wins.
3. Reranker trial (local cross-encoder) gated by measured gain.
4. Graph extraction over a lawful, provenance-registered corpus slice
   (Gate 0 register first); measure graph-augmented delta on gold queries.
5. One controlled live call only under free-project/billing proof +
   Babbu approval (unchanged gate).
