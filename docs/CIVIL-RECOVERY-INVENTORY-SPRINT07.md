# Civil Recovery Inventory — Sprint 07 (Lane A)

Date: 2027-01-02. Repo branch `feat/agentic-hybrid-graphrag-integration`,
head at lane start `bfba072`. Machine-readable inventory:
`data/recovery_sprint07/recovery_inventory.json` (+ `chapters.csv`,
`local_files_manifest.csv`, `manifest.json`); consistency tests:
`tests/test_recovery_sprint07.py`. Strict ₹0, read-only source access,
no commit/push by this lane, no merge/deploy/paid/live API, no website
modification. `publication_allowed=false`, Gate 0 **OPEN**, Level A **0**.
The Civil loop was stopped by the owner on 2027-01-01 and was **not**
resumed: recovery/inventory only, no Gemini generation or extraction,
and nothing was generated as a replacement for missing material. No
manuscript text was copied into this repo — hashes/metadata/counts only,
preserving the originals (Punjabi/English, graphics, citations,
formatting) untouched in place. No Civil/Criminal mixing.

## Denominator confirmation (14 / 118 / 472)

Independently confirmed against three authoritative records:

1. `~/memory/topics/legal-practice-academy.md` — Phases 07–20,
   118 chapters, 472 parts, instalments 20/472, phases fully complete 0/14.
2. `~/workspace/civil-law-practice-academy/queue/QUEUE-ORDER.md` —
   Phase 07 Ch65 (1) + Phase 08 Ch75–80 (6) + Phase 09 Ch86–90 (5) +
   Phase 10 Ch91, 93, 94, 95, 96, 99 (6) + Phases 11–20 Ch101–200 (100)
   = **118 chapters**; 111 queued after Phases 07–08.
3. `docs/CIVIL-COVERAGE-INVENTORY-SPRINT06.md` +
   `data/coverage_sprint06/coverage_inventory.json` — planned phases sum
   to 118, 118 × 4 = **472 installments**, eligible unique claims
   **1,985** (counted Sprint 06, carried forward, not recounted here).

14 phases × chapter counts above = 118; 118 × 4 Parts A–D = 472.

## Classification (exact counts)

Chapter-level primary classification; installment counts are chapter × 4
accounting (see notes — outline/incomplete material is not 4 documents
per chapter).

| Classification | Chapters / 118 | Installments / 472 | Which |
|---|---:|---:|---|
| Completed extraction | 5 | 20 | Ch65, Ch75, Ch76, Ch77, Ch78 (Parts A–D, Neon High, 4/4 each) |
| Incomplete | 6 | 24 | Ch79 (submitted-unretrieved) + Ch101–105 (pre-sequential raw) |
| Outline-only | 8 | 32 | Ch86, 87, 88, 89, 90, 95, 96, 99 |
| Missing | 99 | 396 | All other planned chapters |
| Duplicate (primary) | 0 | 0 | Duplicates are file-level copies, below |
| Inaccessible (primary) | 0 | 0 | 1 installment inaccessible within incomplete: Ch79 Part A |
| **Total** | **118** | **472** | Phases fully complete **0 / 14** |

Notes that must not be lost:

- "Completed extraction" is extraction only. Source-verified 0/4 and
  language-signed 0/4 per chapter on the gate basis (Ch65 closed for
  sequencing only, flagged-excluded); Sim language sign-off and Babbu
  length/legal direction are still owed. Nothing is publishable.
- Ch79 Part A was submitted exactly once on 2026-12-30 under Neon High,
  then sign-in was lost: **inaccessible/unretrieved, generated 0/4**.
  Retrieve from Gemini history only after the owner restores sign-in and
  says resume; **never resubmit**, never generate a replacement as
  "recovered". Ch80 not started.
- Ch101–105 pre-sequential raw: 42 local unit files (7-unit scheme, not
  Parts A–D), 7 flagged fallback/low units, Ch105 Unit 7 Parts B–C
  missing. Zero extraction credit; reconcile only when Phase 11 is
  reached in sequence.
- Outline-only: 11 outline-size Google Docs (~3.3–7.1 KB) in Drive naming
  Ch86 Parts A–B, Ch87, Ch88, Ch89, Ch90, Ch95 Part D, Ch96 (+Part A),
  Ch99 (+Part A) — no Neon High provenance, unsuitable as manuscripts,
  zero credit. (Known subset Ch87–90/96/99 confirmed; Sprint 06/this
  listing also names Ch86 and Ch95.)

## Sources searched and access

