# Sprint 02 — Actual Integration and Activation (evidence summary)

Date: 1 Jan 2027. Branch `feat/agentic-hybrid-graphrag-integration`,
draft PR #51 (base PR #49 branch). Strict ₹0, no live/paid API, no
merge/deploy, `publication_allowed=false`, Gate 0 open, Level A 0,
live-LLM 0/21.

- Patch V2 ZIP (`LexAgent-AI-Hybrid-GraphRAG-Backend-Patch-V2.zip`):
  NOT found in workspace search — BLOCKED awaiting owner upload.
  No regression claimed for it.
- Neural embeddings: genuine local inference executed with
  `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`
  (Apache-2.0 model, 0.22 GB, 384-dim) via fastembed 0.10.1
  (Apache-2.0) / onnxruntime (MIT), isolated venv outside repo.
  Fixture+HI queries (n=19): Recall@1 0.8421, Recall@5 0.9474,
  MRR 0.886; PA n=2 R@1 0.5; HI n=2 R@1 1.0. Cross-lingual PA→EN
  cosine 0.8085, HI→EN 0.9498. E5-large (2.24 GB) and BGE-M3 not run:
  VM available RAM ~1.0–1.6 GiB — unsafe. Optional `neural` extra
  pinned in pyproject; code fail-closes to subword embedder.
- GraphRAG wired into `IndependentLegalVerifier` Stage 2:
  `graph_evidence` (multi-hop traversal, subsequent treatment,
  impacted chapters); verified overruled/repealed graph treatment
  becomes contrary authority; empty graph = `unknown_incomplete`,
  abstention unchanged. Tests: `tests/test_sprint02_pipeline.py`.
- Civil pilot (records only, manuscripts not local): Ch65 s.148A and
  Punjab caveat-fee claims correctly abstained (no corpus evidence);
  fabricated citation rejected; Art 21 supported only as
  `verified_local_corpus_pending_authenticity`. Draft corrections
  only; nothing published; Civil/Criminal DBs not connected.
- Agent communication: deterministic tests only; live-LLM 0/21.

## Patch V2 integration (owner-supplied ZIP, 23:45 IST)
ZIP sha256 verified, MANIFEST 16/16 OK, static scan: core stdlib-only,
Gemini gated off by default, shell script NOT executed. Isolated
regression reproduced 10/10 exit 0, then integrated as
`lexagent/hybrid_v2/` + held-out datasets + adapted tests (10) +
docs; saving-clause check wired into verifier Stage 2. Overlap map:
Patch V2 adds Indic normalisation, injection quarantine, RRF/DBSF/
CombSUM fusion, temporal graph pipeline, saving clauses, proposition
guard — complements Sprint 01 legal_graph (evidence-classified edges)
and verifier; no duplication removed, stronger safeguards retained.

## E5-small genuine run
intfloat/multilingual-e5-small ONNX INT8 (112 MB, MIT), batch-size-1,
2 threads: held-out ZIP n=25 R@1 0.96 R@5 0.96 R@10 1.0 MRR 0.9657
(PA 7/7, HI 7/7, EN 10/11), mean query latency 5.1 ms, peak RSS
544.9 MB. Sprint01 fixture n=17 R@1 0.8235 MRR 0.8771 (PA 2/2).
E5-large/BGE-M3 not run — available RAM 0.65–1.6 GiB.
