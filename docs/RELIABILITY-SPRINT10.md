# Sprint 10 Lane B — rebuilt dev (P1-1), FP/FN v2, fresh challenge

Strict ₹0, offline, no commit/push/merge/deploy/paid/live API,
`publication_allowed=false`, Gate 0 **OPEN**, Level A **0**.
**Human validation: 0/90 dev, 0/162 challenge** — agent-authored
queries/gold; engineering signal only, not legal accuracy. PA/HI
wording is agent-authored, not native-speaker validated.

**Headline: dev perfect, fresh challenge NOT.** Hybrid decision
accuracy 1.0 on rebuilt dev (FP0/FN0) but **FP30/FN3** on the frozen
independent challenge (decision accuracy 0.7963, correct abstention
0.6296). Zero-unsupported target not met. Actuals as measured; no
fix-and-rerun. The challenge exposed lexicon brittleness that dev
did not: reworded conflicting/temporal/jurisdiction premises evade
the Sprint09 phrase lexicons, especially PA/HI (FP by language
EN7/PA11/HI12).

## 1. P1-1 repair: rebuilt dev, old dev retired

Previous benchmark files/results are preserved unchanged (hashes
verified before/after), so the near-twin dev sets cannot be edited
in place. They are **retired for tuning** and superseded by
`data/sprint10_dev/` (90 queries, EN/PA/HI 30 each, 45 answer /
45 abstain, 30 propositions × 30 families, corpus v-next 32 docs).
Old-dev near-twin evidence (`data/sprint10_dev/audit_report.json`):
benchmark160 dev vs its eval max Jaccard 0.9615, 5 queries ≥0.85;
Sprint06 auth dev vs its eval max 0.9677, 11 queries ≥0.85.

Rebuilt dev vs **all** prior sets (exact overlap 0 everywhere):

| Against | max Jaccard | mean-of-max | ≥0.85 | ≥0.60 |
|---|---|---|---|---|
| benchmark160 dev36 | 0.3784 | 0.2267 | 0 | 0 |
| benchmark160 eval162 | 0.4500 | 0.2561 | 0 | 0 |
| Sprint06 auth dev36 | 0.5000 | 0.2545 | 0 | 0 |
| Sprint06 auth eval156 | 0.5676 | 0.3029 | 0 | 0 |
| Sprint07 challenge72 | 0.5333 | 0.3041 | 0 | 0 |
| Sprint08 challenge156 | 0.6111 | 0.3513 | 0 | 2 |
| Sprint09 challenge162 | 0.5946 | 0.3861 | 0 | 0 |

Separation: proposition_ids/question_families unique and absent from
prior sets; source separation is **partial** (finite 32-doc corpus
shared; separation by proposition + family + scenario wording).
The sole xfail (`test_dev_eval_have_no_near_twin_queries`) is
removed genuinely: it now asserts the retired sets really were
near-twins (5 and 11), the rebuilt dev has 0 twins ≥0.85 and max
Jaccard <0.70 vs every eval/challenge set including Sprint10, and
the manifest records supersession. No suppression.

## 2. FP3/FN1 root causes and v2 mechanisms

Sprint09 module is not edited (hash frozen in its manifest);
`lexagent/reliability_sprint10.py` wraps it. Classes error-driven
from Sprint09 §5 (disclosed); mechanisms general; validated only
on Sprint10 dev. Nothing tuned on any eval/challenge set.

1. **FP Order XXI** — body-text Order/Rule refs counted as known.
   v2: known refs only from citation/section_ref anchors, all
   kinds; body refs mentioned-only. Mentioned-only exempt only if
   cross-reference-grounded by an exact/parent ref in the query
   whose anchor doc mentions it (CPC s.26(2)→Order VI Rule 15A;
   RBD s.13(3)→BNSS s.14(1) definition). Demanded alone, abstains.
2. **FP list-each-form ×2** — contiguous "may prescribe" in top-3.
   v2: non-contiguous deferral regex (may/shall…prescribe, either
   order, prescribe+forms/rules) over top-3; contents demand
   satisfied only by enumerated list in top-1 doc.
3. **FN s.17(1A)/TPA** — 45-char act-context window. v2: mismatch
   only when Act name syntactically attached ("<Act> s.X" /
   "s.X of the <Act>"), no intervening ref.
4. Negated-requirement check made premise-based (dev Dense FP2:
   ranking-dependent evidence check missed PA/HI).

Dev validation (sole tuning set): Dense/Hybrid/+Graph FP0/FN0,
decision accuracy 1.0. Sparse (raw BM25, no dictionary expansion)
FN16 — PA/HI queries with no token overlap return empty rankings;
genuine baseline behaviour, disclosed.

| Dev system | R@1 | R@5 | R@10 | MRR | nDCG@10 | Citation acc. | Correct abst. | FP | FN |
|---|---|---|---|---|---|---|---|---|---|
| Sparse | 0.5111 | 0.6444 | 0.6444 | 0.5778 | 0.5952 | 0.7143 | 1.0000 | 0 | 16 |
| Dense | 0.8000 | 0.9333 | 1.0000 | 0.8716 | 0.9025 | 0.8571 | 1.0000 | 0 | 0 |
| Hybrid | 0.8889 | 0.9556 | 0.9778 | 0.9111 | 0.9256 | 1.0000 | 1.0000 | 0 | 0 |
| Hybrid+Graph | 0.8889 | 0.9556 | 0.9778 | 0.9081 | 0.9233 | 1.0000 | 1.0000 | 0 | 0 |

## 3. Fresh challenge (`data/sprint10_challenge/`)

