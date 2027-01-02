# Sprint 13 Lane C — Independent held-out benchmark + frozen ablations (216)

Strict ₹0, offline, deterministic, stdlib-only. No commit/push/merge/
deploy/paid/live API, `publication_allowed=false`, Gate 0 **OPEN**,
Level A **0**. **Human validation: 0/216** — scenarios and gold labels
authored by the Sprint13 Lane C agent; engineering signal only, never
legal accuracy. PA/HI wording is agent-authored, not native-validated.

## 1. Freeze protocol (freeze first, evaluate once)

- Dataset + manifest written and SHA256-hashed **before** any
  evaluation: frozen `2027-01-02T16:01:10Z`,
  `heldout_queries.jsonl` sha256
  `cceb08adaba81f4c349753190ca479079232f455fa9ff7a492de9b5f77022316`,
  manifest sha256
  `c7e2aef52448f538bb7134030a2bc86b2d19d84c76b3143832190f23001e6f3b`
  (`evaluation_status_at_freeze: not_evaluated`).
- All system parameters are predeclared constants in
  `lexagent/benchmark_sprint13.py` (RRF k=60, graph family decays,
  citation/section boosts, decision floor 0.0), authored before the
  single evaluation at `2027-01-02T16:01:35Z`. Nothing was tuned on
  this set. Any rerun after a code change is a regression run, not an
  independent held-out measurement.
- Repo convention check: prior benchmarks live in
  `data/<name>_sprintXX/` (`benchmark_auth_sprint06`,
  `challenge_sprint08`, `sprint10_challenge`); there is no `datasets/`
  tree, so this set is `data/benchmark_sprint13/`.

## 2. Dataset and separation

216 queries = 72 trilingual scenarios × EN/PA-Gurmukhi/HI-Devanagari
(72 each). Six scenario families, 36 queries each: multi-hop (all
answer, two gold docs), temporal (24 answer / 12 abstain),
jurisdictional (18/18), contradictory (18 answer pairs / 18
false-premise abstain), unanswerable (36 abstain), multilingual
paraphrase (36 answer). Totals: **132 answer / 84 abstain**.

Corpus is the authenticated 32-doc v-next corpus already in the repo,
reused unchanged: Sprint06 authentic 22 (exact substrings of Gate 0
register excerpts / Sprint01 fixture Art.14/21; 7 official-primary,
13 pending, 2 fixture) + Sprint08 destination 10 (official-primary
Art.141/227(1)/(4), e-Gazette RBD Act 12/2026 s.13(3)/(3A), P&H HC
jurisdiction page, quoted CPC s.26(2) proviso / s.35). Authenticity is
carried per doc, never upgraded; every doc's `text_sha256` is
re-verified at load. Unanswerable cases need text absent from these
32 docs (exact fees, BNSS s.14(1) operative text, IEA s.65B, SRA
Ch.II, Order VI Rule 15A form contents, BSA Schedule Parts, truncated
s.52(1)(r)/s.53A tails, current Punjab classes, full CPC s.35, one
fabricated INSC citation).

Separation vs all prior eval sets (benchmark160 dev/eval, Sprint06
dev/eval, Sprint07 FP challenge, Sprint08 challenge, Sprint09
challenge, Sprint10 dev/challenge — 1,032 prior queries):

- **Exact normalised-text overlap: 0.**
- **Max token Jaccard vs prior: 0.7941** (`s13_pa_62` vs Sprint06
  `s06_eval_pa_18`, same topic, different scenario/wording — disclosed,
  below the 0.85 near-duplicate line; 21/216 queries have a prior
  neighbour ≥0.60, none ≥0.85). Max char-3gram Jaccard 0.5667.
  Within-set max same-language token Jaccard 0.825 (shared category
  frames). Per-set detail + prior SHA256s are in `manifest.json`.
- **Proposition separation:** 72 new `proposition_id`s /
  `question_family`s, none reused. **Family separation:** 6 scenario
  families above. **Source separation is partial by necessity:** the
  finite authenticated 32-doc corpus is shared with prior sets, so
  separation rests on proposition + family + wording, not on source
  documents. This is stated in the manifest, not hidden.

## 3. Systems (frozen ablations)

Identical corpus, queries and decision floor for every row. **No dense
model and no cross-encoder was run, so none is claimed**
(`dense_model_run=false`, `cross_encoder_run=false` in results).

