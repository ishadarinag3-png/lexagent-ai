# Sprint 05 Lane B — P3 Punjabi retrieval + P4 graph expansion

Strict ₹0, no live API/paid/deploy/merge, `publication_allowed=false`,
Gate 0 **OPEN**, Level A **0**. Frozen eval files hash-verified unchanged
before and after (`load_dataset` + explicit SHA-256 check); **eval was
not used for tuning** — 16 component configurations were ablated on dev
36 (answerable 30) only, the winner chosen by a rule declared in
`lexagent/retrieval_sprint05.py` before the run, then measured **once**
on the frozen 162. Eval query vectors were computed only after
selection, for the chosen configuration. Human review: 0/162.
`legal_graph.py` was not edited (no need found; graph additions are data
only, coordinator may integrate later).

## 1. Components (`lexagent/retrieval_sprint05.py`, composable flags)

Base = Sprint04 chosen variant (Gurmukhi↔Devanagari transliteration
sparse+dense, intent-gated cites-hop boost); it reproduces Sprint04 dev
graph metrics exactly (R@1 0.7667, R@5 0.9000, MRR 0.8791).

- **dictionary** — 164 PA/HI/EN legal-vocabulary triples extending
  `legal_terminology.py` (409 forward terms). PA/HI query terms add
  English glosses; English phrases add PA+HI equivalents (reverse),
  applied to sparse query, dense query, or both. General legal usage +
  dev split only; no frozen-eval query was read to build it (a test
  asserts no eval query string appears in the module). Retrieval aid
  only, never evidence of law.
- **normalize** — extra Indic folding (addak/tippi/bindi, §, citation
  letter/digit split) on query + sparse index + dense.
- **doc_gloss** — index-side dictionary gloss appended to corpus text.
- **prf** — one pseudo-relevance-feedback round (top-3 sparse docs'
  distinctive tokens appended, sparse re-ranked).
- **cite_rerank** — exact-citation pin + demotion (6 places) of docs
  that are the target of an explicit labelled supersedes/overrules
  edge. Citation alone never infers treatment; only labelled edges do.

## 2. Dev ablation (36 queries, answerable 30; cross-lingual n=6, PA n=10)

Predeclared score = 0.50·mean(graph R@1,R@5,MRR) + 0.25·graph
cross-lingual R@5 + 0.25·hybrid PA R@1; tie-break fewer components.

| Variant | score | G R@1 | G R@5 | G MRR | G cross R@5 | H R@1 | H R@5 | H PA R@1 | H cross R@5 |
|---|---|---|---|---|---|---|---|---|---|
| base_sprint04 | 0.7660 | .7667 | .9000 | .8791 | .6667 | .5667 | .7000 | .7000 | .3333 |
| add_normalize | 0.7326 | .7333 | .9000 | .8624 | .6667 | .5333 | .7000 | .6000 | .3333 |
| add_dict_sparse | 0.8329 | .8000 | .9667 | .9306 | .8333 | .6000 | .8500 | .7000 | .6667 |
| add_dict_sparse_dense | 0.9070 | .8000 | 1.0000 | .9417 | 1.0000 | .6667 | .9167 | .8000 | 1.0000 |
| add_dict_no_reverse | 0.8071 | .8000 | .9333 | .9091 | .6667 | .7000 | .8333 | .8000 | .6667 |
| add_doc_gloss | 0.7631 | .7333 | .9333 | .8617 | .6667 | .6000 | .8000 | .7000 | .5000 |
| add_prf | 0.7079 | .7333 | .8667 | .8476 | .5000 | .5667 | .7000 | .7000 | .3333 |
| add_cite_rerank | 0.6764 | .7000 | .8333 | .8254 | .3333 | .6667 | .7000 | .8000 | .3333 |
| **dict_plus_cite (chosen)** | **0.9167** | **.8333** | **1.0000** | **.9667** | **1.0000** | **.7667** | **.9500** | **.8000** | **1.0000** |
| dict_plus_prf | 0.9006 | .8000 | .9667 | .9370 | 1.0000 | .6667 | .8833 | .8000 | 1.0000 |
| full (all 6) | 0.9157 | .8333 | 1.0000 | .9611 | 1.0000 | .7667 | .9500 | .8000 | 1.0000 |
| full_minus_normalize | 0.9157 | .8333 | 1.0000 | .9611 | 1.0000 | .7667 | .9500 | .8000 | 1.0000 |
| full_minus_dict | 0.7892 | .7333 | .9333 | .8686 | .6667 | .7333 | .8500 | .8000 | .6667 |
| full_minus_doc_gloss | 0.9167 | .8333 | 1.0000 | .9667 | 1.0000 | .7667 | .9000 | .8000 | 1.0000 |
| full_minus_prf | 0.9060 | .8000 | 1.0000 | .9361 | 1.0000 | .7667 | .9500 | .8000 | 1.0000 |
| full_minus_cite_rerank | 0.8985 | .8000 | .9667 | .9242 | 1.0000 | .6667 | .9000 | .8000 | 1.0000 |

Honest reading (dev, small-n): dictionary sparse+dense is the dominant
gain; reverse EN→PA/HI expansion is essential for cross-lingual
(no-reverse cross R@5 .6667 vs 1.0000). **Negative results:**
normalize alone hurts (PA R@1 .70→.60), PRF alone hurts, doc_gloss is
mixed (graph R@1 down, hybrid R@5 up), cite_rerank alone hurts overall
(graph cross R@5 .6667→.3333) but helps in combination with dictionary
(dict_plus_cite > dict alone; full_minus_cite_rerank < full) — an
interaction on n=30, not a settled law. Chosen `dict_plus_cite` ties
`full_minus_doc_gloss` on score and wins the fewer-components
tie-break (3 vs 5). Normalize/doc_gloss/prf are **not** in the chosen
config.

