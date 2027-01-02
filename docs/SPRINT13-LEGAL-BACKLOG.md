# Sprint13 Lane D — Civil Pilot-500 Legal Backlog

Date: 2027-01-02 · Branch: `feat/advanced-legal-intelligence-research` @ `4ea6804`
(PR #55) · Boundaries: strict ₹0; no commit/push/merge/deploy/paid/live API;
`publication_allowed=false`; Gate 0 **OPEN**; Level A **0**; originals preserved
verbatim; draft corrections only, never applied; Civil website untouched.
India Code was **not** automated-fetched (restrictive terms: personal
non-commercial use; commercial/automated access needs written permission).
Official sources only (Gazette/state reproductions, SCI, P&H HC, Punjab Govt);
secondary section text rejected. **No Punjab fees invented or recorded.**

**Method (unchanged): anchor/provision match = maximum partially-supported.
`supported` requires proposition-level evidence + human review. 0 promoted.**

## 1. Counts — exact movement proposed (human review required)

Baseline is Sprint10 (`data/sprint10_legal/`). Sprint13 lane may create only
its four files, so the dataset is **not edited**; the movement below is the
adjudication proposal recorded in `lexagent/backlog_sprint13.py` (`MOVES`),
to be applied to a Sprint13 dataset only on owner instruction.

| Classification | Sprint10 | Sprint13 proposed | Δ |
|---|---:|---:|---:|
| supported | 14 | 14 | 0 |
| partially-supported | 317 | 318 | +1 |
| awaiting-human-review | 162 | 160 | −2 |
| contradicted | 2 | 2 | 0 |
| outdated | 5 | 6 | +1 |
| **Total** | **500** | **500** | 0 |

Moves (verbatim text read and matched anchor-for-anchor):

1. **P500-CH76-N030 awaiting → partially-supported.** Claim: official
   filing.ecourts.gov.in e-filing offers data entry, document upload, e-Sign,
   online court-fee payment and online video oath recording. Anchor:
   **S13-ECOURTS-EFILING30** — eFiling Services 3.0 User Manual (official
   district-court S3WAAS host, search-index excerpts labelled as such):
   objectives list upload pleadings / e-sign / record oath / online payments;
   §3.2.5 in-system video oath; §6.5 ePayments. Cap is partial: Punjab-district
   enablement of each feature is not yet confirmed on a primary source
   (draft qualification note below), proposition check + human review owed.
2. **P500-CH78-N001 awaiting → outdated.** Claim is a gap statement
   ("P&H HC Rules copying-agency rule/chapter/number: not located").
   Anchor: **S13-PHHC-ECOPYING** — official P&H HC e-copying portal:
   "Grant of copy is subject to Rules and Orders of High Court of Punjab and
   Haryana Volume V Chapter 5 Part A and B under the heading of Grant of
   Copies and Translation." A located gap statement becomes **outdated**,
   never supported (Sprint09 inventory precedent). District copying
   fees/timelines remain not located.

Additional anchor, classification unchanged (no promotion): **S13-KERALA-REG**
— Registration Act 1908, Kerala Registration Department official reproduction
(updated to Act 31 of 2013), ss.18/27/40/41/42–46 read directly. This closes
two Sprint10 blockers: s.18(e) clause text ("(e) wills" in the optional list)
and s.46 (court power to compel production of a deposited will; Book No.3
copy). Candidate already-partial claims gaining the anchor: P500-CH75-N015,
N064, -09, -12, N032, N053, N074. Caveats: central-Act text, Punjab
state-amendment check still owed; "no adverse inference from non-registration"
limb still needs SCI authority. Excerpt SHA-256 in the module is the hash of
the stored excerpt only, not document bytes.

## 2. Non-propositional taxonomy — proposal for Babbu (no deletion)

Benchmark-lane form-triage (`docs/master-advanced/LEGAL-EVIDENCE-BENCHMARK.md`
§1.1) found **~98 of 162 awaiting entries are not propositions**: gap/fee-form
statements 38 · specimen/template/checklist 24 · practice-guidance/inference
18 · MCQ/question 11 · heading/structural 7 · substantive residual 64.
No primary source can "support" a specimen, an MCQ stem, a heading, or a
statement that something was not located — which is why awaiting falls slowly.

`lexagent/backlog_sprint13.py` implements this as a deterministic per-entry
classifier (`classify_entries`) over all 500 entries, with these terminal
form classes (full definitions/routes in `TAXONOMY`):

| Form class | Terminal? | Verification route |
|---|---|---|
| substantive-proposition | No | Anchor → proposition check → human review |
| gap-statement-not-located-or-fee-form | Yes | Confirm search record; becomes outdated when located |
| specimen-template-checklist | Yes | Human drafting review; extract embedded propositions as new entries |
| practice-guidance-inference-labelled | Yes | Keep label visible; misleading-as-law check only |
| mcq-question-assessment | Yes | Verify the answer key as a substantive entry |
| heading-structural | Yes | None; retained for traceability |

**Denominator discipline (anti-gaming, non-negotiable):**

- The **original 500 denominator is the headline forever.** Nothing is
  deleted, removed or reclassified out of it; every entry keeps its Sprint10
  classification and human-review flag.
- A **substantive-claim denominator** (500 − non-propositional entries, and
  separately awaiting-substantive = 162 − awaiting-non-propositional) is
  reported **only alongside** the original, never instead of it, and only
  after Babbu approves the taxonomy.
- The quotable non-propositional count is the classifier's exact recount
  (`summarize()` output / test run), not the ~98 heuristic. The per-entry
  list is generated by `render_per_entry_markdown(classify_entries(claims))`
  and completeness-checked in `tests/test_sprint13_backlog.py` (500 rows,
  IDs/order/classifications identical to Sprint10). Pasting the generated
  500-row table into this doc is a one-command follow-up for whoever runs
  the tests; it is not hand-typed here, to avoid transcription error.
- Long law-asserting entries stay substantive even under a label/heading
  (classifier guard); borderline entries need Sim/Babbu spot-check before
  any terminal class is relied on.

**Decision asked of Babbu:** (A) approve taxonomy + dual-denominator
reporting as above; (B) approve taxonomy for internal triage only, single
500 denominator in all reporting; (C) reject — keep all 162 in awaiting.
Recommendation: **A**, because B hides real progress on the 64 substantive
awaiting claims and C guarantees the awaiting count can never honestly
reach zero. Under any option, human review remains owed on all 500 and
nothing becomes publishable.

## 3. Prioritised batch attempted — blocked honestly (no-move reasons)

Searched 2027-01-02 on official sources; secondary text rejected as evidence:

- **PLRA ss.35/36/44/45/158** (CH75-N025/N026/N049/N070 + limbs): Punjab NRI
  page title-only; Rural Development Acts index lists the Act, no section
  text captured. Route: P&H HC judgment quoting the section (s.34 closed
  that way in Sprint10) or Punjab Gazette/Revenue text.
- **CPA 2019 ss.34/38** (CH76-N026): no official section text located.
  Numbering flag (not asserted): secondary texts show s.34 = District,
  s.47 = State, s.38 = District procedure — check claim framing against
  Gazette text before any move/correction.
- **BNSS s.96** (CH77-N022, partial): MHA/NCRB heading only again.
  Route: eGazette Act 46/2023, manual per-document.
- **Rajnesh v Neha** (CH76-N047/N025): later SCI judgments citing
  (2021) 2 SCC 324 located; original official PDF still not located;
  reaffirmation dates in claim unverified.
- **BCI Rules sub-rules** (CH65-N076): no BCI-official PDF; India Code copy
  not opened. **ISA s.5**: secondary only; read with s.4 bar.
  **CH65-09**: secondary identity only, not asserted.
- **Punjab fees/forms/copying** (largest family): re-searched P&H HC/Punjab
  sources — only dated High-Court/Gram-Nyayalaya material and
  wrong-jurisdiction charts. **No figures recorded.** Settling document:
  Punjab Gazette Court-fees schedule as in force; Punjab Registration Dept
  fee table (Registration Act ss.78–79: State Govt fixes/publishes fees);
  failing web publication, written request/RTI (drafts exist, unsent —
  Babbu approval required before dispatch).

## 4. Draft corrections (draft-only, never auto-publish)

Total draft corrections: 15 (Sprint10) + **1 new** = **16**, plus 2 notes:

1. **New — P500-CH78-N001:** replace "not located" with the Vol. V Ch. 5
   Part A/B pinpoint above; district fees/timelines remain not located.
2. **Qualification note — P500-CH76-N030:** add "subject to enablement in
   the concerned Punjab district" until locally confirmed.
3. **Flag, not a correction — P500-CH76-N026:** CPA numbering check owed.

## 5. Remaining backlog

160 awaiting proposed (of which ~64 substantive on the benchmark heuristic —
the real evidence queue; the rest await Babbu's taxonomy decision, not more
searching); 318 partial all owe proposition-level verification + human review
(BSA-first batch is the highest-yield next step); contradicted 2 / outdated 6
stand; human review 0/500; Gate 0 OPEN; Level A 0; `publication_allowed=false`.

## Files (Lane D only)

- `lexagent/backlog_sprint13.py` — taxonomy classifier, denominators,
  sources/anchors, moves, draft corrections, blocked attempts.
- `tests/test_sprint13_backlog.py`
- `docs/SPRINT13-LEGAL-BACKLOG.md` (this file)
- `docs/SPRINT13-COORDINATION.md`

Tests (proxy-cleared):
`env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY .venv/bin/python -m pytest tests/test_sprint13_backlog.py -q`


## Per-entry classification (generated, coordinator run)

Summary: `{'original_denominator': 500, 'non_propositional_total': 145, 'substantive_denominator': 355, 'awaiting_total': 162, 'awaiting_non_propositional': 105, 'awaiting_substantive': 57, 'form_counts': {'substantive-proposition': 355, 'specimen-template-checklist': 34, 'gap-statement-not-located-or-fee-form': 53, 'practice-guidance-inference-labelled': 21, 'heading-structural': 1, 'mcq-question-assessment': 36}, 'awaiting_form_counts': {'substantive-proposition': 57, 'specimen-template-checklist': 21, 'gap-statement-not-located-or-fee-form': 38, 'practice-guidance-inference-labelled': 16, 'mcq-question-assessment': 30}, 'rule': 'Original 500 denominator is the headline forever; the substantive denominator is additional disclosure only, owner-approved before any use in a percentage.'}`

| claim_id | chapter | Sprint10 classification | Sprint13 form class | non-propositional |
|---|---:|---|---|---|
| P500-CH65-01 | 65 | supported | substantive-proposition | no |
| P500-CH65-02 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-03 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-04 | 65 | supported | substantive-proposition | no |
| P500-CH65-05 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-06 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-07 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-08 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-09 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-10 | 65 | supported | substantive-proposition | no |
| P500-CH65-11 | 65 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH65-12 | 65 | supported | specimen-template-checklist | yes |
| P500-CH65-13 | 65 | supported | specimen-template-checklist | yes |
| P500-CH65-14 | 65 | supported | substantive-proposition | no |
| P500-CH65-15 | 65 | supported | substantive-proposition | no |
| P500-CH65-16 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-17 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-18 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-19 | 65 | supported | specimen-template-checklist | yes |
| P500-CH65-20 | 65 | partially-supported | gap-statement-not-located-or-fee-form | yes |
| P500-CH75-01 | 75 | supported | substantive-proposition | no |
| P500-CH75-02 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-03 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-04 | 75 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH75-05 | 75 | supported | gap-statement-not-located-or-fee-form | yes |
| P500-CH75-06 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-07 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-08 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-09 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-10 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-11 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-12 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-13 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-14 | 75 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH75-15 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-16 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-17 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-18 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-19 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-20 | 75 | partially-supported | substantive-proposition | no |
| P500-CH76-01 | 76 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-02 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-03 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-04 | 76 | supported | substantive-proposition | no |
| P500-CH76-05 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-06 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-07 | 76 | supported | substantive-proposition | no |
| P500-CH76-08 | 76 | supported | substantive-proposition | no |
| P500-CH76-09 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-10 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-11 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-12 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-13 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-14 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-15 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-16 | 76 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-17 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-18 | 76 | contradicted | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-19 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-20 | 76 | partially-supported | substantive-proposition | no |
| P500-CH77-01 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-02 | 77 | partially-supported | practice-guidance-inference-labelled | yes |
| P500-CH77-03 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-04 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-05 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-06 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-07 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-08 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-09 | 77 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH77-10 | 77 | partially-supported | specimen-template-checklist | yes |
| P500-CH77-11 | 77 | awaiting-human-review | substantive-proposition | no |
| P500-CH77-12 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-13 | 77 | partially-supported | specimen-template-checklist | yes |
| P500-CH77-14 | 77 | partially-supported | specimen-template-checklist | yes |
| P500-CH77-15 | 77 | partially-supported | practice-guidance-inference-labelled | yes |
| P500-CH77-16 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-17 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-18 | 77 | partially-supported | gap-statement-not-located-or-fee-form | yes |
| P500-CH77-19 | 77 | partially-supported | practice-guidance-inference-labelled | yes |
| P500-CH77-20 | 77 | partially-supported | substantive-proposition | no |
| P500-CH78-01 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-02 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-03 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-04 | 78 | outdated | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-05 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-06 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-07 | 78 | supported | substantive-proposition | no |
| P500-CH78-08 | 78 | outdated | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-09 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-10 | 78 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH78-11 | 78 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH78-12 | 78 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH78-13 | 78 | partially-supported | specimen-template-checklist | yes |
| P500-CH78-14 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-15 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-16 | 78 | partially-supported | specimen-template-checklist | yes |
| P500-CH78-17 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-18 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-19 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-20 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH65-N001 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-N002 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N003 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N004 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N005 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N006 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N007 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N008 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N009 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N010 | 65 | partially-supported | heading-structural | yes |
| P500-CH65-N011 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N012 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N013 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N014 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N015 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N016 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N017 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N018 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N019 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-N020 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N021 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N022 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N023 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-N024 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N025 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-N026 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N027 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N028 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-N029 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N030 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N031 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N032 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N033 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N034 | 65 | partially-supported | gap-statement-not-located-or-fee-form | yes |
| P500-CH65-N035 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N036 | 65 | partially-supported | gap-statement-not-located-or-fee-form | yes |
| P500-CH65-N037 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N038 | 65 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH65-N039 | 65 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH65-N040 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N041 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N042 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-N043 | 65 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH65-N044 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-N045 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-N046 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N047 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-N048 | 65 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH65-N049 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N050 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N051 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N052 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N053 | 65 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH65-N054 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N055 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N056 | 65 | partially-supported | mcq-question-assessment | yes |
| P500-CH65-N057 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-N058 | 65 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH65-N059 | 65 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH65-N060 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N061 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N062 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N063 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N064 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N065 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N066 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N067 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N068 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N069 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N070 | 65 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH65-N071 | 65 | partially-supported | substantive-proposition | no |
| P500-CH65-N072 | 65 | partially-supported | specimen-template-checklist | yes |
| P500-CH65-N073 | 65 | partially-supported | specimen-template-checklist | yes |
| P500-CH65-N074 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-N075 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-N076 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH65-N077 | 65 | partially-supported | specimen-template-checklist | yes |
| P500-CH65-N078 | 65 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH65-N079 | 65 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH65-N080 | 65 | awaiting-human-review | substantive-proposition | no |
| P500-CH75-N001 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N002 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N003 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N004 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N005 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N006 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N007 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N008 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N009 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N010 | 75 | awaiting-human-review | substantive-proposition | no |
| P500-CH75-N011 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N012 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N013 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N014 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N015 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N016 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N017 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N018 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N019 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N020 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N021 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N022 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N023 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N024 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N025 | 75 | awaiting-human-review | substantive-proposition | no |
| P500-CH75-N026 | 75 | awaiting-human-review | substantive-proposition | no |
| P500-CH75-N027 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N028 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N029 | 75 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH75-N030 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N031 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N032 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N033 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N034 | 75 | awaiting-human-review | substantive-proposition | no |
| P500-CH75-N035 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N036 | 75 | awaiting-human-review | substantive-proposition | no |
| P500-CH75-N037 | 75 | awaiting-human-review | substantive-proposition | no |
| P500-CH75-N038 | 75 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH75-N039 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N040 | 75 | awaiting-human-review | substantive-proposition | no |
| P500-CH75-N041 | 75 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH75-N042 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N043 | 75 | awaiting-human-review | substantive-proposition | no |
| P500-CH75-N044 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N045 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N046 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N047 | 75 | partially-supported | gap-statement-not-located-or-fee-form | yes |
| P500-CH75-N048 | 75 | awaiting-human-review | substantive-proposition | no |
| P500-CH75-N049 | 75 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH75-N050 | 75 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH75-N051 | 75 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH75-N052 | 75 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH75-N053 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N054 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N055 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N056 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N057 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N058 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N059 | 75 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH75-N060 | 75 | awaiting-human-review | substantive-proposition | no |
| P500-CH75-N061 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N062 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N063 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N064 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N065 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N066 | 75 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH75-N067 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N068 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N069 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N070 | 75 | awaiting-human-review | substantive-proposition | no |
| P500-CH75-N071 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N072 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N073 | 75 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH75-N074 | 75 | partially-supported | specimen-template-checklist | yes |
| P500-CH75-N075 | 75 | partially-supported | specimen-template-checklist | yes |
| P500-CH75-N076 | 75 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH75-N077 | 75 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH75-N078 | 75 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH75-N079 | 75 | partially-supported | substantive-proposition | no |
| P500-CH75-N080 | 75 | awaiting-human-review | substantive-proposition | no |
| P500-CH76-N001 | 76 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-N002 | 76 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-N003 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N004 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N005 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N006 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N007 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N008 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N009 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N010 | 76 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH76-N011 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N012 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N013 | 76 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-N014 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N015 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N016 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N017 | 76 | contradicted | substantive-proposition | no |
| P500-CH76-N018 | 76 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-N019 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N020 | 76 | outdated | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-N021 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N022 | 76 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH76-N023 | 76 | awaiting-human-review | substantive-proposition | no |
| P500-CH76-N024 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N025 | 76 | awaiting-human-review | substantive-proposition | no |
| P500-CH76-N026 | 76 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-N027 | 76 | awaiting-human-review | substantive-proposition | no |
| P500-CH76-N028 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N029 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N030 | 76 | awaiting-human-review | substantive-proposition | no |
| P500-CH76-N031 | 76 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH76-N032 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N033 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N034 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N035 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N036 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N037 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N038 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N039 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N040 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N041 | 76 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH76-N042 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N043 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N044 | 76 | awaiting-human-review | substantive-proposition | no |
| P500-CH76-N045 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N046 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N047 | 76 | awaiting-human-review | substantive-proposition | no |
| P500-CH76-N048 | 76 | awaiting-human-review | substantive-proposition | no |
| P500-CH76-N049 | 76 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-N050 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N051 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N052 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N053 | 76 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-N054 | 76 | awaiting-human-review | substantive-proposition | no |
| P500-CH76-N055 | 76 | awaiting-human-review | substantive-proposition | no |
| P500-CH76-N056 | 76 | awaiting-human-review | substantive-proposition | no |
| P500-CH76-N057 | 76 | awaiting-human-review | substantive-proposition | no |
| P500-CH76-N058 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N059 | 76 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH76-N060 | 76 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH76-N061 | 76 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH76-N062 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N063 | 76 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH76-N064 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N065 | 76 | partially-supported | mcq-question-assessment | yes |
| P500-CH76-N066 | 76 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH76-N067 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N068 | 76 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH76-N069 | 76 | outdated | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-N070 | 76 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-N071 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N072 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N073 | 76 | partially-supported | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-N074 | 76 | awaiting-human-review | substantive-proposition | no |
| P500-CH76-N075 | 76 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-N076 | 76 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH76-N077 | 76 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH76-N078 | 76 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH76-N079 | 76 | partially-supported | substantive-proposition | no |
| P500-CH76-N080 | 76 | partially-supported | substantive-proposition | no |
| P500-CH77-N001 | 77 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH77-N002 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N003 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N004 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N005 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N006 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N007 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N008 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N009 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-N010 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N011 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N012 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-N013 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-N014 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N015 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-N016 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N017 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N018 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N019 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N020 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N021 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N022 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N023 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N024 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N025 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N026 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-N027 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N028 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-N029 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N030 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-N031 | 77 | awaiting-human-review | substantive-proposition | no |
| P500-CH77-N032 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N033 | 77 | partially-supported | mcq-question-assessment | yes |
| P500-CH77-N034 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N035 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N036 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-N037 | 77 | awaiting-human-review | substantive-proposition | no |
| P500-CH77-N038 | 77 | awaiting-human-review | substantive-proposition | no |
| P500-CH77-N039 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N040 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N041 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N042 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-N043 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N044 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-N045 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N046 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-N047 | 77 | awaiting-human-review | substantive-proposition | no |
| P500-CH77-N048 | 77 | awaiting-human-review | substantive-proposition | no |
| P500-CH77-N049 | 77 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH77-N050 | 77 | awaiting-human-review | substantive-proposition | no |
| P500-CH77-N051 | 77 | awaiting-human-review | substantive-proposition | no |
| P500-CH77-N052 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N053 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N054 | 77 | partially-supported | practice-guidance-inference-labelled | yes |
| P500-CH77-N055 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N056 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N057 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N058 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N059 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N060 | 77 | partially-supported | practice-guidance-inference-labelled | yes |
| P500-CH77-N061 | 77 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH77-N062 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N063 | 77 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH77-N064 | 77 | partially-supported | mcq-question-assessment | yes |
| P500-CH77-N065 | 77 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH77-N066 | 77 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH77-N067 | 77 | awaiting-human-review | substantive-proposition | no |
| P500-CH77-N068 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N069 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N070 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N071 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-N072 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N073 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N074 | 77 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH77-N075 | 77 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH77-N076 | 77 | awaiting-human-review | practice-guidance-inference-labelled | yes |
| P500-CH77-N077 | 77 | partially-supported | mcq-question-assessment | yes |
| P500-CH77-N078 | 77 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH77-N079 | 77 | partially-supported | substantive-proposition | no |
| P500-CH77-N080 | 77 | partially-supported | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N001 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N002 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N003 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N004 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N005 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N006 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N007 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N008 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N009 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N010 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N011 | 78 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH78-N012 | 78 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH78-N013 | 78 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH78-N014 | 78 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH78-N015 | 78 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH78-N016 | 78 | awaiting-human-review | substantive-proposition | no |
| P500-CH78-N017 | 78 | awaiting-human-review | substantive-proposition | no |
| P500-CH78-N018 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N019 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N020 | 78 | awaiting-human-review | specimen-template-checklist | yes |
| P500-CH78-N021 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N022 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N023 | 78 | awaiting-human-review | substantive-proposition | no |
| P500-CH78-N024 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N025 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N026 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N027 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N028 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N029 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N030 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N031 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N032 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N033 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N034 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N035 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N036 | 78 | outdated | substantive-proposition | no |
| P500-CH78-N037 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N038 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N039 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N040 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N041 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N042 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N043 | 78 | partially-supported | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N044 | 78 | partially-supported | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N045 | 78 | awaiting-human-review | substantive-proposition | no |
| P500-CH78-N046 | 78 | awaiting-human-review | substantive-proposition | no |
| P500-CH78-N047 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N048 | 78 | awaiting-human-review | substantive-proposition | no |
| P500-CH78-N049 | 78 | awaiting-human-review | substantive-proposition | no |
| P500-CH78-N050 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N051 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N052 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N053 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N054 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N055 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N056 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N057 | 78 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH78-N058 | 78 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH78-N059 | 78 | awaiting-human-review | substantive-proposition | no |
| P500-CH78-N060 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N061 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N062 | 78 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH78-N063 | 78 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH78-N064 | 78 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH78-N065 | 78 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH78-N066 | 78 | awaiting-human-review | mcq-question-assessment | yes |
| P500-CH78-N067 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N068 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N069 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N070 | 78 | awaiting-human-review | substantive-proposition | no |
| P500-CH78-N071 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N072 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N073 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N074 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N075 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N076 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N077 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |
| P500-CH78-N078 | 78 | partially-supported | substantive-proposition | no |
| P500-CH78-N079 | 78 | partially-supported | mcq-question-assessment | yes |
| P500-CH78-N080 | 78 | awaiting-human-review | gap-statement-not-located-or-fee-form | yes |

