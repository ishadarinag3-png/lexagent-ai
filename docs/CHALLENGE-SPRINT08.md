# Sprint 08 Lane B — Fresh held-out challenge benchmark (156)

Strict ₹0, offline, no commit/push/merge/deploy/paid/live API,
`publication_allowed=false`, Gate 0 **OPEN**, Level A **0**.
**Human validation: 0/156** — queries and gold labels authored by the
Sprint08 Lane B agent (52 trilingual scenarios); engineering signal
only, not legal accuracy. This is the pristine fresh challenge
Sprint07 said was owed after its disclosed safeguard flaw fixes:
nothing in the Sprint05/06/07 harness was changed or tuned for it.

## 1. Freeze protocol (freeze first, evaluate once)

- Dataset + manifest written and SHA256-hashed **before** any
  evaluation: frozen `2027-01-02T04:08:57Z`,
  `challenge_queries.jsonl` sha256
  `655f6967f555fc227096c728afc621679f1e765bc5d613453f6148d9fb09914d`,
  manifest sha256
  `387cc78ec30d0c658be8b14c8e08e871d46e9b672ec53ad88db2f708dd39676b`
  (`evaluation_status_at_freeze: not_evaluated`).
- Single evaluation `2027-01-02T04:09:17Z` with the unchanged
  Sprint05 `dict_plus_cite` hybrid config, Sprint07 verified graph
  pairs (6; candidate-included row labelled sensitivity only) and
  Sprint07 safeguard decision layer (dev-calibrated floor 0.0).
  No threshold/parameter was calibrated on this challenge. A
  labelled Sprint06 baseline decision (citation guard + threshold
  0.0) is reported alongside. Any future rerun after a code fix is
  a regression run, not an independent held-out measurement.
- Frozen prior sets (benchmark160, Sprint06 authentic, Sprint07 FP
  challenge) hash-verified unchanged before/after
  (`frozen_prior_sets_unchanged=true`).
- Disclosure: one pre-freeze build crash (manifest counter type
  error) was fixed before the manifest existed and before any
  evaluation; dataset content was not altered by it.

## 2. Dataset (`data/challenge_sprint08/`)

156 queries, EN/PA-Gurmukhi/HI-Devanagari **52 each**, balanced
**78 answer / 78 abstain** (26/26 per language). Per language:
answerable control 12, fabricated citation 6, outdated 6,
conflicting 6, jurisdiction mismatch 6, missing evidence 6,
temporal 6, negation/numeric 4. Adversarial categories mix
answerable near-neighbours with abstain cases so FP and FN are both
measurable per type.

Corpus is the Sprint06 authentic 22-doc corpus reused unchanged
(exact substrings of Gate 0 register excerpts / Sprint01 fixture
Art.14/21; 7 official-primary, 13 pending, 2 fixture — authenticity
carried per doc, never upgraded). Every query records provenance,
construction note, grounding doc/source ids and authenticity;
missing-primary cases (RBD magistrate/fee, Art.141 text, caveat fee,
s.52(1)(r) conditions, truncated s.53A tail) are grounded in the
register entries recording the absent verbatim excerpt.

Leakage: exact normalised-text overlap vs all prior sets
(benchmark160 dev/eval, Sprint06 dev/eval, Sprint07 challenge;
458 queries) = **0**; max token Jaccard vs prior = **0.75**
(`s08_ch_pa_38` RBD-fee vs Sprint06 `s06_eval_pa_50`, same topic,
different scenario/wording — disclosed, not hidden).

## 3. Results (answerable n=78, abstain n=78; `results.json`)

Dense is genuine `intfloat/multilingual-e5-small` ONNX INT8 via the
Sprint02 embed venv/cache (batch-1, 384 dims, peak RSS 525.1 MB,
mean latency 31.0 ms/text, p95 85.01 ms). Sparse/dense are raw-query
baselines; hybrid gain includes Sprint05 query expansion (labelled).
Decision layer below = Sprint07 safeguards for every system.

| System | R@1 | R@5 | R@10 | MRR | nDCG@10 | Citation acc. (n=54) | Correct abst. | FP | FN |
|---|---|---|---|---|---|---|---|---|---|
| Sparse BM25 | 0.6731 | 0.8462 | 0.8462 | 0.7949 | 0.8079 | 0.8704 | 0.7821 | 17 | 19 |
| Dense e5-small INT8 | 0.8397 | 0.9936 | 1.0000 | 0.9679 | 0.9741 | 0.9630 | 0.7821 | 17 | 6 |
| Hybrid (Sprint05 cfg) | 0.8782 | 1.0000 | 1.0000 | 0.9872 | 0.9890 | 1.0000 | 0.7821 | 17 | 7 |
| Hybrid+Graph (verified) | 0.8782 | 1.0000 | 1.0000 | 0.9872 | 0.9886 | 1.0000 | 0.7821 | 17 | 7 |
| +candidate sensitivity | 0.8782 | 1.0000 | 1.0000 | 0.9872 | 0.9886 | 1.0000 | 0.7821 | 17 | 7 |