| System | What it is |
|---|---|
| `baseline_lexagent_bm25` | Raw-query BM25 only (LexAgent-style sparse; **not** the full production pipeline, no e5 dense) |
| `hybrid_rrf_dictionary` | RRF(k=60) of BM25-raw + BM25-dictionary-expanded + char-ngram (3–5) TF-IDF-dictionary-expanded |
| `hybrid_plus_citation_rerank` | Hybrid + **citation-aware rerank** (executed, labelled): exact-citation/section boost, historical-1928 demotion on current-position queries |
| `hybrid_rerank_graph_selective` | + verified-edge graph expansion (13 verified pairs from `data/graph_sprint08/graph_sprint08.json`; 7 candidate pairs excluded) **only** on textual linked-provision intent |
| `hybrid_rerank_graph_always_on` | Sensitivity row: graph expansion on every query |
| `corrective_adaptive` | Selective graph + low-margin corrective second pass + generic abstention guards (fabricated citation, missing-evidence/fee/date slots, jurisdiction mismatch, false-premise markers; query text only, never gold/category) |

Lane A check: no `lexagent/graph_sprint13.py` or
`lexagent/legal_intelligence_sprint13.py` existed at evaluation time,
so no Lane A module was imported; graph expansion uses the existing
verified retrieval pairs (the `legal_graph` selective pattern).

## 4. Results (answerable n=132, abstain n=84; `results.json`)

R@1 ceiling note: 54 answerable queries have two gold docs, so R@1
(graded recall at 1) cannot exceed 0.7955; MRR/nDCG carry the
two-gold signal. Citation accuracy is top-1 gold on 90 citation
queries. Citation FP = answered abstain-expected queries (a citation
is presented). Latency is per-query ranking+decision on this VM;
RAM is process peak RSS (tracemalloc peak ≤0.24 MB per system).

| System | R@1 | R@5 | R@10 | MRR | nDCG@10 | Decision acc. | E2E acc. | Prec. | Rec. | FP | FN | Correct abst. | Citation acc. | Latency mean/p95 ms | Peak RSS MB |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Baseline BM25 | 0.3485 | 0.5379 | 0.5985 | 0.5365 | 0.5253 | 0.4815 | 0.4537 | 0.5862 | 0.5152 | 48 | 64 | 0.4286 | 0.4778 | 0.448 / 0.606 | 25.6 |
| Hybrid RRF+dictionary | 0.4773 | 0.9773 | 0.9924 | 0.7789 | 0.8234 | 0.6296 | 0.4028 | 0.6226 | 1.0000 | 80 | 0 | 0.0476 | 0.6222 | 9.826 / 11.287 | 25.8 |
| + citation rerank | 0.4773 | 0.9773 | 0.9924 | 0.7789 | 0.8234 | 0.6296 | 0.4028 | 0.6226 | 1.0000 | 80 | 0 | 0.0476 | 0.6222 | 10.640 / 11.972 | 25.8 |
| + GraphRAG selective | 0.4773 | 0.9773 | 0.9924 | 0.7789 | **0.8240** | 0.6296 | 0.4028 | 0.6226 | 1.0000 | 80 | 0 | 0.0476 | 0.6222 | 10.638 / 11.910 | 25.8 |
| + GraphRAG always-on | 0.4773 | 0.9318 | 0.9924 | 0.7701 | 0.8164 | 0.6296 | 0.4028 | 0.6226 | 1.0000 | 80 | 0 | 0.0476 | 0.6222 | 10.719 / 11.938 | 25.8 |
| Corrective-adaptive | 0.4773 | 0.8864 | 0.9924 | 0.7574 | 0.8056 | **1.0000** | **0.7731** | 1.0000 | 1.0000 | **0** | **0** | **1.0000** | 0.6222 | 15.812 / 22.648 | 25.8 |

### Honest deltas

- **Hybrid vs baseline:** R@5 +0.4394, MRR +0.2424 — almost entirely
  PA/HI dictionary bridging (baseline PA/HI R@5 0.3068 → hybrid
  selective PA/HI R@5 0.9659; EN unchanged R@1 0.75/R@5 1.0). Baseline
  FN 64 are mostly zero-score PA/HI rankings. But the bare decision
  floor then answers almost everything: FP 80/84, correct abstention
  0.0476. Retrieval gain without a decision layer is not usable.
