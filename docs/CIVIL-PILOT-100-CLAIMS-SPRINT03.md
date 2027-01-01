# Civil Pilot-100 Claims — Sprint 03 (Lane B)

Status: extraction only. `publication_allowed=false` on every record.
No verdicts are recorded: `draft_correction=null`, `adjudication="abstain"`
for all 100 claims. The coordinator / Lane A evidence adjudicates a subset
later; nothing here asserts that any claim is correct or incorrect.

## What was built

- `data/pilot100/claims.jsonl` — 100 existing legal claims, 20 each from
  Ch65, Ch75, Ch76, Ch77, Ch78 compiled manuscripts (local, unmodified).
- `data/pilot100/manifest.json` — distribution, source paths and SHA-256 of
  each manuscript at extraction time, selection note.
- `tests/test_pilot100_dataset.py` — dataset validation (see below).

Manuscripts (read-only inputs, paths relative to `~/workspace`):

- `civil-law-practice-academy/phases-07-08/PHASE-07/CH-65-complete-compiled-neon-high.md`
- `civil-law-practice-academy/phases-07-08/PHASE-08/CH-75-complete-compiled-neon-high.md`
- `civil-law-practice-academy/phases-07-08/PHASE-08/CH-76-complete-compiled-neon-high.md`
- `civil-law-practice-academy/phases-07-08/PHASE-08/CH-77-complete-compiled-neon-high.md`
- `civil-law-practice-academy/phases-07-08/PHASE-08/CH-78-complete-compiled-neon-high.md`

plus the matching `CH-*-source-ledger.json` beside each manuscript.

## Selection method

- Representative spread across each file, preferring lines with checkable
  statutory references (`s.148A(2)`, `Section 63`, `Order XXXIX Rule 3`,
  `Article 226`, Act numbers, SCC/INSC citations, fee and temporal markers).
- MCQ options/questions, hypothetical fact patterns, headings and source-
  inventory URL rows excluded. English claims are specimen-draft assertions
  in several chapters because the manuscripts are Punjabi-principal; that is
  recorded, not disguised.
- Language is by dominant script: `pa` = at least 25 Gurmukhi characters in
  the verbatim text (verbatim Gurmukhi preserved), otherwise `en`.
  Ratio fixed at 14 pa + 6 en per chapter to reflect the manuscripts.
- `verbatim_text` is an exact copy (single line, or a hard-wrapped multi-line
  span for Ch75 English specimen paragraphs, newlines included). It is a
  substring of the source file and of the recorded `line_number`–`line_end`
  span; the test asserts both.
- Known flagged claims are forced in:
  - Ch65 line 385 — s.148A caveat court fee, Punjab schedule/local
    confirmation (`known_flagged_ch65_s148a_caveat_fee_local_confirmation`).
  - Ch75 line 463 — Registration of Births and Deaths (Amendment) Act 2026
    s.13(3)/(3A) delayed-registration ladder
    (`known_flagged_ch75_rbd_amendment_s13_ladder`).

## Record schema

`claim_id` (`P100-CH<chapter>-<nn>`), `chapter`, `language`, `source_file`,
`line_number`, `line_end`, `section_location` (nearest preceding section
heading, or null), `verbatim_text`, `claim_type`
(`statutory|citation|procedure|fee|temporal`),
`cited_authority_in_manuscript` (`source_ids` such as `[S01]`/`[J01]` found
in the text, plus extracted `statutory_refs`), `source_ledger_entries`
(ledger file, entry id, title, status summary for each cited source id),
`verification_status`, `draft_correction` (null), `adjudication`
(`abstain`), `known_flag` (null except the two flagged claims),
`publication_allowed` (false).

## Verification status semantics

Derived only from the existing source ledgers, never from a new legal check:

- `ledger_evidenced` — every cited source id has a verified status in its
  chapter ledger.
- `ledger_partially_evidenced` — at least one cited entry is verified or
  partially verified, but not all are verified.
- `pending_primary_evidence` — no cited entry, or all cited entries are
  tick-owed / not located / official-release-only. Ch76–Ch78 ledgers record
  `verified_count: 0`, so all 60 of their claims are pending. Ch75 ledger
  entry S08 is still `partially-verified` even though the manuscript's
  2026-12-31 correction note records e-Gazette verification of the RBD
  amendment; the dataset follows the ledger, and the flagged s.13 claim
  itself cites no `[S..]` id in its line, so it stays pending for Lane A.

## Distribution

| Chapter | Total | en | pa | statutory | procedure | temporal | fee | citation | ledger_evidenced | ledger_partially_evidenced | pending_primary_evidence |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 65 | 20 | 6 | 14 | 7 | 4 | 7 | 1 | 1 | 7 | 7 | 6 |
| 75 | 20 | 6 | 14 | 13 | 1 | 3 | 2 | 1 | 1 | 8 | 11 |
| 76 | 20 | 6 | 14 | 7 | 6 | 4 | 2 | 1 | 0 | 0 | 20 |
| 77 | 20 | 6 | 14 | 7 | 8 | 4 | 1 | 0 | 0 | 0 | 20 |
| 78 | 20 | 6 | 14 | 14 | 3 | 0 | 2 | 1 | 0 | 0 | 20 |
| **Total** | **100** | **30** | **70** | **48** | **22** | **18** | **8** | **4** | **8** | **15** | **77** |

Notes: Ch77 contains no SCC/INSC-style citation claim in the pilot (none
found in the manuscript to extract); Ch78's citation claim is the
manuscript's own "case-law/citations not located" row. Claim-type labels are
a single primary type per claim (fee > citation > temporal > procedure >
statutory), so multi-aspect claims are counted once.

## Validation

`tests/test_pilot100_dataset.py` asserts: exactly 100 records with unique
ids; 20 per chapter and 14 pa + 6 en per chapter (30/70 overall); schema,
claim types and verification statuses; no verdicts
(`draft_correction is None`, `adjudication == "abstain"`,
`publication_allowed is False`); language label matches script; both known
flags present; and verbatim text present in the source manuscript and in
the recorded line span. The manuscripts live outside this repo, so the
verbatim check resolves them from the workspace root
(`PILOT100_WORKSPACE_ROOT` overrides; `PILOT100_DATASET` overrides the
dataset path) and skips only that check if the manuscripts are absent.

Run: `.venv/bin/pytest -q tests/test_pilot100_dataset.py` (proxy variables
cleared in this environment). Lane B validated the same assertions with an
independent checker outside the repo: 100/100 verbatim, distribution exact,
exit 0. The in-repo pytest run itself was not executed in this lane (see
Sprint 03 report); the coordinator should run it before merge.

## Criminal V5 access recheck (no cross-connection)

GitHub connector, account `b3e6a286c82b42658b91ff1de757fffb`,
`search_repositories` for `crimimal-law-updation-v5-antigravity` returned
`total_count: 0`. A qualified search for
`repo:ishadarinag3-png/crimimal-law-updation-v5-antigravity` failed with
"resources do not exist or you do not have permission to view them".
Blocker: repository selection for the Muse GitHub App by Babbu (account
owner / org admin) — not bypassed. No Civil–Criminal database connection
was made or attempted.

## Boundaries kept

Strict ₹0; no merge, deploy, paid service, schedule or publication;
`publication_allowed=false`; no git commit/push by this lane; manuscripts
unmodified; writes confined to `data/pilot100/`, this doc, and
`tests/test_pilot100_dataset.py`.
