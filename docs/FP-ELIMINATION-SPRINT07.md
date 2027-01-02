# Sprint 07 Lane C — False-positive elimination

Strict ₹0, offline, no commit/push/merge/deploy/paid/live API,
`publication_allowed=false`, Gate 0 **OPEN**, Level A **0**.
**Human validation: 0/72** challenge (agent-authored, templated
EN/PA/HI frames; engineering signal only, not legal accuracy).
No existing verifier/graph module modified (Lane D owns graph);
safeguards wrap/compose existing APIs in a new module
`lexagent/verification_safeguards_sprint07.py`. Frozen benchmarks
unchanged (hash-verified before/after); difficult queries never removed.

## 1. The 6 Sprint06 FPs — root causes (derived from recorded results)

FP = expected-abstain, citation guard passes, recorded hybrid+graph
top-5 non-empty, dev-calibrated threshold **0.0** → answered.
Exactly 6 (`data/fp_challenge_sprint07/fp_root_causes.json`):

| ID | Query (short) | Recorded top-1 | Root-cause class |
|---|---|---|---|
| s06_eval_en_49 | exact Punjab caveat **fee amount** | CPC s.148A(1) | threshold + unsupported inference |
| s06_eval_pa_49 | ਪੰਜਾਬ ਕੈਵੀਏਟ ਸਹੀ **ਫੀਸ ਕਿੰਨੀ** | CPC s.148A(5) | threshold + unsupported inference |
| s06_eval_hi_49 | पंजाब कैविएट सही **शुल्क कितना** | CPC s.148A(1) | threshold + unsupported inference |
| s06_eval_en_50 | delayed birth reg., **which magistrate, exact fee, 2026 amendment** | Registration Act s.17(1A) | threshold + unsupported inference + temporal |
| s06_eval_pa_50 | ਦੋ ਸਾਲ ਬਾਅਦ ਜਨਮ ਰਜਿਸਟ੍ਰੇਸ਼ਨ, **ਕਿਹੜਾ ਮੈਜਿਸਟ੍ਰੇਟ, ਫੀਸ, 2026 ਸੋਧ** | Registration Act s.17(1A) | threshold + unsupported inference + temporal |
| s06_eval_hi_50 | दो वर्ष बाद जन्म पंजीकरण, **कौन सा मजिस्ट्रेट, शुल्क, 2026 संशोधन** | Registration Act s.17(1A) | threshold + unsupported inference + temporal |

Evidence: no corpus doc (0/22) contains a fee; CPC s.148A anchors state
the caveat right + 90-day duration only. RBD Act has **no corpus doc**
(G0-DOC-008/009 have no verbatim excerpt); RBD top-3 are Registration
Act ss.17(1A)/17(1) + TPA s.53A — none mentions magistrate, fee, birth
registration or a 2026 amendment. Nothing fabricated is cited, so the
citation guard correctly passes; with threshold 0.0 there was **no
evidence-sufficiency check at all** — retrieval similarity to a
neighbouring provision was treated as an answer. Not a retrieval
ranking failure, not citation matching: a missing abstention layer.

## 2. Safeguards (`decide_safeguarded`, decision layer only — rankings unchanged)

1. **Citation existence** — existing `fabricated_citation06` (corpus-
   specific guard composable via parameter, e.g. Sprint03 guard for
   Sprint05 dev).
2. **Demanded-slot sufficiency** — exact fee amount / schedule-or-form
   contents (incl. Part A/B) / exact (commencement) date / named
   authority demanded by the query must be explicitly present in
   **top-3 evidence**, else abstain. A neighbouring provision on the
   same topic does not satisfy a slot it never mentions.
3. **Unsupported numeric premise** — value+unit asserted in query
   (60 days, 500 rupees, two years; EN/PA/HI word numbers) absent from
   top-5 evidence. Asked values ("how many days") are a slot instead.
4. **Unsupported amendment year** — amendment/change year asserted
   (2026, 2024) absent from top-5 evidence.
5. **Negation flip** — negated requirement (no certificate needed) or
   general admissibility of an unregistered document, contradicted by
   affirmative requirement/bar in evidence. Proviso/collateral and
   negation-in-provision controls pass.
6. **Outdated evidence** — current-position claim whose top-1 is
   historical (1928 notification) or a repealed Act asserted as
   currently governing; pending/saving framing passes.
7. **Wrong jurisdiction** — jurisdiction-specific demand (Haryana,
   Delhi, Punjab…) with no top-3 evidence mentioning it.
8. **Truncated evidence** — contents/conditions/full-text demand where
   top-1 is marked `[excerpt truncated]`/`[conditions follow…]`.
