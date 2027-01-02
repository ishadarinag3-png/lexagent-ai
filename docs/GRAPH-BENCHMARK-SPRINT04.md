# Sprint 04 Lane C — Graph verification + benchmark improvement

Strict ₹0, no merge/deploy/paid/live API, `publication_allowed=false`,
Gate 0 **OPEN**, Level A **0**. Protected/Codex files untouched.
Frozen eval hashes unchanged (runner hash-verifies via Sprint03
`load_dataset`); **eval was not used for tuning** — variants compared on
dev 36 only, winner chosen by predeclared dev rule, then measured on the
frozen 162. One rerun occurred after fixing a duplicate-neighbour bug in
the hop boost (found via authentic nDCG > 1); variant and rule unchanged.
Human review: 0/162 frozen, 0/24 authentic v2.

## 1. Graph edges (`data/gate0/graph_sprint04.json`)

Standard: *verified* only where operative primary text was located/read
(official statute/Gazette/court page, or official-primary register
excerpt); secondary corroboration alone stays *candidate*; citation alone
never infers treatment. Qualified flags record scope limits.

**16 edges total: verified 12, candidate 4, rejected 0.**
Original 12 candidates → **verified 8, candidate 4**; plus Sprint03's
2 verified carried, plus **2 new verified** edges.

| Edge | Relation | Sprint04 status | Evidence (anchor) |
|---|---|---|---|
| 001 Reg Act s.17(1A) → TPA s.53A | cross_reference | verified | official-primary register excerpt; e-Gazette Act 48/2001 snippet |
| 002 Reg Act s.49 proviso → SRA 1963 Ch.II | saving | verified (qualified: 1963 target is editorial footnote to 1877 text) | official-primary excerpt |
| 003 Act 48/2001 → Reg Act ss.17(1A),49 | amends | verified (carried) | official footnotes |
| 004 BSA s.170(1) → IEA repeal | repeals | **candidate** | official India Code Act page located; s.170 text not read on official page, secondary only |
| 005 BSA s.170(2) → IEA pending saving | saving | **candidate** | same as 004 |
| 006 BSA s.63 → IEA s.65B | temporal_transition | verified (correspondence **with change**, not identity) | NCRB/MHA official corresponding-section table row |
| 007 RBD Amendment 12/2026 s.2 → RBD s.13(3)/(3A) | amends | verified | e-Gazette PDF read, CG-DL-E-06082026-275249 |
| 008 S.O. 5081(E) → RBD Amendment commencement 1-10-2026 | temporal_commencement | **candidate** | secondary quoting CG-DL-E-16092026-276259; official notification not located |
| 009 Commercial Courts Schedule → CPC | amends | verified (carried, commercial disputes only) | official Schedule |
| 010 Constitution Art.141 → SC law binding | court_hierarchy | verified | Legislative Dept Constitution ed. 10-9-2026, p.65 operative text |
| 011 Art.227 → P&H HC superintendence | court_hierarchy | verified | P&H HC official jurisdiction page + Art.227(1) text |
| 012 Punjab Courts Act 1918 → subordinate civil jurisdiction | court_hierarchy | verified (qualified: official court note, current Act text still pending) | P&H HC page |
| 013 CPC s.148A(5) → caveat 90 days | temporal | verified (qualified: court reproduction; claimed 2025 s.148A(2) amendment unverified, excluded) | India Code section page + HC judgment quoting s.148A(5) |
| 014 Copyright s.52(1)(q)(ii) → register Acts reuse | reuse_basis_candidate | **candidate** | counsel decision required; no reuse conclusion |
| 015 **new** RBD s.13(3) Explanation → BNSS s.14(1) | cross_reference | verified | same e-Gazette Act 12/2026 |
| 016 **new** Art.227(4) → Armed Forces tribunal exclusion | court_hierarchy (negative scope) | verified (qualified) | P&H HC page reproducing Art.227(4) |

## 2. Improvement, dev-tuned only (`lexagent/benchmark_sprint04.py`)

1. **Gurmukhi↔Devanagari transliteration expansion** (Indic blocks offset
   0x100) appended to query for sparse BM25 and/or dense e5 — a Punjabi
   query can match Hindi-gloss text and vice versa. General script
   conversion, no topic lexicon, nothing learned from eval.
2. **Intent-gated cites-hop boost**: on linked/next-provision intent
   (generic EN/PA/HI phrases), outgoing cites/cross_reference/saving
   neighbours of the anchor (exact-citation doc, else hybrid top-1) rank
   immediately below the anchor. Fixes Sprint03 multi-hop expansion
   ranking (linked docs seeded at 0.48 below all seeds) without touching
   other categories.

Dev (36 queries, answerable 30), Hybrid+GraphRAG, selection score =
mean(R@1, R@5, MRR):

