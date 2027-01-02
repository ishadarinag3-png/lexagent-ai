# Review workflow — Sprint06 (iPhone + offline package)

Local-only human review for Pilot-500 claims. **Approve ≠ publish**;
`publication_allowed=false` always; ₹0; no deploy, no public exposure, no
login implied. This is the reviewer workflow only — it does not duplicate
the Antigravity control centre, and `lexagent/api.py` is untouched.

## Queues (priority order)

| Queue | Contents | Order |
|---|---|---|
| `urgent` | contradicted, then outdated | chapter, claim_id |
| `awaiting` | awaiting-human-review | **by chapter**, then claim_id |
| `partial` | partially-supported | chapter, claim_id |
| `supported` | supported | chapter, claim_id |

Pilot-500 with Sprint06 adjudication merged: urgent 3 (`P500-CH76-18`
contradicted; `P500-CH78-04`, `P500-CH78-08` outdated), awaiting 340,
partial 143, supported 14. (Sprint05 state alone was awaiting 422 /
partial 61; the loader works with either.) Every claim carries a bilingual EN/PA explanation of what its
classification means and what the reviewer should do.

## Dashboard (loopback only)

```bash
python3 -m lexagent.review_dashboard serve        # http://127.0.0.1:8765/
python3 -m lexagent.review_dashboard list --queue urgent
python3 -m lexagent.review_dashboard export --format csv --out /tmp/review.csv
```

- Queue / classification / chapter / search filters; list is always in
  priority order with queue counts.
- Detail: bilingual explanation, **original vs proposed corrected text
  side-by-side** (stacks at ≤480px / 375px iPhone widths), paragraph/line,
  primary-evidence links (http(s) only, `rel="noopener noreferrer"`) with
  anchors/excerpts/publisher, discrepancy, append-only audit history.
- Decisions: approve / reject / request-evidence (note required for the
  last two), reviewer name required, stored in local SQLite
  (`data/review_dashboard.db`, git-ignored) with append-only triggers.
  Approval records a decision only — it never publishes, edits a
  manuscript, or confers Level A.
- Export endpoint (local download): `GET /api/export?format=json|csv|html`
  returns an attachment with claims in priority order, queue summary,
  latest decisions and full audit history (JSON/HTML).

## Data sources

- `data/pilot500/claims.jsonl` (500 claims) — primary dataset.
- Sprint04 evidence (`data/pilot100/evidence_sprint04.json`) merged for the
  100 carried-forward claims (urls/excerpts); Sprint05 recheck verdicts
  (`data/pilot500/recheck_sprint05.json`) attached where present.
- Sprint06 adjudication is loaded automatically when another lane lands it
  at `data/pilot500/adjudication_sprint06.json`,
  `data/review/adjudication_sprint06.json`, or
  `data/pilot100/adjudication_sprint06.json` (records keyed by `claim_id`,
  matched against both P500 and carried-forward P100 ids). Absence is
  normal (Sprint05 state is the minimum); the Sprint06 file is present
  and merged in the shipped package.
- Originals are opened read-only and never written.

## Offline package (iPhone)

```bash
python3 -m lexagent.review_package_sprint06 \
  --out ~/workspace/your_files/lexagent-review-package-sprint06.zip
```

Zip contents: `index.html` (standalone, data embedded, inline CSS/JS, no
external assets — works offline from the Files app), `review-data.json`,
`README.md` (bilingual). Decisions are stored on-device in `localStorage`,
exportable as JSON/CSV downloads and importable back on another device.
Export before clearing browser data. No secrets/tokens are embedded — only
Babbu's own manuscript claims and evidence anchors. Evidence links need
internet to open; everything else is offline.

## Invariants / tests

`tests/test_review_dashboard_sprint06.py` covers queue priority, Pilot-500
counts, Sprint06-adjudication merge, JSON/CSV/HTML export (unit + HTTP
endpoint), offline zip contents/standalone/no-secrets/script-breakout,
375px + side-by-side markup, and approve≠publish. Sprint05 tests
(`tests/test_review_dashboard_sprint05.py`, 12) still pass unchanged:
loopback-only bind, CSRF, XSS escaping, append-only audit.
