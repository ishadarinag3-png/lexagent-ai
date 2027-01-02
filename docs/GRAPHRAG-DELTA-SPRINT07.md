# Sprint 07 Lane D — GraphRAG delta diagnosis + expansion

Strict ₹0, no commit/push/merge/deploy/paid/live API,
`publication_allowed=false`, Gate 0 **OPEN**, Level A **0**,
human validation **0/156**. Treatment is never inferred from
citation alone; verified treatment edges remain **0**. India Code
was not fetched (automated access not permitted). Lane C files
(safeguards/challenge set) untouched; `lexagent/legal_graph.py`
untouched.

> **Measurement status: NOT RUN in this lane.** An execution-risk
> check on the initial repository listing blocked running
> repository code — including `pytest` and the benchmark — without
> the owner's go-ahead, so no Sprint07 delta number is claimed
> here. The wrapper below performs the full protocol once
> execution is approved: tune fusion/traversal on the 36 dev
> queries only, then measure the authentic 156 eval exactly once.
> Diagnosis counts in §1 were derived by reading the frozen
> Sprint06 artefacts; `diagnose()` recomputes them from the files.

## 1. Diagnosis: why the Sprint06 authentic delta was ~0

Sprint06: Hybrid R@1 0.8182 = Hybrid+Graph 0.8182, ΔR@5/R@10 0,
ΔMRR +0.0002, ΔnDCG@10 +0.0012 (synthetic Sprint03 gain was
+0.1985 R@1). Five candidate causes, instrumented
(`data/graph_sprint07/diagnosis_sprint07.json`):

1. **Destination docs absent — primary cause.** Of 17 verified
   edges, only **3** map to a corpus doc pair; **14/17 (82%)**
   point to provisions with no corpus anchor (SRA Ch.II, IEA
   s.65B, Art.141/227, RBD s.13, CPC ss.26/35, BNSS s.14(1)).
   Verified pair endpoints cover **4 of 22** corpus docs.
   Candidate: 2 pairs of 13 candidate edges.
2. **Relation types present but not traversable.** Verified
   families: citation 5, amendment 5, hierarchy 4, temporal 2,
   saving 1, treatment 0 — yet **all 3 traversable pairs are
   citation-family**. Amendment/hierarchy/temporal/saving edges
   contribute 0 traversable pairs, again because destinations
   are absent, not because the families are irrelevant in law.
3. **Gold-pair coverage low.** Of 18 two-gold multi-hop eval
   queries, only **5** have a verified edge connecting their two
   gold docs (4 candidate-only, **9 no edge at all**). Of 11
   two-gold conflicting queries, **0** have any edge connecting
   the gold pair in Sprint06.
4. **Query distribution + metric ceilings.** Multi-hop is
   18/156 eval (11.5%); hop-intent phrases occur only in
   multi-hop templates, so hop boost can fire on at most 18
   queries (3/36 dev — dev tuning is therefore weakly powered
   for graph parameters). `recall@k` is the fraction of gold
   docs in top-k, so two-gold queries cap R@1 at 0.5: Hybrid
   multi-hop R@1 is already **at ceiling** (0.5, R@5 1.0,
   MRR 1.0) and only nDCG ordering can move (0.9817 → 0.9909
   in Sprint06). Overall R@1 ceiling is **0.8902** (103
   single-gold + 29 two-gold of 132 answerable), not 1.0.
   Amendment/temporal/exact-citation (54 queries) already score
   Hybrid R@1 1.0. Remaining headroom is mainly single-gold
   terminology/paraphrase queries whose gold docs sit mostly
   outside the verified endpoint set. Hybrid R@5 0.9811 /
   R@10 0.9848 leave almost no recall headroom on a 22-doc
   corpus.
5. **Fusion weight — not the binding constraint.** Seed bases
   are 0.95, 0.91, 0.87, …; a citation neighbour (decay 0.92)
   of the rank-1 anchor scores **0.874**, below the rank-2 base:
   best slot rank 3 without hop boost, rank 2 with it. It can
   never create a new top-1 — by design — so R@1 movement was
   never available from this fusion shape on two-gold queries.

Conclusion: the ~0 delta is a corpus/coverage/ceiling result,
not evidence that graph relations lack legal value, and not a
fusion-weight tuning problem. Tuning decay on eval would be
overfitting a ceiling-bound metric; parameters are tuned on
dev only (§3).

## 2. Expansion (`data/graph_sprint07/graph_sprint07.json`)

Edges **30 → 40** (verified **17 → 21**, candidate **13 → 19**,
treatment **0 → 0**). Carried Sprint06 edges unchanged in their
hash-frozen file. New edges come only from Gate0 register
excerpts already captured: verified only from official-primary
excerpts (G0-DOC-002/003/010); pending excerpts stay candidate.

New verified (4): 031 Reg s.49 proviso `part_of` s.49
(structural); 032 Reg s.17(1)↔s.17(1A) same-section sibling
(structural); 033 Commercial Courts Schedule para 1↔para 2
same-schedule sibling (structural, commercial disputes only);
038 Act 48 of 2001 amends s.49 proviso (amendment, refines 003,
w.e.f. 24-9-2001). Structural edges record arrangement visible
in the excerpt; they assert no treatment and no proposition
beyond the excerpt.

