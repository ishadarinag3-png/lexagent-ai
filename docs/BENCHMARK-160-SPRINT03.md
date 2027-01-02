# Sprint 03 — Benchmark-160 (162-query held-out PA/HI/EN)

Strict ₹0, offline, no merge/deploy/paid/schedule, `publication_allowed=false`,
Gate 0 open, Level A 0. **Human review: 0/162** — gold labels are
author-constructed, not human-reviewed; treat metrics as engineering signal,
not production/legal accuracy.

## Dataset (`data/benchmark160/`, frozen by sha256 in `manifest.json`)
- Eval **162** queries: EN 54 / PA (Gurmukhi) 54 / HI (Devanagari) 54.
  Categories per language: exact citation 8, cross-lingual 8, multi-hop 8,
  negation/numeric 10, fabricated citation 7, outdated 7, conflicting 6.
- Provenance per query: manuscript-topic 59, ZIP-heldout 35,
  synthetic-adversarial 68.
- Dev **36** queries (12/language), disjoint ids and query text; abstention
  thresholds calibrated on dev only (all calibrated to 0.0 — see caveat).
  Eval frozen by hash; runner refuses to run on hash mismatch.
- Corpus **94 docs**, labelled per doc: **real 2** (Constitution Art. 14/21
  public text from Sprint 01 fixture), **synthetic 92** (Sprint 01 fixture
  paraphrases, Sprint 02 ZIP held-out summaries, Sprint 03 synthetic topic /
  outdated / conflicting / PA-/HI-primary docs). Synthetic text is not law.
- Graph edges (`graph_edges.jsonl`): cites (multi-hop chain), supersedes
  (current → outdated), overrules (current → conflicting lower view), plus
  ZIP sample overrule/follow edges. All synthetic-labelled.

## Systems (`lexagent/benchmark_sprint03.py`)
- **Sparse**: BM25 over hybrid_v2 Indic normalisation/tokenisation.
- **Dense**: genuine `intfloat/multilingual-e5-small` ONNX INT8
  (qint8_avx512_vnni) via Sprint 02 embed venv + onnxruntime/tokenizers,
  batch-1, 2 threads, query:/passage: prefixes, mean-pool + L2.
  If venv/cache absent: subword fallback, labelled non-neural (smoke test).
- **Hybrid**: hybrid_v2 `hybrid_fuse_and_rerank` RRF (sparse + dense + exact
  citation).
- **Hybrid+GraphRAG**: hybrid_v2 `run_graph_rag_pipeline` over
  `TemporalCitationGraphV2` (seed = hybrid top-10, rank-scaled base scores,
  graph expansion + treatment rerank), hybrid tail appended.
- Citation-existence guard applies equally to all systems: a citation in the
  query that is absent from the corpus → abstain. This makes fabricated-
  citation rejection deterministic (1.0) and is **not** a retrieval result.

## Results (eval, answerable n=141; `data/benchmark160/results.json`)
| System | R@1 | R@5 | R@10 | MRR | nDCG@10 | Citation acc. | Correct abst. | FP | FN |
|---|---|---|---|---|---|---|---|---|---|
| Sparse BM25 | 0.2305 | 0.6879 | 0.7128 | 0.4716 | 0.5297 | 0.375 | 1.0 | 0 | 0 |
| Dense e5-small INT8 | 0.3830 | 0.6915 | 0.7730 | 0.5727 | 0.6128 | 0.625 | 1.0 | 0 | 0 |
| Hybrid RRF | 0.5816 | 0.7234 | 0.7411 | 0.7345 | 0.7241 | 1.0 | 1.0 | 0 | 0 |
| Hybrid+GraphRAG | 0.7801 | 0.8298 | 0.8369 | 0.8797 | 0.8595 | 1.0 | 1.0 | 0 | 0 |

Graph delta vs Hybrid: R@1 **+0.1985**, R@5 +0.1064, R@10 +0.0958,
MRR +0.1452, nDCG@10 +0.1354. Per-language R@1 (Hybrid → +Graph):
EN 0.7234→0.7447, PA 0.3617→0.7021, HI 0.6596→0.8936.
Per-category R@5 (Hybrid → +Graph): exact 1.0→1.0, cross-lingual
0.375→0.5417, multi-hop 0.5833→0.5833 (**no gain** — expanded linked docs
rank below top-5 under current base-score scaling), negation/numeric
0.7667→0.90, outdated 0.8571→1.0, conflicting 0.7778→1.0.

Honest reading: the graph gain is concentrated in outdated/conflicting
treatment reranking and superseding-authority anchoring on a synthetic
graph whose edges exactly encode those relations — it does **not** prove
graph extraction from real text, and multi-hop recall did not improve.
Cross-lingual remains the weakest category for every system.

## Resources
Dense child: peak RSS **546.6 MB**, mean latency **14.41 ms**/text batch-1
(p95 47.5 ms; includes corpus passages + dev+eval queries, 292 texts),
model load 0.42 s. Whole runner: 10.22 s, parent peak RSS 37.7 MB.

## Reproduce
```
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m lexagent.benchmark_sprint03          # run (uses frozen data)
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m pytest tests/test_benchmark_sprint03.py -q
```
`--build` regenerates dataset + manifest (changes frozen hashes — only for
a new benchmark version, never to tune on eval).

## Blockers / next
Human review 0/162 (needs Sim/Knight King blind review); Gate 0 lawful
corpus + counsel review before any real-text graph extraction claim;
cross-lingual PA weakness; multi-hop expansion ranking; E5-large/BGE-M3
still not run (RAM). Draft PR #51 update is coordinator-owned (no
commit/push from this lane).
