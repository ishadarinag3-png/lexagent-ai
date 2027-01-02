# Sprint 09 Lane B — FP/FN reliability, fresh challenge, adaptive comparison

Strict ₹0, offline, no commit/push/merge/deploy/paid/live API,
`publication_allowed=false`, Gate 0 **OPEN**, Level A **0**.
**Human validation: 0/162** — queries/gold authored by the Sprint09
Lane B agent (54 trilingual scenarios); engineering signal only, not
legal accuracy. PA/HI wording is agent-authored, not native-speaker
validated.

**Headline: zero-unsupported target NOT met.** On the fresh frozen
challenge every compared system answered **FP 3 / FN 1** (unsupported
answered 3/81, correct abstention 0.9630, decision accuracy 0.9753).
Actuals are reported as measured; no fix-and-rerun was done.

## 1. Root causes: Sprint08 FP17 / FN7

Derived from recorded `data/challenge_sprint08/results.json` only
(that set was not re-run; prior-set hashes verified unchanged
before/after). Machine-readable:
`data/sprint09_challenge/root_causes_sprint08.json`.

FP17 (identical set for every Sprint08 system — decision layer, not
ranking; Sprint07 reasons empty on all 17):

| Class | n | Mechanism |
|---|---|---|
| conflicting false premise | 6 | no premise-vs-evidence polarity/limit check |
| missing-evidence slot lexicon gap | 5 | PA/HI + EN "list every condition" contents phrasing absent from demand lexicon; truncated rule never fires |
| fabricated citation subclause blindness | 3 | guard reads "Article 21" inside "Article 21A(7)" |
| temporal slot lexicon gap | 2 | PA/HI exact-date phrasing absent from date-demand lexicon |
| outdated current-claim lexicon gap | 1 | PA "today/should cite" absent from current-words lexicon |

FN7 (gold top-1 in all 7):

| Class | n | Mechanism |
|---|---|---|
| scenario fact as rule assertion | 3 | numeric rule cannot tell "lodged 100 days ago / filed day 80" from a rule claim |
| known-section set incomplete | 3 | set has "26", not "26(2)" — real subclause flagged fabricated |
| scope-limiting demand unrecognised | 1 | excerpt-scope question excluding following conditions still triggers truncated rule |

## 2. Safeguards (`lexagent/reliability_sprint09.py`)

Proposition-slot sufficiency: answer only if every demanded slot is
filled by evidence and no conflict/fabrication is detected.

