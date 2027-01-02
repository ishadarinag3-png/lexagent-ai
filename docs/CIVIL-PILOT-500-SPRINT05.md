# Civil Pilot-500 — Sprint 05 (Lane A)

Status: evidence/classification only. `publication_allowed=false` on every
record, Gate 0 **OPEN**, Level A **0**. Strict ₹0; no merge/deploy/paid/live
API/website change; originals verbatim; corrections draft only, never
auto-publish. India Code **not** automated-fetched (restrictive terms:
personal non-commercial, automated access needs written permission).
No commit/push by this lane; coordinator integrates. `data/pilot100/`
unmodified — Sprint05 deltas live in `data/pilot500/`.

## 1. Second-pass recheck of 10 draft corrections

Full reasoning: `data/pilot500/recheck_sprint05.json`.
**Confirm 6, revise 4, withdraw 0.**

| Claim | Verdict | Core reason |
|---|---|---|
| CH65-03 | revise | Claim already qualifies affidavit "per local rules"; narrow correction to vakalatnama/filing-counter attribution |
| CH65-17 | confirm | Act 37/2025 s.4 is general savings, not express RPAD-caveat validation |
| CH75-20 | revise | Correction itself compressed; must map BSA ss.67/68/69/70 explicitly (Janki pinpoint now located) |
| CH76-06 | confirm | Grounds are s.8(2)(a)–(c), not s.8(a)–(c) |
| CH76-10 | confirm | Same s.8(2) pinpoint defect |
| CH76-17 | confirm | s.9(2): bank holidays, unless Court otherwise directs |
| CH76-18 | confirm | No s.9(4); s.9(1) located; contradicted stands |
| CH78-03 | revise | Enumerate may/shall/no-presumption sections; "most" too vague |
| CH78-04 | revise | Generic correction ignores case-law/other-Acts limbs and 77(a),(c),(d),(f) list differing from CH78-08 |
| CH78-08 | confirm | Pure not-located inventory superseded by located BSA text |

## 2. Evidence-gap hunt (23 awaiting + 61 partial prioritised)

Detail: `data/pilot500/evidence_gaps_sprint05.json`. Official sources only
(browser search; small, terms-respecting).

- **Located (delta):** Bipin Shantilal Panchal SCI judgment
  (api.sci.gov.in/jonew/judis/17617.pdf, 22-02-2001; (2001) 3 SCC 1 via SCI
  2026 INSC 813) → **CH76-07 awaiting/not-located → supported/primary-located**.
  Pilot-100 counts now: supported **14**, partial 61, contradicted 1,
  outdated 2, awaiting **22**.
- **Strengthened, classification unchanged:** Janki Narayan Bhoir SCI
  judis/18671 (CH75-16 pinpoint); Bankers' Books commencement S.O.5041(E)
  Gazette identity CG-DL-E-10092026-276119 (secondary reproduction labelled)
  + PIB official confirmation of 01-10-2026 in-force (CH76-03/13/15/20).
- **Still not located (abstain, no figures invented):** Punjab caveat/
  court-fee schedule, Punjab registration fees/forms, current Punjab
  district copying fees/forms/timelines (only 1982 P&H typewritten-copy
  rates Rs2/page located — currency not established, not presented as
  current), Mahadev Gharge SCI PDF, RBD S.O.5081(E) direct Gazette.
  Punjab (Pakistan) court-fee results explicitly rejected as wrong
  jurisdiction. Specimen/fact/hypothetical awaiting claims cannot be
  closed by statute text and remain awaiting human review.

## 3. Expansion 100 → 500

`data/pilot500/claims.jsonl` + `manifest.json`. Only local manuscripts
exist for Ch65/75–78 (no other local chapters; queue files are master
instructions, not chapter manuscripts), so 100/chapter: 20 carried-forward
pilot-100 + 80 new/chapter. New selection: deterministic even-stride sample
of checkable prose lines (80–650 chars, statutory/fee/citation reference;
headings/MCQ/table rows excluded), deduped against pilot-100 by line and
normalized text, verbatim with chapter/line/heading provenance and ledger
anchors where the line cites [Sxx]/[Jxx]. New claims were **not**
independently adjudicated this sprint: all 400 are
`awaiting-human-review` (ledger-only where a ledger anchor exists, else
not-located) — honest abstention, no synthetic padding.

| Chapter | Total | pa | en |
|---|---:|---:|---:|
| 65 | 100 | 83 | 17 |
| 75 | 100 | 94 | 6 |
| 76 | 100 | 91 | 9 |
| 77 | 100 | 88 | 12 |
| 78 | 100 | 90 | 10 |
| **Total** | **500** | **446** | **54** |

Classification (500): supported 14, partially-supported 61, contradicted 1,
outdated 2, unsupported 0, awaiting-human-review 422.
Evidence tier: primary-located 80, ledger-only 94, not-located 326.
Coverage/error rates are **pilot-only**; no extrapolation to manuscripts
or corpus. Manuscript SHA-256 in manifest match Sprint03 manifest
(originals unchanged).

## Validation

`tests/test_pilot500_sprint05.py`: 500 unique ids, 100/chapter, verbatim
exact vs manuscript lines (where manuscript present), provenance fields,
classification/tier enums, dedupe, pilot-100 carry-forward exactness,
recheck verdict counts, `publication_allowed=false`/Level A false/Gate 0
OPEN on every record.