| Variant | R@1 | R@5 | MRR | score |
|---|---|---|---|---|
| baseline_sprint03 | 0.7333 | 0.8167 | 0.8690 | 0.8063 |
| translit_sparse | 0.7333 | 0.8167 | 0.8690 | 0.8063 |
| translit_sparse_dense | 0.7667 | 0.8167 | 0.8791 | 0.8208 |
| hop_only | 0.7333 | 0.9000 | 0.8690 | 0.8341 |
| **translit_sparse_dense_hop (chosen)** | **0.7667** | **0.9000** | **0.8791** | **0.8486** |

Dev multi-hop R@5: 0.5833 → 1.0 with hop boost. Dev PA R@1 (hybrid):
0.60 → 0.70 with transliteration.

## 3. Frozen eval 162, chosen variant only (answerable 141)

| System | R@1 | R@5 | R@10 | MRR | nDCG@10 |
|---|---|---|---|---|---|
| Sprint03 Hybrid | 0.5816 | 0.7234 | 0.7411 | 0.7345 | 0.7241 |
| Sprint04 Hybrid | **0.6099** | **0.7305** | **0.7447** | **0.7491** | **0.7351** |
| Sprint03 Hybrid+GraphRAG | 0.7801 | 0.8298 | 0.8369 | 0.8797 | 0.8595 |
| Sprint04 Hybrid+GraphRAG | 0.7695 | **0.9007** | **0.9007** | 0.8733 | **0.8790** |

Honest reading: Hybrid improves on every metric (PA R@1 0.3617 → 0.4255).
Hybrid+GraphRAG trades a small R@1/MRR dip (−0.0106 / −0.0064; PA R@1
0.7021 → 0.6915, HI 0.8936 → 0.8723, EN unchanged 0.7447) for large
R@5/R@10 gains (+0.0709 / +0.0638) driven by **multi-hop R@5
0.5833 → 1.0000** — the Sprint03 no-gain category. Cross-lingual R@5
unchanged 0.5417 (graph) / 0.375 (hybrid): transliteration helps PA
top-1 in hybrid but does not move cross-lingual recall@5. Fabricated
rejection 1.0 (deterministic citation guard, not retrieval).

## 4. Authentic corpus slice, eval v2 (small-n, not tuned on)

Frozen eval queries are synthetic-topic queries and do not map to
authentic provisions, so a versioned v2 set was authored: **13 docs**
(short excerpts only; labels: register official-primary 4, register
pending 5, official-primary Sprint04 3, official court note 1) and
**24 queries** (EN/PA/HI 8 each; exact 6, cross-lingual 14, multi-hop 4),
author-constructed, human review 0/24. Authentic graph: verified edge
001 plus Art.227→Punjab Courts Act combining verified 011+012 for
retrieval only (not a primary-stated relation); candidate edges excluded.
Candidate relation names are mapped to graph-schema relations
(cross_reference→cites, court_hierarchy→applies_to_chapter) for retrieval
only; originals preserved in `graph_sprint04.json`.

| System (chosen variant) | R@1 | R@5 | R@10 | MRR | nDCG@10 |
|---|---|---|---|---|---|
| Hybrid | 0.8750 | 0.9792 | 1.0000 | 0.9792 | 0.9767 |
| Hybrid+GraphRAG | 0.8750 | **1.0000** | 1.0000 | 0.9792 | **0.9846** |

Multi-hop R@5 0.875 → 1.0; PA R@1 0.8125, HI 0.9375, EN 0.875.
Small-n (24) author-constructed queries over 13 docs — engineering
signal only, not legal/production accuracy. Several excerpts remain
register-pending authenticity (BSA, CPC, Limitation, Copyright).

## 5. Resources / reproduce

Dense: genuine `intfloat/multilingual-e5-small` ONNX INT8
(qint8_avx512_vnni), batch-1, 2 threads, dims 384; child peak RSS
**546.3 MB**, mean latency **20.23 ms**/text, p95 67.39 ms, load 1.10 s.
Whole runner 23.68 s, parent peak RSS 40.3 MB.

```
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m lexagent.benchmark_sprint04
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m pytest tests/test_sprint04_graph_benchmark.py -q
```

Files: `data/gate0/graph_sprint04.json`,
`data/benchmark160/sprint04_results.json`,
`lexagent/benchmark_sprint04.py` (new; Sprint03 runner untouched),
`tests/test_sprint04_graph_benchmark.py`, this doc. No commit/push.

## Blockers / next

BSA s.170 and S.O. 5081(E) primary texts still to capture from official
Gazette/India Code PDF; Copyright reuse is counsel's call; Punjab Courts
Act current text pending. Cross-lingual R@5 remains weakest; PA hybrid
R@1 0.4255 still lags EN/HI. Human blind review 0/162 + 0/24 owed.
Gate 0 OPEN, Level A 0, `publication_allowed=false` throughout.
