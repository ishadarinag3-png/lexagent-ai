# Civil Coverage Inventory — Sprint 06 (Lane D)

Date: 2027-01-02. Repo head `0dc584b`. Machine-readable inventory:
`data/coverage_sprint06/coverage_inventory.json`; consistency tests:
`tests/test_coverage_sprint06.py`. Strict ₹0, read-only source access,
no commit/push by this lane. `publication_allowed=false`, Gate 0 **OPEN**,
Level A **0**, human-approved corrections **0**. The Civil extraction loop
was stopped by the owner on 2027-01-01 and was **not** resumed.
No pilot rate is extrapolated to unextracted chapters or any website.

## Access results per source

| Source | Access | What is actually there |
|---|---|---|
| Local `~/workspace/civil-law-practice-academy/` | Read OK | Compiled Neon High manuscripts Ch65, Ch75–Ch78 only (Parts A–D each); queue master instructions Phases 09–20; Ch79 Part A prompt (preparation, not Gemini material); draft-upload copies matching compiled sizes |
| Local `~/workspace/legal-practice-academy/` (related) | Read OK | Pre-sequential Phase 11 raw units Ch101–105: 42 files, 3,094,290 bytes, 7 flagged fallback/low files, Ch105 missing Unit 7 Parts B–C; research/prompt workstreams for later phases. Not compiled manuscripts; excluded from extraction credit |
| Google Drive `Muse civil extraction from gemimi` | Read OK, listing only (58 items) | Compiled Ch65/Ch75–Ch78 at local-matching sizes, raw parts, ledgers/assessments/reviews, QUEUE-ORDER copies; plus 11 outline-size Google Docs (~3.2–7.1 KB) naming Ch86–90, Ch95, Ch96, Ch99 — no Neon High provenance on record, unsuitable as manuscripts, not counted |
| GitHub `ishadarinag3-png/Consolidated-and-good-ai-studio`, branch `content-drafts/ch65-ch75-78-unpublished` @ `341aecdd` | Read OK | `content-drafts/` = exactly the 5 compiled manuscripts (sizes matching local) + draft-status README (unpublished, gates pending). Pre-existing `civil-practice/phase-03|04` website JS noted, not audited, nothing extrapolated from it |

## Extraction coverage (separate from verification)

Planned Phases 07–20: **118 chapters × 4 installments = 472 installments**
(Phase 07: Ch65; Phase 08: Ch75–80; Phase 09: Ch86–90; Phase 10:
Ch91, 93–96, 99; Phases 11–20: Ch101–200).

| Measure | Count | Fraction |
|---|---:|---:|
| Installments extracted | 20 / 472 | 4.24% |
| Chapters fully extracted | 5 / 118 (Ch65, 75, 76, 77, 78) | 4.24% |
| Phases fully complete | 0 / 14 | 0% |
| Phase 07 | Ch65 extracted; closed for sequencing only, flagged-excluded basis | — |
| Phase 08 | 4 / 6 chapters extracted; Ch79 Part A submitted once 2026-12-30, sign-in lost, **not retrieved, generated 0/4, do not resubmit**; Ch80 not started | — |
| Phases 09–20 | Not started in sequence (outline docs / pre-sequential raw / research only, none counted) | — |

Manuscripts: 1,573,717 bytes, 136,922 Unicode-token words in total
(Ch65 24,414; Ch75 32,517; Ch76 33,457; Ch77 25,147; Ch78 21,387).
Source-verified 0/4 and language-signed 0/4 per chapter on the gate basis;
Sim language sign-off pending.

## Claim pool — counted, method stated (not an estimate)

Eligible-line method, applied to the 5 compiled manuscripts only: a line
counts if stripped length is 80–650 chars, it is not a
heading/table/blockquote/MCQ-option line, and it contains a
statutory/fee/citation reference token (section/Order/Rule/Act/Article/
CPC/BSA/BNSS/fee/Rs/₹/SCC/AIR, English or Punjabi equivalents, or a
[Snn]/[Jnn] ledger anchor). Unique = deduplicated on
whitespace-normalised lowercased text. This is a claim-density proxy
denominator defined by the method — **not** a count of all legal
propositions, and no density is projected onto unextracted chapters.

| Chapter | Eligible lines | Unique eligible | Pilot-500 sampled |
|---|---:|---:|---:|
| 65 | 365 | 365 | 100 |
| 75 | 468 | 468 | 100 |
| 76 | 430 | 430 | 100 |
| 77 | 336 | 334 | 100 |
| 78 | 388 | 388 | 100 |
| **Total** | **1,987** | **1,985** | **500** |

Density within these manuscripts only: ≈14.5 unique eligible lines per
1,000 words. Total unique claims *where calculable* = **1,985 eligible
lines** under this method; the true proposition count is not calculable
without claim-level segmentation of every line, and is not estimated here.

## Verification coverage (pilot only)

Dataset `data/pilot500`, drawn only from Ch65/Ch75–Ch78:

| Measure | Count |
|---|---:|
| Sampled | 500 (25.19% of the 1,985 unique eligible pool) |
| Adjudicated (non-awaiting) | 160 (32.0% of sample; 8.06% of eligible pool) |
| Awaiting human review | 340 (Sprint06 adjudication; was 422) |
| Supported / partially-supported | 14 / 143 |
| Contradicted / outdated / unsupported | 1 / 2 / 0 |
| Evidence tier primary-located / ledger-only / not-located | 80 / 94 / 326 |

Per chapter (supported/partial/contradicted/outdated/awaiting):
Ch65 8/56/0/0/36; Ch75 2/15/0/0/83; Ch76 3/18/1/0/78;
Ch77 0/40/0/0/60; Ch78 1/14/0/2/83.

## Discrepancies and corrections

Within the adjudicated pilot subset only: 1 contradicted, 2 outdated,
143 partially-supported. 10 draft corrections sit in pilot500; Sprint05
second-pass recheck: confirm 6, revise 4, withdraw 0.
**Human-approved corrections: 0.** Absence of a discrepancy flag is not
verification — 82 claims moved awaiting→partial in Sprint06 on register anchors;
340/500 still await human review.

## Blockers

- Owner stop 2027-01-01: loop disabled; resume only on owner word.
- Ch79 Part A submitted-not-retrieved: owner must restore Gemini sign-in,
  then retrieve from history; never resubmit.
- Sim language sign-off and gate source-verification pending (0/4 each).
- Human review backlog 340/500; Gate 0 OPEN; Level A 0.
- Punjab-local fee/form/schedule evidence repeatedly not located on
  official sources.
- Criminal V5 repository selection for the Muse GitHub App remains
  owner-pending — noted only; no Civil–Criminal cross-database connection
  was made or is implied.
