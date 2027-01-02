# Sprint09 Lane D — Audit repair + package (recheck of AUDIT-SPRINT08)

Head audited/repaired: `25d05cc` · Date: 2027-01-02 · Strict ₹0, no
merge/deploy/live API, `publication_allowed=false`, Gate 0 OPEN, Level A 0.
No commit/push (coordinator owns). Exclusive files only:
`lexagent/review_dashboard.py`, `scripts/review_package_sprint07.py`,
`scripts/review_package_sprint08.py`, `tests/test_sprint08_audit.py`,
`tests/test_sprint09_audit.py`, this doc, `data/audit_sprint09/`.
Machine-readable: `data/audit_sprint09/findings.json`.
Legal verification unchanged by this lane: Level A 0, human validation 0,
Gate 0 2/12 — software repair is not legal verification.

## Findings table (P1×5, P2×9 from Sprint08 audit)

| ID | Status at 25d05cc / after Lane D | Evidence / owner |
|---|---|---|
| P1-1 dev/eval near-twins | **RETAINED** (other lane) | Dev sets unchanged; Sprint08 fresh challenge (156, frozen before eval) does not rebuild dev. xfail kept with updated reason; twins still ≥0.85 (test xfails, not suppressed). Benchmark lane: rebuild dev from disjoint topics/templates or relabel dev-tuned results in-sample. |
| P1-2 FP elimination in-sample | **PARTIALLY REPAIRED, retained as caveat** (other lane) | Sprint08 fresh challenge: safeguards FP 60→17 (not 0), FN 3→7, correct abstention 0.7821 (`docs/CHALLENGE-SPRINT08.md`). Sprint07 FP0 does not generalise — now honestly measured. Any rerun after tuning = regression, not held-out. Human validation 0/156. |
| P1-3 benchmark stack not wired | **RETAINED** (runtime lane) | Rechecked: no api/cli import of Sprint03–08 benchmark/retrieval/safeguard/graph modules; only `verification_guard_v2.check_saving_clause` dynamic import (`legal_verifier.py:772`). ~3,510 LOC eval-only still reaches no user path. Wire in or de-scope as research. |
| P1-4 dashboard/package stale | **RESOLVED** | Sprint08 package was current (192/290/14/2/2, 11 corrections); dashboard still loaded Sprint06 (340/143/urgent 3). Lane D: `load_latest_review_claims()` (Sprint06→07→08→09 candidates, highest sprint-suffixed fields, corrections-status merge) now drives dashboard server + CLI: urgent 4, awaiting 192, partial 290, supported 14, 11 corrections. `load_review_claims()` default stays Sprint06 so Sprint06/07 historical packages remain reproducible, honestly labelled snapshots. Export dataset renamed `pilot500-review-latest`. |
| P1-5 Sprint07 package XSS | **RESOLVED** | Sprint08 builder already fixed; Lane D fixed Sprint07 builder: JS `esc()` escapes `&<>"'`, `safeUrl()` http(s)-only allowlist on evidence href (no `esc(e.url)` href remains). Verified in Node: `esc('"<x>')`→`&quot;&lt;x&gt;`, `javascript:`→`""`. xfail marker removed — test now passes genuinely. |
| P2-1 duplication | **INVENTORIED, retained** | Review surface: dashboard 1,033 LOC, package builders sprint06 330 / sprint07 457 / sprint08 185 LOC; 3 Python `_csv_safe` copies, 2 identical JS `esc()` (sprint07/08 now byte-identical logic). Consolidation proposal: extract shared `lexagent/review_common.py` (esc/csv/uncertainty) in a non-exclusive-file sprint; frozen benchmark hashes untouched. Divergent-fix risk reduced this sprint by aligning all three builders to same esc/scheme/CSV standard. |
| P2-2 dead code | **INVENTORIED, retained** | No dead code removed in Lane D files (dashboard do_GET/do_POST/log_message are framework callbacks). Production-unreachable LOC is P1-3, runtime lane. |
| P2-3 CSV formula injection | **RESOLVED in Lane D files** | `_csv_safe` (leading-space-aware `= + - @`, tab/CR) in dashboard export, Sprint07 `batch_csv` + JS decisions CSV (`csvCell`, proper quoting), Sprint08 `batch_csv` hardened. **Retained elsewhere:** `lexagent/review_package_sprint06.py` JS CSV export (not a Lane D file) — same `csvCell` patch proposed. |
| P2-4 dashboard audit limits | **MOSTLY RESOLVED, residuals documented** | Hash chain: `prev_hash`/`entry_hash` SHA256 over canonical row + predecessor, genesis `0`×64, legacy rows anchored by digest (append-only trigger forbids backfill UPDATE), `verify_audit_chain()` detects tamper even after trigger drop (tested). Thread lock serialises all SQLite use (20-thread test). Negative/oversized Content-Length → 400/413 (was thread-blocking). Export CSRF: cross-site Referer/Origin and `Sec-Fetch-Site: cross-site` → 403 (token-in-URL rejected: leaks via history/logs; static page links cannot send header — residual: same-site local attacker already has loopback access). CSP tightened (`object-src/worker-src/manifest-src 'none'`); `unsafe-inline` **retained** because `static/review-dashboard.html` inline script is outside Lane D files — removing it breaks UI; fix = nonce injection + editing that file (owner: dashboard UI lane). Reviewer free-text still unauthenticated (loopback-only, no login claimed). Hash chain is tamper-evidence, not tamper-proofing. |
| P2-5 injection quarantine regex-only | **RETAINED** (protected/other lanes) | `lexagent/security.py` forbidden to edit; hybrid_v2 divergent patterns unchanged. `injection_safe` = no known pattern, not safety proof. |
| P2-6 embed subprocess env | **PROPOSAL ONLY** (benchmark_sprint03.py not Lane D file) | Replace full-env pass-through (`benchmark_sprint03.py:306`) with allowlist: `env={k:os.environ[k] for k in ("PATH","HOME","LANG","LC_ALL","TMPDIR","SYSTEMROOT") if k in os.environ}` + `HF_HUB_OFFLINE=1`, `TOKENIZERS_PARALLELISM=false`. No API keys reach embed venv; helper path already fixed, no shell=True. Benchmark lane to apply + rerun frozen-hash check. |
| P2-7 graph verified standard mixes | **DOCUMENTED, retained** (graph/legal lane) | Sprint08 graph: verified 23/42, candidate 19/42, treatment verified 0; stated standard "verified only from official-primary text read this sprint or register official-primary excerpt". Carried Sprint06/07 verified edges (incl. 8 whose register docs are pending/candidate per Sprint08 audit) were not restated under the Sprint08 standard, and register `authenticity_status` still does not reflect Sprint04 official reads. Restatement owed by graph lane; do not quote 23/42 as single-standard. |
| P2-8 hash scope limits | **DOCUMENTED, retained** | Scopes honestly labelled in data: register hashes cover excerpt text only (11/11 recompute); Sprint04 byte-hashes not recomputable (bytes deleted); auth corpus 13/22 pending yet `authentic_register_excerpt`; pilot500 `source_sha256` not recomputable from repo; 320/500 claims 0 evidence anchors. Package manifest hashes (Sprint08 builder) cover generated package files only, not source manuscripts. No Lane D change can widen scope without legal-lane source data. |
| P2-9 dictionary provenance | **RETAINED** (retrieval lane) | No dated source list for LEGAL_TRIPLES dev-only authorship claim added; provenance-evidence gap, not leakage proof (Sprint08 audit). Retrieval lane: commit dated dictionary source list or drop dev-only claim. |