- **Citation rerank delta: exactly 0.0000** on every metric (queries
  rarely carry an exact citation string). It is executed and labelled,
  and it does not help here.
- **Graph delta (selective vs hybrid+rerank): R@1/R@5/R@10/MRR/
  citation/decision/E2E all 0.0000; nDCG@10 +0.0006.** Graph is
  therefore **optional** on this corpus — selective expansion avoids
  harm but earns no recall/MRR improvement, consistent with
  Sprint06/07/08 near-zero graph deltas. **Always-on graph harms:**
  R@5 −0.0455, MRR −0.0088, nDCG@10 −0.0070. Selective-only is the
  justified configuration; do not enable always-on.
- **Corrective-adaptive decision accuracy 1.0000 (FP 0 / FN 0) must
  not be read as generalisation.** The same agent authored the
  scenarios and the generic guards, so guard slots align with the
  abstain classes by construction. Sprint08 showed safeguard FP
  returning on truly fresh paraphrases (FP 17/78); expect the same
  here under independent authorship/human review. Its corrective
  second pass also **harms ranking**: R@5 0.8864 vs 0.9773 selective
  (−0.0909), MRR −0.0215, at +49% mean latency. Keep the guards as a
  hypothesis, drop or re-test the second pass on dev only.

By language (selective graph): EN R@1 0.7500 R@5 1.0000 MRR 0.9773;
PA R@1 0.3295 R@5 0.9659 MRR 0.6769; HI R@1 0.3523 R@5 0.9659 MRR
0.6826. PA/HI top-1 remains the binding retrieval weakness without a
genuine multilingual dense model (not run here).

## 5. Dependency / interface requirements (selected repo patterns)

Only compatible, justified patterns were relied on; implementation is
stdlib-only (Python ≥3.9, no pip installs, no network, ₹0) and
imports **nothing** from the repo, so it cannot break or be broken by
concurrent lanes:

| Pattern relied on | Exact interface required | How used |
|---|---|---|
| Corpus jsonl (Sprint06 + Sprint08 destination) | rows with `id`, `citation`, `section_ref`, `text`, `source_id`, `authenticity_status`, `text_sha256`, `publication_allowed=false` | read-only; hash re-verified; 32 unique ids asserted |
| Graph retrieval pairs (Sprint08) | `retrieval_doc_pairs[]` with `from_doc`, `to_doc`, `family`, `status`, `edge_id` | only `status="verified"` (13) enter expansion; candidate (7) excluded; family → predeclared decay |
| Prior query jsonl (9 sets) | rows with `id`, `query` | semantic-dedup audit only (token + char-3gram Jaccard) |
| Dictionary expansion / citation rerank / selective graph (Sprint05/06 concepts) | concept only | reimplemented in stdlib; no code copied, no e5/ONNX dependency |
| Lane A graph module (if it appears) | expected: `expand(ranked: list[tuple[str,float]], query: str) -> list[tuple[str,float]]`, verified edges only, `publication_allowed=false` | optional import point; absent at evaluation, not required |

Not adopted, deliberately: dense e5/ONNX and any cross-encoder (no
genuine local run in this lane → no claim), candidate graph edges in
the main row, always-on graph (measured harm), treatment inference
from citation edges (never; neighbours are retrieval expansion only).

## 6. Caveats / blockers

32-doc corpus inflates R@5/R@10; 13/22 Sprint06 docs pending
authenticity and destination-doc terms remain counsel-pending (Gate 0
OPEN, Level A 0). Agent-authored queries/gold/guards, human
validation 0/216 — Sim/Knight King blind review owed before any
accuracy claim. Corrective-guard perfection and PA/HI wording are
the two largest validity risks. Corpus growth (official-primary
capture) and a genuine multilingual dense run remain the binding
constraints on PA/HI R@1 and graph value.

## 7. Files / reproduce

`lexagent/benchmark_sprint13.py`, `tests/test_sprint13_benchmark.py`
(10 tests), `data/benchmark_sprint13/` (`heldout_queries.jsonl`,
`manifest.json`, `results.json`), this doc. No commit/push.

```
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  python3 tests/test_sprint13_benchmark.py -v
# --build freezes a NEW dataset version (changes hashes; never to tune
# on this set). Default run re-evaluates = regression run only.
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  python3 lexagent/benchmark_sprint13.py
```