| Source | Access | Finding |
|---|---|---|
| Local `~/workspace/civil-law-practice-academy/` (phases-07-08, queue, draft-upload) | Read OK | 77 files hashed. Compiled Ch65/Ch75–78 + raw Parts A–D (20 raw part files incl. Ch65 part-A compiled/extracted variants), 1 flagged AUTO quarantine file, Ch79 Part A prompt (preparation, not manuscript), queue masters Phases 09–20, draft-upload copies |
| Local `~/workspace/legal-practice-academy/` | Read OK | 133 files hashed: 42 pre-sequential Ch101–105 raw units + prompt/research workstreams + PDF proof artefacts. No other compiled Civil manuscripts |
| Local goal folders (Civil Phases 07–20, Phases 11–18 PDFs) | Listing OK | GOAL/cron/run-log records only; no additional manuscripts |
| Google Drive folder requested as `muse civil extraction from gemimi` (actual name `Muse civil extraction from gemimi`) | Read OK, listing/metadata only | 58 items: compiled + raw Ch65/Ch75–78 at local-matching sizes, ledgers/assessments/reviews, 2 QUEUE-ORDER copies (same name, 24,225 and 6,386 bytes), 11 outline docs above. No download needed: local canonical copies hashed; Drive sizes/md5 recorded in JSON |
| Other Drive Civil folders (`04 - … Civil Law & Legal Practice Phases` 17 items, `Phase 5 civil law` 1, `Consolidated civil practice` 10) | Read OK, listing only | Older Phase 1–9 / consolidated material (Docs/DOCX/PDF, several same-size duplicates, e.g. Phase 4.5 civil law.docx 764,020 bytes in two folders). Outside the Phases 07–20 chapter mapping as inventoried; not counted toward 118/472, not downloaded |
| GitHub `ishadarinag3-png/Consolidated-and-good-ai-studio`, branch `content-drafts/ch65-ch75-78-unpublished` @ `341aecdd` | Read OK (no 404) | `content-drafts/` = exactly the 5 compiled manuscripts at local-matching sizes + `README-DRAFT-STATUS.md` (382 bytes). Draft/unpublished only; blob SHAs in JSON. No website modification |

Local totals hashed: **210 files** (77 + 133) in
`data/recovery_sprint07/local_files_manifest.csv` with path, bytes,
SHA256, Unicode-token words and Gurmukhi character counts for text files
(Gurmukhi share = Gurmukhi chars / (Gurmukhi + ASCII letters), a char
share, not the locked validator percentage).

## Compiled manuscripts (canonical local copies)

| Chapter | Bytes | Words (Unicode tokens) | SHA256 (prefix) |
|---|---:|---:|---|
| 65 | 269,290 | 24,414 | `060847b5e588` |
| 75 | 377,961 | 32,517 | `b0f22b32f37c` |
| 76 | 400,592 | 33,457 | `071f7b1bf0ef` |
| 77 | 267,790 | 25,147 | `01c8d89c7172` |
| 78 | 258,084 | 21,387 | `e072dbcd70db` |
| **Total** | **1,573,717** | **136,922** | Full hashes in JSON/manifest |

Sizes match Drive extraction-folder copies and GitHub draft-branch
copies exactly for all five.

## Duplicates (file level)

5 duplicate groups, 5 extra copies: each compiled manuscript exists
byte-identically (same SHA256) in `phases-07-08/…` (canonical) and
`draft-upload/content-drafts/…`. No other byte-identical duplicates among
the 210 hashed local files. Drive additionally holds same-name
QUEUE-ORDER copies of different sizes and same-size older Civil DOCX
copies across folders (metadata in JSON; not hashed, not downloaded).

## Blockers and owner actions

1. **Loop stopped (2027-01-01)** — resume only on Babbu's word; this lane
   generated/extracted nothing.
2. **Ch79 Part A inaccessible** — Babbu: update current Google password
   in Secure Vault (never in chat) or complete phone approval; then
   re-verify Neon High and retrieve the submitted chat from history.
   Do not resubmit.
3. **Gates** — Sim language sign-off (Ch65/Ch75–78, 0/4 each), Babbu
   length/legal direction (Ch75–78), source-verification closure;
   Gate 0 OPEN, Level A 0, `publication_allowed=false`. Draft branch
   stays unpublished until gates close.
4. **Outline-only docs** (Ch86–90/95/96/99) — zero credit; owner
   disposition decision when Phases 09–10 are reached.
5. **Pre-sequential Ch101–105** — 7 flagged units + Ch105 gap; reconcile
   at Phase 11 in sequence after owner resume, not before.
6. No access blocker was hit: local, Drive (connected) and GitHub draft
   branch all read OK. Older Drive Civil folders were listing-only by
   design; downloading/hash-verifying them needs an owner decision on
   whether pre-Phase-07 material enters any future denominator.