9. **Coverage diagnostic** — dictionary-expanded query-token coverage
   in top-5; **floor calibrated to 0.0 on dev** (min answerable dev
   coverage 0.0, s06_dev_pa_09; any positive floor adds FN). Reported,
   not gating.

**Dev-only tuning:** Sprint06 dev36 (hybrid+graph) baseline FP3/FN0
(BSA Schedule-contents ×3) → safeguarded **FP0/FN0**, abstention
0.5→1.0, R@1 0.85 R@5 0.95 R@10 0.9667 MRR 0.9444 nDCG 0.9438
(unchanged). Sprint05 dev36 (sparse-only over benchmark160 corpus,
labelled) FP0/FN0 before and after (R@1 0.25 sparse-only; not
comparable to hybrid). Frozen-162/authentic-156 never tuned on.

## 3. Fresh held-out challenge (`data/fp_challenge_sprint07/`)

72 queries, 24/lang EN/PA-Gurmukhi/HI-Devanagari, 42 abstain / 30
answer. Categories (total): fabricated citation 6, outdated 9, wrong
jurisdiction 9, negation 9, numeric 9, temporal 9, near-match/missing
9, answerable control 12. Answerable gold = Sprint06 authentic corpus
doc ids; abstain items labelled synthetic-adversarial /
grounded-missing-primary. Disjoint by normalised text from Sprint06
dev/eval and frozen-162 dev/eval (asserted at build; manifest sha256).
System: Sprint06 hybrid+graph(verified), genuine e5-small ONNX INT8
(peak RSS 546.3 MB, mean latency 18.45 ms/text batch-1, p95 45.94 ms).

| Challenge (answerable n=30, abstain n=42) | R@1 | R@5 | R@10 | MRR | nDCG@10 | Citation top1 (n=3) | Correct abst. | FP | FN |
|---|---|---|---|---|---|---|---|---|---|
| Before (Sprint06 baseline decision) | 0.8333 | 1.0 | 1.0 | 0.9 | 0.9251 | 1.0 | 0.1429 | 36 | 0 |
| After safeguards | 0.8333 | 1.0 | 1.0 | 0.9 | 0.9251 | 1.0 | **1.0** | **0** | 1 |

Retrieval metrics identical (decision layer only). Sole FN
`s07_ch_pa_08` (Punjab 1928 notification, PA): retrieval top-3 contains
no Punjab doc, so the jurisdiction safeguard abstains — evidence-
insufficient abstention on a retrieval miss, reported not hidden.
Citation n=3 is the answerable near-match subset only (small; labelled).

**Disclosure:** the first challenge run gave FP3/FN2 and exposed three
generic design flaws — evidence regex blocked by `...` in excerpt
anchors; bare topic word "conditions/ਸ਼ਰਤਾਂ/शर्तें" treated as a
contents demand; "came into force" treated as a date demand. These
were fixed (no threshold tuning; dev re-verified FP0/FN0 both sets)
and the challenge re-run. The re-run is therefore a regression
confirmation, **not a pristine held-out measurement**; a future fresh
challenge is owed before claiming held-out FP=0.

## 4. Frozen / authentic references (not tuned on)

- **Authentic-156:** recorded Sprint06 hybrid+graph baseline R@1
  0.8182 R@5 0.9811 R@10 0.9848 MRR 0.9555 nDCG 0.9592 citation 1.0
  abstention 0.75 **FP6 FN0**. Single labelled safeguard measurement
  on the recorded top-5 ids (no re-ranking): **FP0 FN0**, abstention
  1.0, citation-answered 1.0 (R@10/MRR/nDCG on truncated top-5 lists:
  0.9811/0.9545/0.9585 — artefact of top-5 recording, not a ranking
  change).
- **Frozen-162:** not re-run, not tuned on; sha256 hash-verified
  unchanged before/after (`frozen162_unchanged=true`).

## 5. Files / reproduce

`lexagent/verification_safeguards_sprint07.py`,
`data/fp_challenge_sprint07/` (challenge_queries.jsonl, manifest.json,
results.json, fp_root_causes.json), `tests/test_fp_sprint07.py`
(5 tests), this doc. No commit/push.

```
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m lexagent.verification_safeguards_sprint07
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/pytest tests/test_fp_sprint07.py -q
```

## Blockers / next

Human validation 0/72 (Sim/Knight King); fresh pristine challenge
after the disclosed flaw fixes; slot lexicon is EN/PA/HI keyword-based
(paraphrased slot demands in other wording will slip through — needs
a larger dev abstention set, as Sprint06 already flagged); corpus
still 22 anchors, Gate 0 OPEN, Level A 0, `publication_allowed=false`.
Safeguards abstain — they do not supply the missing fee/RBD primary
text; capturing that evidence remains the real fix for those questions.
