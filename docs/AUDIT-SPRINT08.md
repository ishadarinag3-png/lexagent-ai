# Sprint 08 Independent Audit — Sprints 01–07 (Lane F)

Head audited: `bf71880` · Date: 2027-01-02 · Strict ₹0, read-only audit.
Nothing fixed; only guard tests added (`tests/test_sprint08_audit.py`).
Concurrent Sprint08 lane files in the working tree were ignored.
Protected/Codex/Antigravity files inspected only, not edited.
Machine-readable findings: `data/audit_sprint08/findings.json`.

**Headline: P0 = 0, P1 = 5, P2 = 9.** No secrets, no
`publication_allowed=true`, no publish path, frozen hashes recompute.
The serious issues are measurement validity (dev/eval near-twins,
in-sample FP elimination), production-path divergence (benchmark stack
not wired in), stale review data, and one XSS regression in the
Sprint07 offline package.

## Legal verification vs software completion (separate fractions)

Legal verification (honest, low):

- Gate 0 criteria met **2/12** (3 partial, 7 unmet); Gate 0 OPEN
- Level A **0/500** pilot claims, 0 corpus
- Human validation **0/162** frozen, **0/156** authentic, **0/72** challenge
- Pilot-500 (Sprint07): supported 14/500, partially 247/500,
  awaiting 235/500, contradicted 2/500, outdated 2/500
- Graph edges verified 21/40 (candidate 19/40, verified treatment 0)
- Register official-primary 3/11 (pending 6/11, candidate 2/11)
- Counsel questions answered 0/14; permission drafts sent 0/5
- Civil coverage 5/118 chapters

Software (much higher, but mostly not in the user path):

- 139 tests collected across 17 Sprint01–07 test files
- Audited modules 9,389 LOC; **3,510 LOC eval-only** (benchmark03/04/06,
  retrieval_sprint05, verification_safeguards_sprint07, graph_sprint07 —
  no api/cli import); hybrid_v2 1,325 LOC mostly benchmark-only
- Production-wired: legal_rag + legal_graph + legal_verifier +
  legal_terminology + legal_embeddings via legal_engine_api;
  review_dashboard CLI-only

Software completion must not be read as legal verification.

## P1 findings

### P1-1 Benchmark dev/eval near-twins — dev tuning is not held-out
Exact normalised query overlap is 0 across all five sets (verified),
but dev and eval come from the same generator, templates, topic pools
and gold docs. Auth dev36: **8/36 are exact eval queries after stripping
the dev marker, 11/36 token-Jaccard ≥0.85** to an eval query (median
max-Jaccard 0.577). Benchmark160 dev36: 2/36 exact after stripping,
5/36 ≥0.85 (median 0.547). Dev gold docs are a subset of eval gold
(19/19 auth, 24/24 b160). Generators:
`lexagent/benchmark_sprint03.py:163-215` (dev suffix at :204),
`lexagent/benchmark_sprint06.py:279-288,351-380` (dev = eval templates
with prefix/word swap). Threshold/dictionary/variant selection on dev
therefore tunes on eval twins; eval scores overstate generalisation.
False-positive caution: leakage is template/topic level, not literal
copying — the "disjoint" claims in manifests are literally true and
substantively misleading.

### P1-2 Sprint07 FP elimination is in-sample
Safeguard lexicon is derived from the six auth-eval FPs
(`lexagent/verification_safeguards_sprint07.py:6-17`, caveat-fee/RBD
topics) and was narrowed after a first challenge run
(`:108-110` "first challenge run exposed this overreach").
Challenge72 was authored in the same module by the same lane.
FP 36→0 and 6→0 show fit to known failures, not a held-out FP rate.
Eval sets have also been re-measured every sprint 03–07 (adaptive
reuse). Error-driven design is legitimate; quoting these as
generalisation is not.