## 3. Frozen eval 162, chosen variant only (answerable 141)

| System | R@1 | R@5 | R@10 | MRR | nDCG@10 |
|---|---|---|---|---|---|
| Sprint04 Hybrid | 0.6099 | 0.7305 | 0.7447 | 0.7491 | 0.7351 |
| **Sprint05 Hybrid** | **0.7872** | **0.8865** | **0.9220** | **0.9205** | **0.9118** |
| Sprint04 Hybrid+Graph | 0.7695 | 0.9007 | 0.9007 | 0.8733 | 0.8790 |
| **Sprint05 Hybrid+Graph** | **0.8085** | **0.9787** | **1.0000** | **0.9355** | **0.9514** |

Cross-lingual (n=24): Hybrid R@1 0.3333→**0.6250**, R@5 0.3750→**1.0000**,
R@10 1.0000, MRR 0.8125, nDCG@10 0.8616; Hybrid+Graph R@1
0.5417→**0.6250**, R@5 0.5417→**1.0000**, R@10 1.0000, MRR 0.8125,
nDCG@10 0.8616 (Sprint04 cross MRR/nDCG/R@10 were not recorded).
PA hybrid R@1 0.4255→**0.7660**; PA graph R@1 0.6915→**0.8085**.
EN graph R@1 unchanged 0.7447 (EN hybrid 0.7234→0.7447); HI graph
0.8723→0.8723, HI hybrid 0.6809→0.8511. Fabricated rejection 1.0
(deterministic citation guard, not retrieval).

Per-language Sprint05 (n=47 each): Hybrid EN R@1/R@5 .7447/.9149,
PA .7660/.8617, HI .8511/.8830; Graph EN .7447/1.0000, PA .8085/.9574,
HI .8723/.9787. Per-category graph R@5: exact 1.0, cross-lingual 1.0,
multi-hop 1.0, negation/numeric 1.0, outdated .9048, conflicting .9444.

**Caveat that bounds all of the above:** the frozen corpus is 92/94
synthetic paraphrase docs whose PA/HI gloss phrases use standard legal
vocabulary — exactly what a legal dictionary expands to. The gain is
real on this benchmark and the mechanism (bidirectional dictionary
bridging script/language gaps that e5-small + transliteration miss) is
sound, but the magnitude will not transfer unchanged to authentic
judgment/statute text. Cross-lingual R@1 (0.6250) is now the weakest
slice; R@5 saturation partly reflects the small 94-doc corpus. Blind
human review remains 0/162; an authentic-corpus PA/HI query set is the
next honest test, not more tuning on this one.

## 4. Graph (`data/graph_sprint05/graph_sprint05.json`)

**22 edges: verified 15, candidate 7, rejected 0.** Carried Sprint04
16 unchanged (verified 12, candidate 4); new Sprint05 6 (verified 3,
candidate 3). No new primary capture was made and no automated India
Code fetch was used (its terms require written permission for
automated/commercial access); new verified edges anchor only in
official-primary register excerpts already in the Gate0 register.

Remaining 4 candidates re-checked against register/evidence files —
**all stay candidate**: 004/005 BSA s.170 (register G0-DOC-004 excerpt
has the wording but authenticity pending, secondary-corroborated,
official PDF not read), 008 S.O. 5081(E) (official notification still
not in evidence files), 014 Copyright reuse (counsel decision).

New verified: 017 Registration Act s.49 → TPA 1882 cross-reference
(G0-DOC-002); 018 Commercial Courts Schedule para 1 → CPC Order VI
Rule 15A (G0-DOC-010, commercial-disputes scope); 019 Schedule para 2
→ CPC s.35 substitution (G0-DOC-010; specific-anchor refinement of
carried 009). New candidate: 020 Limitation s.5 → CPC Order XXI
exception (G0-DOC-006 authenticity pending); 021 S.O. 849(E) → BSA
commencement 1-7-2024 (official metadata only, operative notification
not in evidence); 022 CPC (Amendment) Act 1976 → s.148A insertion
(secondary corroboration only). Candidate edges are excluded from any
verified claim; citation never infers judicial treatment.

## 5. Resources / reproduce

Dense: genuine `intfloat/multilingual-e5-small` ONNX INT8
(qint8_avx512_vnni) from the existing Sprint02 isolated venv/cache,
batch-1, 2 threads, dims 384. Dev phase child peak RSS **546.5 MB**,
mean 36.71 ms/text, p95 65.90 ms, load 1.36 s. Eval phase peak RSS
**546.2 MB**, mean 41.87 ms, p95 66.72 ms, load 0.89 s. Whole runner
43.29 s, parent peak RSS 40.8 MB.

```
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m lexagent.retrieval_sprint05
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m pytest tests/test_retrieval_sprint05.py -q
```

Files: `lexagent/retrieval_sprint05.py`,
`data/retrieval_sprint05/sprint05_results.json`,
`data/graph_sprint05/graph_sprint05.json`,
`tests/test_retrieval_sprint05.py` (14 tests), this doc. No commit/push.

## Blockers / next

Authentic PA/HI retrieval is still unmeasured (synthetic corpus;
blind review 0/162). BSA s.170 / S.O. 5081(E) / S.O. 849(E) operative
primary texts and Copyright reuse remain open (Gate 0). Dictionary
needs Sim/native-speaker review before any product use; normalize/PRF
need authentic-text dev data before revisiting. Gate 0 OPEN, Level A 0,
`publication_allowed=false` throughout.