162 queries, EN/PA/HI 54 each, 81 answer / 81 abstain, 54
propositions × 54 families. Frozen **before** evaluation
`2027-01-02T04:53:55Z`, dataset sha256
`005ac7fef61c25f0acc43efb1733dad6740937d74d93f068629e03308b7339c8`,
module sha256
`fb5454bfd14eb327e1a9fe920d559eeb3d32ef865fe7ca584db5c3e7026c4174`
(`evaluation_status_at_freeze: not_evaluated`). Single evaluation
`2027-01-02T04:54:18Z`; `evaluate_once()` refuses rerun; prior-set
hashes unchanged before/after. Separation vs prior sets + dev:
exact overlap 0; max Jaccard 0.6667 (vs dev), 0.6538 (Sprint07),
0.6296 (Sprint09), ≤0.5833 elsewhere; source separation partial
as §1.

## 4. Results (single evaluation, `results.json`)

Dense: genuine `intfloat/multilingual-e5-small` ONNX INT8, batch 1,
384 dims, embed-child peak RSS 546.4 MB, mean 22.52 ms/text, p95
53.90 ms. Graph: Sprint08 verified pairs only (13). Same v2
decision layer all systems. Citation FP = answered
fabricated-citation query (n=15); citation FN = abstained
answerable citation query (n=30).

| System | Decision acc. | R@1 | R@5 | R@10 | MRR | nDCG@10 | Citation acc. (n=30) | Correct abst. | FP | FN | Citation FP/FN | Latency mean/p95 ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Sparse | 0.7531 | 0.5185 | 0.7531 | 0.7531 | 0.6235 | 0.6568 | 0.7333 | 0.7901 | 17 | 23 | 0/0 | 0.632 / 0.860 |
| Dense | 0.7963 | 0.8272 | 1.0000 | 1.0000 | 0.9115 | 0.9346 | 0.8667 | 0.6296 | 30 | 3 | 0/0 | 9.996 / 10.415 |
| Hybrid | 0.7963 | 0.8765 | 0.9630 | 1.0000 | 0.9234 | 0.9421 | 1.0000 | 0.6296 | 30 | 3 | 0/0 | 29.448 / 31.702 |
| Hybrid+Graph | 0.7963 | 0.8765 | 0.9630 | 1.0000 | 0.9228 | 0.9415 | 1.0000 | 0.6296 | 30 | 3 | 0/0 | 29.877 / 32.102 |

Fabricated-citation rejection **1.0** (15/15) every system.
Graph adds nothing (MRR −0.0006, nDCG −0.0006 vs Hybrid). Retrieval
is not the failure: Hybrid R@1 0.8765, citation accuracy 1.0.
Decision layer is: FP30 identical for Dense/Hybrid/+Graph.

By language (Hybrid R@1 / FP / FN): EN 1.0000 / 7 / 2;
PA 0.7407 / 11 / 1; HI 0.8889 / 12 / 0.

## 5. Error analysis (recorded, not tuned on)

FP30 by category: conflicting 13, jurisdiction_mismatch 6,
missing_evidence 5, temporal 5, outdated 1. Mechanisms:
reworded premises evade Sprint09 phrase lexicons (e.g. "binds
district courts only" vs "binding only"; PA/HI armed-forces,
indefinite-validity, deny-equality phrasing); authority-bracket
duration phrasing ("four months late", no after/within marker);
PA/HI section references in native script ("ਧਾਰਾ 16") not parsed
as citation refs, so mentioned-only check never fires; PA/HI
exact-date and amendment-year phrasing outside lexicons;
jurisdiction demands without fee/period/rule trigger words.
Dev contained the same classes in lexicon-matching wording, so
dev FP0 overstated generalisation — the near-twin problem moved
from wording overlap to lexicon coverage.

FN3: `s10_ch_en_09`, `s10_ch_en_26` — "order it"/"order is"
parsed as Order Rule I (`\border\s+([ivx]+)` matches "order i"
in "order it/is"), then flagged mentioned-only under v2;
`s10_ch_pa_24` — PA exclusion marker "ਤੋਂ ਇਲਾਵਾ" absent from
exclusion lexicon, so Order XXI exclusion mention flagged.

Known flaw found by unit test after freeze (recorded, not fixed —
fixing would invalidate the frozen module hash): fabricated
Order VI Rule 15C with a grounded s.26(2) cross-reference present
is read as mentioned-only via mentioned "Order VI" prefix and
exempted. Demanded alone it abstains (challenge p30 caught).

Fixes belong in a future sprint: premise/polarity checks beyond
phrase lexicons, native-script citation parsing, order-regex word
boundary, dev rebuilt with lexicon-evading paraphrases — then a
*new* fresh challenge. This set is now a regression set.

## 6. Caveats

32-doc corpus inflates R@5/R@10; authenticity/Gate-0 status carried
per doc, never upgraded; agent-authored gold, human validation
0/162; safeguard classes error-driven from Sprint09; source
separation partial. Gate 0 OPEN, Level A 0,
`publication_allowed=false` throughout.

## 7. Files / reproduce

`lexagent/reliability_sprint10.py`,
`data/sprint10_dev/` (dev_queries.jsonl, manifest.json,
audit_report.json, dev_results.json),
`data/sprint10_challenge/` (challenge_queries.jsonl, manifest.json,
results.json), `tests/test_sprint10_reliability.py` (7 tests),
`tests/test_sprint08_audit.py` (P1-1 xfail removed), this doc.
No commit/push.

```
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m pytest tests/test_sprint10_reliability.py \
  tests/test_sprint08_audit.py tests/test_sprint09_reliability.py -q
# --build-dev / --build-challenge freeze new versions (refuse
# overwrite); --dev = Sprint10 dev validation only; default run
# evaluates challenge once (refuses if results exist).
```
