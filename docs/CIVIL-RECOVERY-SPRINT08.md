# Civil Recovery — Sprint 08 (Lane D, delta since Sprint 07)

Date: 2027-01-02. Repo head at lane start `bf71880`. Baseline:
`docs/CIVIL-RECOVERY-INVENTORY-SPRINT07.md` +
`data/recovery_sprint07/*`. Machine-readable delta:
`data/recovery_sprint08/recovery_delta.json` (+ `chapters.csv`,
`manifest.json`); tests: `tests/test_sprint08_recovery.py`.
Strict ₹0, read-only source access, no commit/push by this lane, no
merge/deploy/paid/live API, no website modification, no manuscript text
copied into this repo. `publication_allowed=false`, Gate 0 **OPEN**,
Level A **0**. The Civil loop stopped by the owner on 2027-01-01 was
**not** resumed: no Gemini generation/extraction, Ch79 **never
resubmitted**, no substitute manuscript generated or counted as
recovered, Civil/Criminal not mixed.

## Headline: delta is zero

**No new accessible Civil Academy material since Sprint 07, and no
reclassification.** Denominators unchanged: **14 phases / 118 chapters /
472 installments**, phases fully complete **0/14**.

| Classification | Chapters / 118 | Installments / 472 | Which |
|---|---:|---:|---|
| Completed extraction | 5 | 20 | Ch65, Ch75, Ch76, Ch77, Ch78 |
| Incomplete | 6 | 24 | Ch79 (submitted-unretrieved) + Ch101–105 (pre-sequential raw) |
| Outline-only | 8 | 32 | Ch86, 87, 88, 89, 90, 95, 96, 99 |
| Missing | 99 | 396 | All other planned chapters |
| Duplicate (primary) | 0 | 0 | File-level copies only (Sprint 07, unchanged) |
| Inaccessible (primary) | 0 | 0 | 1 installment inside incomplete: Ch79 Part A |
| **Total** | **118** | **472** | |

"Completed" is extraction only (Parts A–D, Neon High, 4/4 each);
source-verified 0/4 and language-signed 0/4 per chapter, Sim sign-off
and Babbu length/legal direction still owed, nothing publishable.
Ch79 Part A: submitted exactly once 2026-12-30 under Neon High, sign-in
lost, unretrieved/inaccessible, generated **0/4** — retrieve from
history only (see `docs/CH79-RETRIEVAL-INSTRUCTIONS-OWNER.md`), never
resubmit. Ch101–105: 42 pre-sequential unit files, 7 flagged
fallback/low, Ch105 Unit 7 Parts B–C missing, zero credit. Outline-only:
11 outline-size Drive Docs (~3.3–7.1 KB), no Neon High provenance, zero
credit.

## Delta evidence (read-only checks, 2027-01-02)

| Source | Check | Result vs Sprint 07 |
|---|---|---|
| Local `~/workspace/civil-law-practice-academy/` + `~/workspace/legal-practice-academy/` | Re-hashed all files (SHA256), compared path+bytes+hash to `data/recovery_sprint07/local_files_manifest.csv` | **210/210 files, 35,955,930 bytes, 0 new / 0 removed / 0 changed**; latest local mtime 2026-12-31 |
| Google Drive folder `Muse civil extraction from gemimi` (connector, listing/metadata only, no download/modification) | Compared name+size+md5+modifiedTime multiset to Sprint 07's 58 items | **58/58 identical, 0 added/changed/removed**; latest modified 2026-12-31T17:14:28Z |
| Google Drive name searches (listing only) | `CH-79`/`Ch79`/`Chapter 79`; `CH-80`/`CH-86`/`civil extraction` | Ch79: **0 files**. Only known outline-size CH-86 Part A/B docs, the extraction folder, and `CH86-89-Verification-Records.md` (3,403 bytes, modified 2027-01-01, outside the extraction folder, pre-Sprint-07, a verification record — not a manuscript, zero credit) |
| Google Drive modified-since search | `modifiedTime > 2027-01-01`, newest first | Newest items are LexAgent checkpoint/report artefacts (2027-01-01/02); **no Civil Academy manuscript**; none counted |
| GitHub `ishadarinag3-png/Consolidated-and-good-ai-studio`, branch `content-drafts/ch65-ch75-78-unpublished` (connector read tool `list_commits`) | Head commit | **`341aecdd` unchanged** (2026-12-31T18:35:57Z), draft/unpublished only |

No access blocker was hit: local, Drive (connected) and GitHub draft
branch all read OK.

## Blockers and exact owner actions

1. **Loop stopped (2027-01-01)** — resume only on Babbu's explicit word;
   this lane generated/extracted nothing.
2. **Ch79 Part A inaccessible** — Babbu: follow
   `docs/CH79-RETRIEVAL-INSTRUCTIONS-OWNER.md` (Secure Vault password
   update or phone approval, never a password in chat; re-verify Babbu
   Shergill / Pro / Neon + High on screen; retrieve from history; do
   not resubmit; report back per its checklist).
3. **Gates** — Sim language sign-off (Ch65/Ch75–78, 0/4 each), Babbu
   length/legal direction (Ch75–78), source-verification closure;
   Gate 0 OPEN, Level A 0, `publication_allowed=false`. Draft branch
   stays unpublished until gates close.
4. **Outline-only** (Ch86–90/95/96/99) — zero credit; disposition
   decision only when Phases 09–10 are reached in sequence.
5. **Pre-sequential Ch101–105** — reconcile/regenerate flagged units
   only at Phase 11 in sequence after explicit resume.
6. Nothing else unlocks material: the Sprint 07 → 08 delta is zero, so
   the 99 missing chapters can only be filled by a resumed sequential
   loop, not by further recovery searching of these sources.