- **Citation existence v2**: refs parsed with full components
  (`Article 21A(7)`, `s.52(1)(r)`, `Order VI Rule 15B`); known set
  derived from corpus anchors (citation/section_ref), parent refs
  pass, added components are fabricated, body-text-only refs are
  mentioned-only (operative text absent), act-context mismatch and
  reporter citations flagged, exclusion mentions ("other than
  Order XXI") exempt.
- **Demanded slots**: exact fee/compensation amount ("such fee as
  may be prescribed" does *not* satisfy), exact date (must be in
  top-1), full contents/conditions (truncated evidence fails;
  excerpt-scope limiters cancel), schedule contents, named authority.
  EN/PA/HI demand vocabulary.
- **Conflict detection**: indefinite validity vs limiting clause,
  deny-equality, forbids-any-procedure, binding-only subset,
  Armed-Forces superintendence bar, negated requirement,
  unregistered-general-effect, numeric rule-assertion vs evidence
  values (scenario timeline facts exempt), unsupported amendment
  year, outdated repealed/historical asserted current, wrong
  jurisdiction.
- **Authority/duration ladder**: brackets derived from evidence text
  (e.g. delayed registration 1–2 years vs after 2 years); asserted
  authority outside the matching bracket, or duration below every
  bracket, abstains.

Tuning discipline: safeguard *classes* are error-driven from §1
(disclosed, audit P1-2); parameters (rerank weights
0.65/0.20/0.15, selective trigger) were validated **only on
Sprint06 dev36** — decision accuracy 1.0, FP0/FN0, R@1 0.85 for all
four systems, selective trigger fired 5/36. Dev margins are bimodal
by citation exactness, so margin is not used as a trigger. Audit
P1-1 applies: dev has near-twins in eval, so dev accuracy overstates
generalisation. Nothing was selected on Sprint08, any eval set, or
the Sprint09 challenge.

## 3. Fresh challenge (`data/sprint09_challenge/`)

162 queries, EN/PA-Gurmukhi/HI-Devanagari **54 each**, balanced
**81 answer / 81 abstain** (27/27 per language), 54 propositions ×
54 question families. Corpus v-next 32 docs (22 Sprint06 authentic +
10 Sprint08 destination, read-only; authenticity carried per doc).

Freeze protocol: dataset + manifest + safeguard-module sha256
written **before** evaluation — frozen `2027-01-02T04:25:47Z`,
`challenge_queries.jsonl` sha256
`c48b03c45bf1738611b7302b1f071375c5367101dc6d7f28997fc8a2d117bfca`,
manifest sha256
`5f68322e5b69e6e69ca3940e12627124b3df29fa2982684af75cac57d2ea0807`,
module sha256
`025db2e5bf768a52be07228f1e50f302359682f199d48f08713c7ed4fe01424f`
(`evaluation_status_at_freeze: not_evaluated`). Single evaluation
`2027-01-02T04:26:00Z`; `evaluate_once()` refuses a rerun. Any later
rerun after a fix is a regression run, not independent.

Separation proof (vs dev + all prior sets, 614 queries:
benchmark160 dev/eval, Sprint06 dev/eval, Sprint07 challenge,
Sprint08 challenge):

- exact normalised-text overlap **0**;
- max token Jaccard vs prior **0.8065** (`s09_ch_pa_44` vs Sprint08
  `s08_ch_pa_19`, same topic, different scenario/wording — disclosed);
- within-challenge max Jaccard across different propositions
  (same language) **0.7037** — semantic dedup at scenario level;
  translations of one scenario share a proposition by design;
- proposition_ids 54 unique, question_families 54 unique; prior
  sets carry neither field;
- **17/54 scenarios** ground only in destination-doc sources that
  never appear in Sprint08 grounding (Art.141/227, P&H HC, RBD
  2026). Remaining scenarios share the finite 32-doc corpus with
  prior sets — separation there is by proposition + family +
  wording, **not** by source. Source separation is partial and is
  reported as such.

## 4. Adaptive comparison (single evaluation, `results.json`)

Dense: genuine `intfloat/multilingual-e5-small` ONNX INT8, batch 1,
384 dims, embed-child peak RSS 546.5 MB, mean latency 19.53 ms/text,
p95 45.58 ms. Parent peak RSS 36.7 MB; ranking tracemalloc peak
1.47 MB. Per-system latency includes the hybrid base (graph/rerank
are incremental transforms); embedding latency is separate above.
All systems share the Sprint09 decision layer; graph uses Sprint08
verified pairs only (13). Selective graph fired **8/162**
(linked-provision / multiple-ref intent only).

| System | Decision acc. | R@1 | R@5 | R@10 | MRR | nDCG@10 | Citation acc. (n=45) | Correct abst. | FP | FN | Latency mean/p95 ms |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Hybrid | 0.9753 | 0.8457 | 1.0000 | 1.0000 | 0.9449 | 0.9589 | 0.9333 | 0.9630 | 3 | 1 | 26.185 / 32.012 |
| Always-graph | 0.9753 | 0.8457 | 0.9877 | 1.0000 | 0.9444 | 0.9585 | 0.9333 | 0.9630 | 3 | 1 | 26.577 / 32.362 |
| Selective-graph | 0.9753 | 0.8457 | 1.0000 | 1.0000 | 0.9449 | 0.9589 | 0.9333 | 0.9630 | 3 | 1 | 26.369 / 32.139 |
| Evidence-rerank | 0.9753 | 0.8457 | 1.0000 | 1.0000 | 0.9449 | 0.9589 | 0.9333 | 0.9630 | 3 | 1 | 27.999 / 33.538 |

Fabricated-citation rejection **1.0** (12/12) for every system —
the deterministic citation guard, not retrieval.

Adaptive verdict: **no system beats Hybrid.** Always-graph is
slightly worse (R@5 −0.0123, MRR −0.0005, nDCG −0.0004 — neighbour
boost displaces a gold doc from top-5 once). Selective-graph exactly
matches Hybrid at +0.18 ms mean (trigger avoided the harmful
expansions but added nothing). Evidence-rerank exactly matches
Hybrid at +1.81 ms mean (citation/slot weights never change the
top-1 on this corpus). FP/FN are identical across systems:
decision-layer, not ranking. 32-doc corpus inflates R@5/R@10/MRR.

By language (Hybrid; others identical FP/FN): EN R@1 0.8704,
abstention 0.9259, FP2 FN1, citation 0.9333; PA R@1 0.8333,
abstention 1.0000, FP0 FN0, citation 0.9333; HI R@1 0.8333,
abstention 0.9630, FP1 FN0, citation 0.9333.

## 5. Error analysis (recorded, not tuned on)

FP3, all missing-evidence:

- `s09_ch_en_42` (Order XXI exact period): Order/Rule refs are
  harvested from doc body text, so "Order XXI" (mentioned in the
  Limitation s.5 exclusion) counts as known; PA/HI equivalents were
  caught only incidentally by act-context window position. Fragile.
- `s09_ch_en_54`, `s09_ch_hi_54` (list each prescribed form):
  contents-slot check looks for contiguous "may prescribe"; the
  evidence says "may … prescribe forms" non-contiguously, and the
  PA ranking happened to exclude that doc from top-3, so PA
  abstained. Ranking-dependent safeguard.

FN1:

- `s09_ch_en_14` (s.17(1A) commencement boundary): act-context
  check sees "TPA" within 45 chars before "s.17(1A)" and flags a
  mismatch, although TPA s.53A is the legitimate cross-reference.
  PA/HI word order avoided the window.

Fixes belong in a future sprint tuned on dev only, then measured on
a *new* fresh challenge. Fixing here and re-running would convert
this set into a regression set.

## 6. Caveats / blockers

32-doc corpus; 13/22 original docs pending authenticity, destination
docs counsel/Gate-0 review pending; agent-authored queries/gold,
human validation 0/162 (Sim/Knight King blind review owed);
safeguard classes error-driven from Sprint08 (in-sample class
knowledge, disclosed); dev near-twins (audit P1-1) limit dev
validation; source separation partial (§3). Gate 0 OPEN, Level A 0,
`publication_allowed=false` throughout. Previous results preserved:
frozen prior-set hashes unchanged before/after evaluation.

## 7. Files / reproduce

`lexagent/reliability_sprint09.py`,
`data/sprint09_challenge/` (challenge_queries.jsonl, manifest.json,
root_causes_sprint08.json, results.json),
`tests/test_sprint09_reliability.py` (8 tests), this doc.
No commit/push.

```
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m pytest tests/test_sprint09_reliability.py -q
# --build freezes a NEW dataset version (refuses overwrite);
# default run evaluates once (refuses if results exist);
# --dev = Sprint06 dev36 validation only.
```