## Package support for latest snapshot

`scripts/review_package_sprint08.py:latest_snapshot()` discovers the
highest adjudication snapshot (`data/pilot500_sprintNN/` or
`data/sprintNN_legal/`, + matching corrections file) and reads
sprint-suffixed classification/anchor/reason/correction fields.
Builder default stays Sprint08 (committed snapshot, its tests green);
**coordinator regenerates the final zip** with
`LEXAGENT_REVIEW_SNAPSHOT=latest` (or `build(..., snapshot="latest")`)
once legal-lane Sprint09 data is final — verified against the
concurrent `data/sprint09_legal/` in the working tree: 500 claims,
awaiting 171 / partial 308 / supported 14 / contradicted 2 /
outdated 5, 11 corrections; dashboard latest path already reads it
(urgent 7). Decisions blank, approve ≠ publish.

## Tests (exact counts, this lane)

`tests/test_review_dashboard_sprint05.py test_review_dashboard_sprint06.py
test_review_sprint07.py test_sprint08_review_package.py
test_sprint08_audit.py test_sprint09_audit.py`:
**41 passed, 1 xfailed** (P1-1, retained with reason). New
`test_sprint09_audit.py`: 6 tests (latest snapshot, P1-5, CSV×2 surfaces,
hash-chain/lock/tamper, package discovery, HTTP CSRF/Content-Length/CSP).