New candidate (6): 034 BSA s.170(2) saving sibling of s.170(1);
035 Limitation s.5 Explanation `part_of` s.5; 036 Copyright
s.52(1)(q)(i)↔(ii); 037 s.52(1)(q)(ii)↔(r) (conditions not in
excerpt, no reuse conclusion); 039 Punjab Courts Act 1928
notification → Art.227 hierarchy (historical); 040 1928
notification temporal-validity-unknown (no supersession
asserted).

Retrieval pairs: verified **3 → 6** (001, 017, 023, 031, 032,
033), endpoints **4 → 7 of 22** docs; candidate pairs 2 → 6
(sensitivity only). Gold-pair coverage after expansion: eval
multi-hop verified **5 → 7/18** (candidate-only 11, no-edge 0);
conflicting verified **0 → 4/11** (candidate-only 7, no-edge
0). Most coverage gain is still candidate-only — official-text
capture of the pending excerpts (BSA s.170, Limitation s.5,
Copyright s.52, CPC s.148A) is what would convert it, not more
edge authoring.

**Destination documents added: 0, deliberately.** No destination
provision has verbatim text in the register (see
`destination_documents_needed` in the graph file: SRA Ch.II,
IEA s.65B, Art.141/227, RBD s.13(3)/(3A), CPC ss.26/35 +
Order VI Rule 15A + Order XXI, BNSS s.14(1), current Punjab
Courts Act). Sprint04 authored summary text for Art.141/227/
RBD was **not** reused as authentic corpus text — that would
break the Sprint06 exact-substring authenticity rule. Lawful
route per destination is recorded in the graph file (manual
official capture within terms; India Code automated fetch not
permitted; Gate0 counsel/terms first).

## 3. Measurement protocol (`lexagent/graph_sprint07.py`)

Wrapper only; `legal_graph.py` and Sprint06 files untouched.
Stdlib-only diagnosis; dense stack imported lazily only for the
full measurement (genuine e5-small via Sprint06 helpers,
offline).

- **Tune on dev 36 only**: grid decay_scale ∈ {0.85, 0.92, 1.0,
  1.05} × hop_boost ∈ {true, false}; predeclared rule maximises
  mean(nDCG@10, MRR) on dev answerable (R@1 cannot discriminate
  graph orderings under the two-gold ceiling); tie-break toward
  the Sprint06 configuration. Caveat: dev has only 3 multi-hop
  queries, 1 with a verified gold-pair edge — the chosen
  parameters will be weakly determined and must be reported as
  such.
- **Measure eval 156 once** with the dev-chosen parameters:
  Hybrid vs Hybrid+Graph (verified pairs only) plus a labelled
  candidate-included sensitivity row; R@1/R@5/R@10/MRR/nDCG@10
  overall and by category, deltas reported honestly even if ~0.
  Expected shape (prediction, not a result): R@1/R@5/R@10 delta
  at or near 0 given ceilings; any movement concentrated in
  multi-hop/conflicting nDCG@10.

```
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m lexagent.graph_sprint07 --diagnose   # stdlib only
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m lexagent.graph_sprint07 --measure    # dev-tune + 1 eval run
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/pytest tests/test_graph_sprint07.py -q
```

## 4. Files (Lane D owned only)

- `lexagent/graph_sprint07.py` — diagnosis, expansion, dev
  tuning, single-measurement runner.
- `data/graph_sprint07/graph_sprint07.json` — counts, pairs,
  destination-doc register, 10 new edges.
- `data/graph_sprint07/diagnosis_sprint07.json` — read-derived
  diagnosis snapshot (wrapper recomputes).
- `docs/GRAPHRAG-DELTA-SPRINT07.md` — this report.
- `tests/test_graph_sprint07.py` — 9 tests (counts, status
  discipline, pair endpoints, hop/decay arithmetic, dev-only
  tuning shape, two-gold ceiling, diagnosis counts).
  **Not run** — execution blocked as above; no pass claimed.

## Blockers / next

Owner go-ahead to execute repository code (then run tests +
`--measure` and record the honest delta); verbatim official
capture for destination docs and pending excerpts (manual,
within terms, Gate0 counsel first) — without it verified
coverage stays capped; human blind validation 0/156; corpus
must grow beyond 22 anchors before R@5/R@10 mean anything.
Gate 0 OPEN, Level A 0, `publication_allowed=false` throughout.
No commit/push.

## 5. Measured result (coordinator run, 2027-01-02)

Execution completed under Babbu's Sprint 07 authorization.
`--diagnose` exit 0; `--measure` exit 0; results in
`data/graph_sprint07/results_sprint07.json`. Dev-chosen params
(decay_scale 0.85, hop_boost true) from dev 36 only; authentic
eval 156 measured once.

| Path | R@1 | R@5 | R@10 | MRR | nDCG@10 |
|---|---:|---:|---:|---:|---:|
| Hybrid | 0.8182 | 0.9811 | 0.9848 | 0.9553 | 0.9574 |
| Hybrid+Graph verified | 0.8182 | 0.9811 | 0.9848 | 0.9555 | 0.9591 |
| Hybrid+Graph candidate sensitivity | 0.8182 | 0.9811 | 0.9848 | 0.9554 | 0.9593 |

Delta verified vs Hybrid: R@1/R@5/R@10 **0.0**, MRR **+0.0002**,
nDCG@10 **+0.0017** (multi-hop nDCG 0.9748→0.9875). Prediction
confirmed: recall delta negligible due to ceilings/destination-doc
absence; small ranking-quality gain only. Human validation 0/156.
