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
