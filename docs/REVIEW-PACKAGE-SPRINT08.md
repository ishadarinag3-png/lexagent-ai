# Human review package — Sprint08 (Lane E, offline iPhone)

Regenerated 2027-01-02 from Sprint08 adjudication snapshot
(`data/pilot500_sprint08/adjudication_sprint08.json`): 500 claims —
supported 14 / partially-supported 290 / awaiting-human-review 192 /
contradicted 2 / outdated 2; all 11 draft corrections with Sprint08
second-pass verdicts (confirm 7, revise 4, withdraw 0).

Package: `~/workspace/your_files/lexagent-review-package-sprint08.zip`
(495,095 B, sha256 in `data/review_sprint08/manifest.json`), rebuilt by
`.venv/bin/python scripts/review_package_sprint08.py`. 20 batches × 25,
urgent (contradicted/outdated) + corrections first, then awaiting, partial,
supported. Each item: verbatim original, primary evidence/anchor or explicit
gap, draft correction, EN+PA explanation (PA Muse-drafted, pending Sim
sign-off), uncertainty label, blank decision fields.

Fixes Sprint07 audit P1-5 (package XSS) and P1-4 (stale snapshot) for this
package: JS `esc()` escapes quotes, evidence href https-allowlist only, CSV
formula-injection guard, per-file SHA-256 manifest verified in tests.
Approve != publish, `publication_allowed=false`, Gate 0 OPEN, Level A 0,
offline/loopback only, no external calls, decisions blank — no approval
fabricated. Human approval coverage remains 0/500, 0/11 corrections.

## Sprint10 Lane D generator fixes (coordinator regenerates final zip)

Package generation files identified: `scripts/review_package_sprint08.py`
(current/latest builder), `scripts/review_package_sprint07.py` and
`lexagent/review_package_sprint06.py` (historical builders, kept
reproducible), this doc + `docs/REVIEW-PACKAGE-SPRINT07.md`,
`data/review_sprint07/gate0-summary.md` (historical Sprint07 artefact —
no longer embedded in new packages).

Fixes in the current builder, verified by
`tests/test_sprint10_civil_adapter.py` (manifest hashes, XSS esc/https
allowlist, CSV formula guard, approve != publish):

- Cumulative evidence anchors across all sprint fields, dict **and list**
  form (Sprint09+ list anchors were previously dropped, understating
  traceability: latest snapshot 241 → 278 claims with evidence at
  Sprint10-data time; exact counts move with the legal lane).
- Every draft correction is either `evidence-linked: <identities>` or
  carries an explicit **MISSING-EVIDENCE WARNING** (EN + PA, PA pending
  Sim sign-off) in JSON, CSV (`correction_traceability`,
  `missing_evidence_warning` columns), HTML, README and manifest counts
  (`corrections_evidence_linked` / `corrections_missing_evidence`).
  At Sprint10-data time: 14 corrections, 5 evidence-linked, 9 warning.
- Stale Gate 0 reference removed: packages previously embedded the
  Sprint07 summary (head `bfba072`); `gate0_summary()` now generates the
  summary for the actual snapshot/sprint. Gate 0 remains **OPEN**
  (2/12 met, 3 partial, 7 unmet, Sprint05 compliance pack), Level A 0.
- Dynamic sprint labelling: HTML title/heading, localStorage key and
  decisions-export filename follow the snapshot sprint (no Sprint08
  label or decision-store collision on a latest package).
- Sprint06 historical builder JS CSV export gained the same
  formula-injection `csvCell` guard (audit P2-3 residual closed).

Coordinator regeneration (after lanes merge, not done by Lane D):
`LEXAGENT_REVIEW_SNAPSHOT=latest .venv/bin/python scripts/review_package_sprint08.py`
writes `lexagent-review-package-sprint<NN>.zip` + `data/review_sprint<NN>/manifest.json`.