### P1-3 Benchmark stack not wired into production path
`lexagent/api.py:2025` installs legal_engine_api → legal_rag /
legal_verifier / legal_graph. No api/cli import of the Sprint03–07
benchmark/retrieval/safeguard/graph modules (3,510 LOC eval-only) or
hybrid_v2 retrieval/graph (941 LOC benchmark-only; only
`verification_guard_v2.check_saving_clause` is dynamically imported,
`legal_verifier.py:772`). `review_package_sprint06`,
`graph_sprint07`, `verification_safeguards_sprint07` and
`gate0_register` have zero production referrers (tests/CLI only).
Sprint03–07 retrieval/FP gains reach no user-facing path.

### P1-4 Review dashboard/package stale vs Sprint07 adjudication
`lexagent/review_dashboard.py:73-77` loads Sprint06 adjudication
candidates only; `scripts/review_package_sprint07.py:38`
`SNAPSHOT_HEAD="bfba072"`, queues awaiting 340 / partial 143 /
urgent 3 vs Sprint07 backlog awaiting 235 / partial 247 /
contradicted 2. 105 moved claims still appear awaiting; the new
contradicted claim is not urgent in the package. Snapshot is honestly
labelled — staleness is relative to head, not mislabelling — but
reviewer effort is misdirected and decisions attach to superseded
classifications.

