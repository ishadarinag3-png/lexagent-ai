# Human review package — Sprint07 (Lane E, offline iPhone)

Snapshot **2027-01-02**, head `bfba072`, branch
`feat/agentic-hybrid-graphrag-integration`. Source: Sprint06 Pilot-500
(`data/pilot500/claims.jsonl` + Sprint06 adjudication, loaded read-only via
`lexagent.review_dashboard.load_review_claims`; that module is unmodified).
Lane B updates counts separately — coordinator may refresh counts in the
final report; this package is the snapshot above.

**Approve ≠ publish. `publication_allowed=false`. Gate 0 OPEN
(2/12 met, 3 partial, 7 unmet per Sprint05 pack), Level A 0.** Strict ₹0,
no merge/deploy/paid/live API/public exposure, no fabricated approval
(every decision field ships blank), protected/Codex/Antigravity files
untouched, Antigravity control centre not duplicated.

## Package

`~/workspace/your_files/lexagent-review-package-sprint07.zip` (559 KB,
46 files), rebuilt by:

```bash
.venv/bin/python scripts/review_package_sprint07.py
```

| Contents | What |
|---|---|
| `index.html` | Standalone (data embedded, inline CSS/JS, **no external calls** — no script/link/fetch); batch picker, large-font toggle, 375px layout, decisions in `localStorage`, export decisions JSON/CSV |
| `batches/batch-01…20.json/.csv` | 20 prioritized batches × 25 |
| `review-data.json` | Full snapshot incl. Gate 0 summary |
| `decisions-template.csv` | All 500 rows, blank decision fields |
| `gate0-summary.md` | Owner-friendly Gate 0 summary (below) |
| `manifest.json`, `README.md` | Counts, batch index, how-to |

Repo-side copies: `data/review_sprint07/manifest.json`,
`data/review_sprint07/gate0-summary.md`.

## Prioritization (500 = urgent 3 / awaiting 340 / partial 143 / supported 14)

1. **Urgent** — contradicted then outdated: `P500-CH76-18`,
   `P500-CH78-04`, `P500-CH78-08`.
2. **Remaining draft corrections** (7 partially-supported with a proposed
   correction) — positions 4–10, so batch-01 holds every known-issue /
   correction item first.
3. **Awaiting-human-review by chapter** (65 → 75 → 76 → 77 → 78).
4. **Partially-supported**, then **supported** last (batch-20).

Batch-01 = 1 contradicted + 2 outdated + 7 correction-partials + 15
awaiting (Ch65); batches 02–14 awaiting by chapter; 15–19 partial;
20 = 11 partial + 14 supported.

## Each item

Original text verbatim (manuscript Punjabi shown as-is and labelled),
primary evidence identity/anchor/publisher/excerpt/link (link needs
internet; 274/500 items have no located primary evidence in the Sprint06
snapshot and say so explicitly — `request-evidence` is a valid decision),
discrepancy/rationale, proposed correction where one exists, EN + PA
explanation, and an uncertainty label (KNOWN ISSUE / UNVERIFIED / PARTIAL /
SUPPORTED, EN + PA). **New PA explanations are Muse-drafted, pending Sim
sign-off** — labelled on every item; they are not manuscript text.
Decision fields (`decision` approve/reject/request-evidence, `reviewer`,
`decision_note`, `decision_date`) ship blank.

## Gate 0 owner summary (in package + `data/review_sprint07/gate0-summary.md`)

Plain EN + PA (PA Muse-drafted, pending Sim): Gate 0 is the
legal-permission gate and stays OPEN — offline study/review only; no bulk
ingestion, publication or commercial use until counsel answers Q01–Q14
and needed written permissions are actually received; silence is not
permission. The **5 permission drafts** (India Code/Legislative Dept,
Punjab Government, Supreme Court of India, Punjab & Haryana High Court,
eGazette/Controller of Publications — `docs/gate0-compliance-sprint05/`)
are all **DRAFT — UNSENT**, each with a one-line why. Counsel questions
Q01–Q14 are listed in short form. Decisions owed: Babbu chooses/engages
counsel and confirms Q01–Q14 formulation; counsel opinion + draft/addressee
approval; Babbu's separate written approval before sending anything
(placeholders filled, addresses re-verified); Babbu + Sim Gate 0 sign-off
only after counsel conditions; Sim PA sign-off.

## Tests

`.venv/bin/pytest tests/test_review_sprint07.py -q` — batch coverage
(20×25, 500 unique, positions 1–500), priority order, snapshot queue
counts, per-item fields/blank decisions/no-publish, Gate 0 unsent/Q01–Q14,
zip contents, standalone/no-external-calls/no-secrets, 375px + large font.
