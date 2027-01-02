# Sprint 06 Lane B — Authentic benchmark + graph expansion

Strict ₹0, offline, no commit/push/merge/deploy/paid/live API,
`publication_allowed=false`, Gate 0 **OPEN**, Level A **0**.
**Human validation: 0/156** — queries and gold labels are authored by
the Sprint06 Lane B agent (templated category frames over authored
EN/PA/HI topic phrases); engineering signal only, not legal accuracy.
Frozen Sprint03 162 benchmark hash-verified unchanged before and after
the run (`frozen162_unchanged=true` in results); it was not tuned on,
and this benchmark is independent of it (new corpus, new queries).

## 1. Corpus (`data/benchmark_auth_sprint06/`, frozen by sha256)

Authenticity rule, stricter than Sprint04 v2: **every corpus document's
text is an exact substring of a Gate 0 register excerpt**
(`data/gate0/source_register.json`, excerpt sha256 re-verified at
build) or of the Sprint01 fixture's Constitution Art.14/21 public
text. No synthetic paraphrase corpus, no shortened/rewritten provision
text (a test asserts substring containment for all 22 docs).

- **22 docs**: register-excerpt anchors 20 + fixture Art.14/21 2.
  Authenticity carried per doc, never upgraded: **official-primary 7**
  (Registration Act ss.17/49, TPA s.53A, Commercial Courts Schedule),
  **pending 13** (CPC s.148A, BSA ss.63/170, Limitation s.5, Copyright
  s.52, Punjab 1928 notification — secondary-corroborated wording in
  the register), **fixture public text 2**.
- G0-DOC-008/009 (RBD Act/amendment) contain **no verbatim excerpt**
  and G0-DOC-005 only headings, so they contribute **no corpus doc**;
  questions needing that missing primary text are abstention cases.
- Each doc records source_id, document identity, publisher, URL,
  anchor, register excerpt sha256 and anchor-text sha256 (hash of the
  stored anchor text only, **not** official document bytes).

## 2. Queries (dev/eval separate)

Eval **156** (EN/PA-Gurmukhi/HI-Devanagari 52 each), dev **36**
(12 each), disjoint by id and normalised query text (asserted).
Per language eval: exact citation 6, difficult terminology 8,
paraphrase 8, amendment 6, temporal 6, conflicting 4, multi-hop 6,
fabricated citation 4, abstention 4. Answerable **132**, abstain
**24** (12 fabricated + 12 missing-primary-text: Punjab caveat fee,
RBD 2026 magistrate/fee, claimed 2025 s.148A(2) change, Art.141
operative text). Abstention thresholds calibrated on dev only (all
calibrated to 0.0 — raising them hurt dev answerable accuracy more
than it helped dev abstention; non-fabricated abstention is therefore
**not solved**, see FP below). Eval was not used for tuning.

## 3. Systems (`lexagent/benchmark_sprint06.py`)

- **Sparse**: BM25, raw query. **Dense**: genuine
  `intfloat/multilingual-e5-small` ONNX INT8 (qint8_avx512_vnni) via
  the Sprint02 embed venv/cache, batch-1, 2 threads, raw query.
- **Hybrid**: Sprint05 dev-chosen `dict_plus_cite` config
  (dictionary + Gurmukhi↔Devanagari transliteration expansion,
  sparse+dense; citation rerank). Sparse/dense are raw baselines, so
  the hybrid gain includes query expansion — labelled, not hidden.
- **Hybrid+Graph**: hybrid + verified-edge neighbour expansion
  (seed top-10 rank-scaled, family decay, Sprint04 hop boost on
  linked-provision intent). Candidate edges excluded; a labelled
  candidate-included sensitivity row is reported separately.
- Citation-existence guard (invented reporter citations, sections
  outside the corpus provision set, Articles other than 14/21)
  applies equally to all systems; fabricated rejection is
  deterministic, **not** a retrieval result.

## 4. Results (eval, answerable n=132; `results.json`)

| System | R@1 | R@5 | R@10 | MRR | nDCG@10 | Citation acc. (n=18) | Correct abst. | FP | FN |
|---|---|---|---|---|---|---|---|---|---|
| Sparse BM25 | 0.6061 | 0.7045 | 0.7045 | 0.7045 | 0.6960 | 0.9444 | 0.9167 | 2 | 38 |
| Dense e5-small INT8 | 0.7273 | 0.9735 | 0.9811 | 0.8880 | 0.9038 | 1.0000 | 0.7500 | 6 | 0 |
| Hybrid (Sprint05 cfg) | 0.8182 | 0.9811 | 0.9848 | 0.9553 | 0.9580 | 1.0000 | 0.7500 | 6 | 0 |
| Hybrid+Graph (verified) | 0.8182 | 0.9811 | 0.9848 | 0.9555 | 0.9592 | 1.0000 | 0.7500 | 6 | 0 |
| +candidate sensitivity | 0.8182 | 0.9811 | 0.9848 | 0.9555 | 0.9592 | 1.0000 | 0.7500 | 6 | 0 |