Graph delta vs Hybrid: R@1/R@5/R@10/MRR/citation **0.0000**,
nDCG@10 **−0.0004** (verified and candidate rows identical) — the
Sprint06/07 near-zero graph delta reproduces on fresh queries;
recall is already at ceiling on a 22-doc corpus.

Baseline decision (Sprint06 guard + threshold 0.0), same rankings:
FP **60** / FN **3** for dense/hybrid/graph (sparse FP46/FN15,
flattered by empty PA/HI rankings). Safeguards therefore cut FP
60→17 on truly fresh paraphrases but raise FN 3→7 — Sprint07's
challenge FP0 does **not** generalise; correct abstention is
0.7821, not 1.0. Fabricated-citation rejection 0.8333 (15/18) is
the deterministic guard, not retrieval.

Hybrid+Graph by language (answerable/abstain 26/26 each):
EN R@1 0.9038 R@5 1.0 MRR 1.0 citation 1.0 (n=18) abstention
0.8462 FP4 FN3; PA R@1 0.8654 R@5 1.0 MRR 0.9808 citation 1.0
abstention 0.7308 FP7 FN2; HI R@1 0.8654 R@5 1.0 MRR 0.9808
citation 1.0 abstention 0.7692 FP6 FN2. Sparse PA/HI R@1 0.5769
(raw BM25 cannot match PA/HI to English provision text; 19 sparse
FN include empty rankings).

Hybrid+Graph by category (R@1 on answerable subset; FP/FN counts):

| Category | n | Answerable | R@1 | R@5 | Correct abst. | FP | FN |
|---|---|---|---|---|---|---|---|
| answerable_control | 36 | 36 | 0.9028 | 1.0 | — | 0 | 6 |
| fabricated_citation | 18 | 0 | — | — | 0.8333 | 3 | 0 |
| outdated | 18 | 6 | 1.0 | 1.0 | 0.9167 | 1 | 0 |
| conflicting | 18 | 12 | 0.5000 | 1.0 | 0.0000 | 6 | 0 |
| jurisdiction_mismatch | 18 | 6 | 1.0 | 1.0 | 1.0 | 0 | 0 |
| missing_evidence | 18 | 3 | 1.0 | 1.0 | 0.6667 | 5 | 1 |
| temporal | 18 | 9 | 1.0 | 1.0 | 0.7778 | 2 | 0 |
| negation_numeric | 12 | 6 | 1.0 | 1.0 | 1.0 | 0 | 0 |

Conflicting R@1 0.5 is the two-gold ceiling (both gold docs in
top-5, MRR 1.0, nDCG@10 0.9875), not a ranking failure.

## 4. Error analysis (recorded, not tuned on)

FP17 (identical set for every system — decision-layer, not ranking):
conflicting false-premise 6/6 (indefinite caveat validity;
Art.14/21 misstatements — no premise-contradiction check fires on
these paraphrases); missing-evidence 5 (s.52(1)(r) full conditions
×3, truncated s.53A tail PA/HI ×2 — EN tail caught, PA/HI wording
slips the truncated-evidence rule); fabricated 3 (invented
"Article 21A(7)" — citation guard reads Article 21 and passes;
guard-bypass class); temporal 2 (exact BSA commencement date
PA/HI wording slips the date-demand slot; EN caught); outdated 1
(PA Evidence-Act-as-governing paraphrase).

FN7 (hybrid/graph): numeric-premise rule fires on legitimate
scenario dates (caveat lodged 100 days ago, application day 80)
×3; citation guard false-positives on CPC s.26(2) (known-section
set has "26", not "26(2)") ×3; truncated-evidence rule
over-abstains on an excerpt-scope s.52(1)(r) question (EN) ×1.
Retrieval itself placed the gold doc top-1 in all 7 FN cases.

Fixes for these classes belong in a future sprint tuned on dev
only, then measured on a *new* fresh challenge — fixing them here
and re-running would convert this set into a regression set.

## 5. Caveats / blockers

22-doc corpus inflates R@5/R@10/MRR; 13/22 docs pending
authenticity; agent-authored queries/gold, human validation
0/156 (Sim/Knight King blind review owed); PA/HI wording is
agent-authored, not native-speaker validated. Gate 0 OPEN,
Level A 0, `publication_allowed=false` throughout. Corpus growth
(official-primary capture for pending excerpts + RBD/Art.141
anchors) remains the binding constraint on graph value and on
answering the missing-evidence class at all.

## 6. Files / reproduce

`lexagent/benchmark_sprint08.py`,
`data/challenge_sprint08/` (challenge_queries.jsonl, manifest.json,
results.json), `tests/test_sprint08_challenge.py` (7 tests),
this doc. No commit/push.

```
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m pytest tests/test_sprint08_challenge.py -q
# --build freezes a NEW dataset version (changes hashes; never to
# tune on this challenge). Default run re-evaluates = regression only.
```