### P1-5 Sprint07 offline package XSS (attribute/scheme)
`scripts/review_package_sprint07.py:317` `esc()` (textContent→innerHTML)
escapes `<>&` only, not quotes, and is used in attribute contexts
`href="…esc(e.url)…"`, `data-id`, `value="…esc(d.reviewer)…"`
(:324-345) with innerHTML rendering and no scheme allowlist.
Contrast Sprint06 builder and dashboard UI (textContent DOM +
https? allowlist). A crafted evidence URL (`javascript:` or quote
breakout) or imported reviewer text can break out in the shared
offline zip. Current committed URLs are https official links and
file:// limits impact, hence P1 not P0 — but it is a regression
from the Sprint06 builder (see P2-1: fixes don't propagate).

## P2 findings

- **P2-1 Duplication (conceptual, not copy-paste).** Three retrieval
  stacks (legal_rag 722 / hybrid_retrieval_v2 432 / retrieval_sprint05
  643), three graph modules (legal_graph 1306 / graph_rag_v2 509 /
  graph_sprint07 481), two terminology dictionaries (legal_terminology
  PA78/HI65 vs LEGAL_TRIPLES 164, 31 PA keys overlap), benchmark03/06
  share 10 function names (Jaccard 0.476), evaluate/mean/rankings in
  benchmark03/04/06, metrics duplicated safeguards:547/graph07, two
  review-package builders. Identical function bodies across modules:
  **0** (AST-hash). Risk is divergent fixes (P1-5, P2-5), not bloat.
  Consolidation must preserve frozen benchmark hashes.
- **P2-2 Dead code masked by tests.** Only 3 unreferenced functions
  (dashboard do_GET/do_POST/log_message — framework callbacks).
  Module-level production-unreachable LOC (P1-3) is the real measure;
  gate0_register validation never runs in a pipeline.
- **P2-3 CSV formula injection.** `review_dashboard.py:395`,
  `scripts/review_package_sprint07.py:242` and JS CSV exports write
  claim/note text verbatim; no `= + - @` prefix neutralisation.
- **P2-4 Dashboard audit limits.** Append-only by SQLite trigger only;
  DB file locally writable, no hash chain; reviewer free-text
  unauthenticated; `check_same_thread=False` (:474) + threading, no
  lock; negative Content-Length (:763) can block a thread;
  GET /api/export no CSRF (loopback Host only); CSP unsafe-inline
  (:660). Verified good: loopback bind refusal, Host/Origin checks,
  CSRF compare_digest, textContent UI, escaped HTML export,
  http(s)-only links, parameterised SQL.
- **P2-5 Injection quarantine regex-only, divergent.** Protected
  `lexagent/security.py:103-120` (inspected only): 10 patterns over
  text[:100000]. `hybrid_v2/hybrid_retrieval_v2.py:154-185`: separate
  7 patterns. Paraphrase/encoding bypasses both; verdicts can differ
  by stack. `injection_safe` = no known pattern, not safety proof.
  Quarantined chunks are excluded from FTS; no publication bypass found.
- **P2-6 Embed subprocess env.** `benchmark_sprint03.py:306` passes
  full non-proxy environment (incl. any API keys) to the embed venv
  python (:31 fixed home path, :309). No shell=True; helper is a repo
  constant; operator's own machine.
- **P2-7 Graph verified standard mixes.** graph_sprint06: 17 verified,
  only 9 from official-primary register docs (6 pending, 2 candidate,
  e.g. G0-GRAPH-006/007/010/013). Provenance cites separate official
  reads not reflected in register authenticity_status; Sprint07
  standard (verified only from official-primary) carries these 8
  unchanged. G0-GRAPH-013: heading-only fetch + court reproduction,
  qualified. Provenance is transparent; consistency is the issue.
  No treatment inferred from citation (verified treatment 0).
- **P2-8 Hash scope limits.** Register excerpt hashes 11/11 recompute
  but cover excerpt text only; Sprint04 byte-hash bytes were deleted,
  not recomputable; auth corpus 13/22 pending yet labelled
  `authentic_register_excerpt`; pilot500 manuscript source_sha256
  not recomputable from repo (verbatim test skips in CI); 320/500
  pilot claims have 0 evidence anchors, 184/284 anchors ledger-only.
  Scopes are honestly labelled in the data.
- **P2-9 Dictionary provenance unverifiable.** retrieval_sprint05
  :36-40 claims dev-only authorship; no dated source list in repo.
  Triples occur in b160 eval 135/164 (41 eval-only vs dev), auth eval
  39/164 (13 eval-only) — expected for general vocabulary over shared
  topics, so this is a provenance-evidence gap, not leakage proof.

## Verified good (evidence integrity & security)

- Secrets pattern scan (AWS/GitHub/Google/private-key/Slack/JWT/
  generic assignment, excl. tests/examples): **0 hits**; no values printed.
- SHA256 recomputed OK: benchmark160 manifest 4/4, auth manifest 3/3,
  graph_sprint06.json vs auth manifest, challenge72 1/1, Gate0
  excerpts 11/11, auth corpus text_sha256 22/22, register-substring
  20/20.
- Exact query overlap 0 across b160 dev/eval, auth dev/eval,
  challenge72 (all 10 pairs). Challenge vs eval near-dup ≥0.85: 0.
- `publication_allowed=false` in all checked manifests, pilot500
  500/500, graph edges, dashboard/package payloads; approve ≠ publish,
  no publish endpoint/action/CLI verb.
- No user-controlled path traversal in Sprint01–07 additions; zip
  entries fixed/generated names; no extractall, shell=True, eval/exec,
  pickle, verify=False, or 0.0.0.0 bind (grep hits were comments).

## Guard tests added

`tests/test_sprint08_audit.py` — 6 passed, 2 xfailed (proxy-cleared):
manifest/excerpt/corpus hashes, exact-overlap zero, publication
never allowed, dashboard loopback/URL guards; xfail documenting
P1-1 (dev/eval near-twins) and P1-5 (Sprint07 package escaping).
Remove xfail markers when those are fixed.

## Recommended order (for parent/owner decision, not done here)

1. Rebuild dev sets from disjoint topics/templates (or relabel all
   dev-tuned results in-sample) before quoting eval scores; freeze a
   genuinely held-out set authored blind to safeguards.
2. Wire safeguards/retrieval into legal_verifier path or explicitly
   de-scope them as research; stop counting eval-only LOC as product.
3. Point dashboard/package at Sprint07 adjudication; regenerate package.
4. Fix Sprint07 package esc()/scheme allowlist to Sprint06 standard.
5. Reconcile register authenticity with Sprint04 official reads;
   restate graph verified counts under one standard.
