# Civil Pilot-100 — Sprint 04 Evidence (Lane B)

Status: evidence classification only. `publication_allowed=false` on every
record, Gate 0 **OPEN**, Level A **0**. No claim is independently verified to
Level A: `primary-located` means an official primary document/anchor was
located this sprint (India Code / Gazette / SCI / P&H HC / Punjab Govt) at
excerpt level; it is not human sign-off. `ledger-only` means manuscript
source-ledger evidence only — ledger-evidenced is **not** independently
verified. `not-located` means abstain. Strict ₹0; no merge, deploy, paid
service, website change, or Civil↔Criminal DB connection; manuscripts,
`claims.jsonl` and `adjudication_sprint03.json` unmodified; no commit/push
by this lane.

Inputs: `data/pilot100/claims.jsonl` (100 verbatim, Ch65/75–78, EN+PA),
`data/pilot100/adjudication_sprint03.json` (8 ledger-supported, 92 abstain),
`docs/CIVIL-PILOT-100-CLAIMS-SPRINT03.md`, `data/gate0/source_register.json`,
manuscript source ledgers under
`~/workspace/civil-law-practice-academy/phases-07-08/`.
Output: `data/pilot100/evidence_sprint04.json` — per claim: `claim_id`,
`verbatim` (exact copy from `claims.jsonl`), `classification`,
`evidence_tier`, `sources[]` (identity, publisher, url, anchor,
retrieval_date 2027-01-02, excerpt, hash of stored excerpt text only — not
official document bytes), `draft_correction_or_null`, `rationale`.

Primary anchors located this sprint include: CPC s.148A (India Code);
Repealing and Amending Act 2025 (Act 37/2025, Gazette No.61,
CG-DL-E-21122025-268699 — direct e-Gazette PDF not returned by search, so
identity/anchors rest on ledger S02 plus Gazette text in a secondary
reproduction labelled non-authoritative); ISA/HSA/Registration Act and
Punjab Land-Revenue Act ss.44–45 (India Code); BSA ss.2, 3, 28, 57–63,
65–70, 74–93, 141, 170 (India Code act entry G0-DOC-004; section text read
in the official MHA/NCRB Sankalan reproduction, which is not a listed
primary publisher and is disclosed as such in every BSA source record);
Bankers' Books Evidence Act 2026 Gazette PDF
(CG-DL-E-13082026-275446, opened in full); RBD (Amendment) Act 2026 Gazette
(CG-DL-E-06082026-275249, s.13(3)/(3A) ladder); Vineeta Sharma para 137
quoted in an SCI order. Not located this sprint (abstained): Punjab
court/copying/registration fee schedules and forms, Bipin Shantilal Panchal
and Mahadev Gharge judgment PDFs on SCI, BNSS/IT Act/CPC Order texts on
listed primary sources, Bankers' Books commencement notification
S.O.5041(E) in the Gazette itself (secondary sources only), RBD commencement
S.O.5081(E) re-location.

## Matrix — classification by chapter

| Chapter | supported | partially-supported | contradicted | outdated | unsupported | awaiting-human-review | Total |
|---|---:|---:|---:|---:|---:|---:|---:|
| 65 | 8 | 9 | 0 | 0 | 0 | 3 | 20 |
| 75 | 2 | 14 | 0 | 0 | 0 | 4 | 20 |
| 76 | 2 | 12 | 1 | 0 | 0 | 5 | 20 |
| 77 | 0 | 15 | 0 | 0 | 0 | 5 | 20 |
| 78 | 1 | 11 | 0 | 2 | 0 | 6 | 20 |
| **Total** | **13** | **61** | **1** | **2** | **0** | **23** | **100** |

## Matrix — evidence tier by chapter

| Chapter | primary-located | ledger-only | not-located | Total |
|---|---:|---:|---:|---:|
| 65 | 13 | 6 | 1 | 20 |
| 75 | 13 | 5 | 2 | 20 |
| 76 | 17 | 0 | 3 | 20 |
| 77 | 19 | 0 | 1 | 20 |
| 78 | 17 | 0 | 3 | 20 |
| **Total** | **79** | **11** | **10** | **100** |

Priority was the 92 Sprint03-abstained claims; the 8 ledger-supported claims
were re-tiered on the same rules (none upgraded to Level A). Fee/form
claims that expressly say "not located" are `awaiting-human-review` /
`not-located`, not filled with invented figures. Specimen fact assertions
are `awaiting-human-review` even where their statutory anchor was located.

## Draft corrections (10 — primary evidence located; human review required)

1. `P100-CH65-03` — vakalatnama/affidavit/filing-counter accompaniments are
   local practice, not CPC s.148A(1) text.
2. `P100-CH65-17` — Act 37/2025 s.4 is general savings, not express
   validation of every pre-20-12-2025 RPAD caveat service.
3. `P100-CH75-20` — clarify BSA s.68 (no attesting witness found) and s.69
   (admission of execution) instead of compressed summary.
4. `P100-CH76-06`, `P100-CH76-10` — special-cause grounds are
   s.8(2)(a)–(c), not s.8(a)–(c), Bankers' Books Act 2026.
5. `P100-CH76-17` — s.9(2): three clear days exclusive of **bank** holidays,
   **unless the Court otherwise directs**.
6. `P100-CH76-18` (contradicted) — no s.9(4) exists; s.9(1) inspection text
   located; cite ss.9(1)–(3) and s.10 costs.
7. `P100-CH78-03` — qualify ss.78–93: s.86(2)(b) creates no presumption for
   non-secure records/signatures; s.90 bars presumption as to sender.
8. `P100-CH78-04`, `P100-CH78-08` (outdated) — BSA ss.60, 77, 88(2) and
   Schedule Part B text now located; update not-located inventory, retain
   not-located for case law/other Acts until separately sourced.

No other corrections drafted; all other claims abstain or await human
review. Corrections are drafts for Babbu/Sim review, not publication text.

## Validation

`tests/test_pilot100_sprint04_evidence.py` asserts: exactly 100 records
with unique ids matching `claims.jsonl`; verbatim exact match per claim;
classification and tier enums; draft corrections only where
`evidence_tier == primary-located` with at least one primary source;
`publication_allowed is False`, `level_a is False`, Gate 0 OPEN on every
record; source records carry identity/publisher/anchor/retrieval_date and
excerpt-hash scope. Run proxy-cleared:
`env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY .venv/bin/pytest -q tests/test_pilot100_sprint04_evidence.py`