Graph delta vs Hybrid: R@1/R@5/R@10/citation **0.0000**, MRR
**+0.0002**, nDCG@10 **+0.0012**. This near-zero delta is the honest
authentic-corpus result, in sharp contrast to the synthetic-corpus
Sprint03 graph gain (+0.1985 R@1): only **3 verified edges map to
corpus doc pairs** (001 Reg s.17(1A)→TPA s.53A; 017 Reg s.49→TPA,
act-level; 023 Reg s.49→s.17, section-level). Most verified edges
point to provisions with no corpus anchor (SRA Ch.II, IEA s.65B,
Art.141/227, RBD s.13, CPC ss.26/35) and cannot affect ranking.
Candidate pairs (027 BSA s.63(4)→63(1), 028 CPC s.148A(5)→(1)) add
nothing measurable either. Graph value here is provenance/treatment
discipline, not recall — until the corpus contains the linked
provisions.

Per-language Hybrid R@1/R@5: EN 0.8864/1.0000, PA 0.8068/1.0000,
HI 0.7614/0.9432 (Sparse PA R@1 0.4659, HI 0.4659 — raw BM25 cannot
match PA/HI queries to English provision text; 38 sparse FN are
empty rankings, which also flatters sparse correct-abstention).
Per-category Hybrid R@1/R@5: exact 1.0/1.0, amendment 1.0/1.0,
temporal 1.0/1.0, terminology 0.8333/0.9583, paraphrase
0.7917/0.9583, conflicting 0.5000/0.9583, multi-hop 0.5000/1.0000
(linked doc is in top-5 but rarely top-1; R@1 counts both gold docs).
FP=6 for dense/hybrid/graph = the Punjab-fee and RBD questions in all
3 languages answered from neighbouring provisions instead of
abstaining; fabricated rejection 1.0 is the guard, not retrieval.

**Small-corpus caveat (bounds everything above):** 22 docs, so
R@5/R@10/MRR are inflated by construction and not comparable to
large-corpus retrieval; 13/22 docs are pending-authenticity excerpts;
queries are agent-authored with templated frames, human validation
0/156. This measures PA/HI/EN retrieval over authentic provision
anchors — the test Sprint05 said was owed — not production accuracy.

## 5. Graph (`data/graph_sprint06/graph_sprint06.json`)

**30 edges: verified 17, candidate 13, rejected 0.** Carried Sprint05
22 unchanged (verified 15, candidate 7); new Sprint06 8 (verified 2,
candidate 6). No new primary capture; new verified edges anchor only
in official-primary register excerpts. Relation families are kept
distinct and never collapsed: citation 10, amendment 7, temporal 5,
hierarchy 4, saving 2, repeal 1, reuse-candidate 1, **treatment 0**
(verified by family: citation 5, amendment 5, hierarchy 4, temporal
2, saving 1; candidate: citation 5, temporal 3, amendment 2, repeal
1, saving 1, reuse 1). **Treatment is never inferred from citation**
(or amendment/repeal/saving): no verified treatment edge exists
because no primary judgment-treatment evidence has been captured.

New verified: 023 Registration Act s.49 → s.17 cross-reference
(G0-DOC-002); 024 Commercial Courts Schedule para 1 → CPC s.26
amendment (G0-DOC-010, refines 009). New candidate: 025 Limitation
s.5 Explanation → High Court judgment/order; 026 Copyright
s.52(1)(r) → Indian-language translation (conditions not in excerpt,
counsel question stands); 027 BSA s.63(4) → s.63(1); 028 CPC
s.148A(5) → s.148A(1); 029 S.O. 3118 → Limitation commencement
1-1-1964 (official metadata only); 030 RBD Amendment Act 20/2023 →
RBD s.13 (secondary only). All candidate edges are excluded from
verified claims and from Hybrid+Graph.

## 6. Resources / reproduce

Dense child: peak RSS **545.9 MB**, mean latency **15.66 ms**/text
batch-1 (p95 45.43 ms, 406 texts), load 0.82 s, dims 384. Whole
runner 10.57 s, parent peak RSS 37.4 MB.

```
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m lexagent.benchmark_sprint06           # run (frozen data)
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m pytest tests/test_benchmark_sprint06.py -q
```
`--build` regenerates corpus/queries/graph + manifest (changes frozen
hashes — only for a new benchmark version, never to tune on eval).

Files: `data/benchmark_auth_sprint06/` (corpus_manifest.json,
corpus/dev/eval jsonl, results.json),
`data/graph_sprint06/graph_sprint06.json`,
`lexagent/benchmark_sprint06.py`, `tests/test_benchmark_sprint06.py`
(8 tests), this doc. No commit/push.

## Blockers / next

Human blind validation 0/156 (Sim/Knight King); Gate 0 counsel +
official-primary capture for the 13 pending excerpts and for
RBD/Art.141/227 anchors (without them graph delta stays ~0 and
abstention cases stay unanswerable); non-fabricated abstention needs
a dev set with more abstention examples before thresholding can work;
corpus must grow beyond 22 anchors before R@5/R@10 mean anything.
Gate 0 OPEN, Level A 0, `publication_allowed=false` throughout.
