# Civil Pilot 500 — Sprint 07 Verification Backlog

Date 2027-01-02. Branch `feat/agentic-hybrid-graphrag-integration`, head
`bfba072` (no commit/push). `publication_allowed=false`; Gate 0 OPEN;
Level A 0/500. Originals verbatim preserved 500/500. Strict ₹0; no
merge/deploy/paid/live API/website change. India Code was **not**
automated-fetched (restrictive terms).

## Counts (exact movement)

| Classification | Before (Sprint06) | After (Sprint07) | Δ |
|---|---:|---:|---:|
| supported | 14 | 14 | 0 |
| partially-supported | 143 | 247 | +104 |
| awaiting-human-review | 340 | 235 | −105 |
| contradicted | 1 | 2 | +1 |
| outdated | 2 | 2 | 0 |
| **Total** | **500** | **500** | |

105 awaiting claims moved: 104 → partially-supported on primary-provision
anchor match (anchor-match ≠ supported; full proposition verification +
human review still owed for every one), 1 → contradicted. No claim was
promoted to supported. By chapter moved: Ch65 3, Ch75 16, Ch76 35,
Ch77 12, Ch78 39.

## Batch attempted (grouped by statute/topic)

- **BSA (70 moves):** Bharatiya Sakshya Adhiniyam 2023 official MHA/NCRB
  reproduction, excerpts read for ss.2, 3, 39(2), 56–93
  (`ncrb.mha.gov.in/uploads/SankalanPortal/ChaptersBSA.html`, retrieved
  2027-01-02, page crawled 2027-01-01). Covers Ch77 electronic evidence,
  Ch78 public documents/presumptions (ss.74–93), Ch75 attestation
  ss.67–71, Ch76 BSA s.3 relevance.
- **Bankers' Books (30 moves + 1 contradicted):** Bankers' Books Evidence
  Act 2026 (Act 15 of 2026), e-Gazette Part II s.1 No.30, 13-8-2026,
  CG-DL-E-13082026-275446, ss.1–16 + First/Second Schedules read in full
  (`egazette.gov.in/WriteReadData/2026/275446.pdf`, retrieved 2027-01-02).
- **Succession (4 moves):** SCI *Janki Narayan Bhoir*, Appeal (Civil)
  11194/1995, 17-12-2002 (`api.sci.gov.in/jonew/judis/18671.pdf`) quoting
  ISA s.63(c); SCI *Bhagat Ram v Teja Singh*, Appeal (Civil) 3663/1984,
  06-11-2001 (`api.sci.gov.in/jonew/judis/18097.pdf`) quoting HSA s.15
  (s.14(1) only as judgment paraphrase — labelled as such).
- **CPC (3 moves):** P&H High Court Rules Vol.I Ch.1 Part L para 3
  (Order XXXIX temporary injunctions, search-index excerpt) ×2; Gate0
  register G0-DOC-001 CPC s.148A(5) excerpt reused ×1 (no new fetch).

Per-claim paragraph provenance (source, section anchors, URL, retrieval
date, excerpt SHA-256) is in the matrix `evidence_anchor_sprint07` field;
short excerpts + hashes are in `evidence_sprint07.json` (hash of stored
excerpt text only, not official document bytes).

## New contradicted claim

`P500-CH76-N017` asserts a Bankers' Books Act s.9(4) "enforcement
powers" provision. The Gazette text has s.9(1)–(3) only; costs-order
execution is s.10(3). Moved awaiting → contradicted with a draft
correction (human review required, never auto-publish). This mirrors the
existing contradicted `P500-CH76-18`, now confirmed against the directly
located Gazette PDF.

## Partial / contradicted / outdated / corrections recheck

- 143 partially-supported rechecked against the new BSA/Bankers texts:
  **0 promoted** to supported (Sprint06 rule retained).
- Contradicted 1 (`CH76-18`) confirmed; outdated 2 (`CH78-04/08`)
  confirmed in part — BSA ss.60, 77, 88(2) text now located on MHA/NCRB;
  per-claim inventory tailoring still owed.
- 10 draft corrections: Sprint05 verdicts stand (confirm 6 / revise 4),
  plus 1 new Sprint07 draft correction = 11 total, all draft-only in
  `corrections_status_sprint07.json`. None published or applied.

## Fee schedules — rechecked once, not located

`site:punjab.gov.in` search 2027-01-02 for Punjab court-fee /
registration-fee / district copying schedules returned only individual
e-registration receipts, transport registration, medical-registration
rules, RCMS pages and a Pondicherry citizen charter — no current Punjab
schedule. Wrong-jurisdiction/irrelevant results rejected, no figures
invented; 28 fee-blocked claims stay awaiting.

## Exclusions (stay awaiting, never forced)

Specimen/template (10), fee-blocked (28), not-located-inventory lines,
practice-guidance/inference-labelled lines, pure questions/MCQ stems,
checklists and drafting outlines were excluded from anchor moves even
where a section number appears. Also not located this sprint:
Repealing and Amending Act 2025 Gazette PDF (ISA s.213 omission —
secondary reports rejected, s.213 claims stay awaiting); consolidated
HSA/ISA official text outside India Code; CPC ss.10/16/141 and Order XLI
R.5 official text (P&H search returned references only).

## Remaining backlog

235 awaiting: fee-blocked 28 and specimen 10 unchanged; the rest lack a
lawfully located primary anchor (succession ss.213/284/370, Shariat/
Special Marriage, CPC jurisdiction/stay, BNSS/IT Act limbs, case law,
local Punjab practice/forms). Next lawful routes: Gazette PDFs for
amendment Acts, SCI/P&H judgments quoting the provision, Punjab Govt
notifications — or counsel-approved India Code permission. Human review
is owed on all 247 partial + 14 supported before any Level A claim.

## Files (owned this sprint only)

- `data/pilot500_sprint07/adjudication_sprint07.json` / `.csv` (500 rows)
- `data/pilot500_sprint07/evidence_sprint07.json`
- `data/pilot500_sprint07/corrections_status_sprint07.json`
- `docs/CIVIL-PILOT-500-SPRINT07-BACKLOG.md` (this file)
- `tests/test_pilot500_sprint07.py`
