# RC1 Release Candidate — Sprint10 Lane D (adapter / package / docs)

Date 2027-01-02 · Base head `9766a3b` on
`feat/agentic-hybrid-graphrag-integration` (PR #51) · Strict ₹0 ·
**no commit/push/merge/deploy/website modification/live API by this lane**
(coordinator integrates) · `publication_allowed=false` · **Gate 0 OPEN**
(2/12 met, 3 partial, 7 unmet, Sprint05 compliance pack) · **Level A 0** ·
human validation 0/500. RC1 here means an offline, reviewable candidate —
not a production release. Nothing in this document authorises deployment,
publication, bulk ingestion, paid services, or a live model call.

Lane D files only: `lexagent/civil_adapter.py` (new),
`tests/test_sprint10_civil_adapter.py` (new), review-package generation
files (below), `docs/REVIEW-PACKAGE-SPRINT08.md` (appendix), this doc.

## 1. Architecture

```text
                         ┌────────────────────────────────────────────┐
  Owner / reviewers ───► │ Offline review package (zip, iPhone)       │
  (Babbu, Sim)           │ scripts/review_package_sprint08.py         │
                         │ 20 batches × 25 · blank decisions          │
                         │ approve != publish · manifest SHA-256      │
                         └──────────────▲─────────────────────────────┘
                                        │ adjudication snapshot (in-repo)
  Authorized manuscripts                │
  Ch65/75-78 (local, read-only)         │
          │                             │
          ▼                             │
  ┌───────────────────────────────┐     │
  │ lexagent/civil_adapter.py     │─────┘  chapter verification,
  │ isolated, read-only, no DB,   │        paragraph evidence,
  │ no network, no website import │        discrepancies, draft
  └───────────────────────────────┘        corrections, review queue
                                           (records only, never publishes)

  Production-path runtime (Sprint09, other lanes — unchanged by Lane D):
  api.py:create_app ─► legal_engine_api ─► runtime_pipeline facade
    ─► expansion ─► HybridLegalRAG (BM25/TF-IDF/dense fail-closed)
    ─► citation rerank ─► selective graph ─► FP safeguards
    ─► IndependentLegalVerifier (deterministic default, no live LLM)
    ─► draft correction (pending_owner_review) ─► human review queue
    ─► legal_runtime_audit (query SHA-256 only)
  No publish endpoint exists. Missions route still uses the pre-existing
  verifier/router proposer — migrating it is an owner decision (§8).
```

Civil adapter (`lexagent/civil_adapter.py`, new): isolated read-only
adapter over the five owner-authorized compiled manuscripts
(Ch65, Ch75–Ch78) and the latest in-repo Pilot-500 adjudication snapshot
(auto-discovered; Sprint09 at base head, later sprint when the legal lane
lands it). Chapter verification, paragraph evidence (exact verbatim
location, containing-paragraph line span + SHA-256, line-drift detection),
discrepancy list (verbatim-not-located, line-drift, contradicted/outdated,
correction-missing-evidence), draft corrections (evidence-linked or
missing-evidence warning), urgent-first human-review queue with blank
decisions, and `validate_decision()` which refuses any `publish` action
and persists/publishes nothing. Fail-closed: unauthorized chapter,
path escaping the manuscript root, non-manuscript input, or a snapshot
claiming `publication_allowed=true` / Gate 0 closed / Level A > 0 is
refused. It imports nothing from the API/website/runtime stack, opens no
database (no Civil–Criminal DB connection), makes no network/live call,
and writes nothing — manuscript hashes are unchanged after a run
(test-proven). Website untouched.

Local E2E (2027-01-02, `python -m lexagent.civil_adapter`, ₹0): 500/500
claims located exactly in the manuscripts; draft corrections 14, of which
5 evidence-linked and 9 carrying the missing-evidence warning (counts
follow the snapshot present at run time — Sprint10 legal data was in the
working tree; committed Sprint09 snapshot: supported 14 /
partially-supported 308 / awaiting-human-review 171 / contradicted 2 /
outdated 5). One line-drift discrepancy was surfaced by the adapter
(recorded vs found line) for human review; no text was altered.

## 2. Runtime matrix

| Surface | Runtime | Entry | Live model | Cost | Status |
|---|---|---|---|---|---|
| API (local) | Python ≥3.11 (Docker 3.12-slim), FastAPI/uvicorn | `lexagent.api:app`, port 8090 | Deterministic default on legal-engine verify; router proposer exists on missions route | ₹0 local | Candidate only, not deployed by Lane D |
| Legal runtime | In-process facade | `runtime_pipeline.LegalRuntimePipeline` | No (deterministic) | ₹0 | Sprint09 integrated |
| Dense embeddings | Optional `fastembed` extra, fail-closed to subword | `legal_embeddings` adapters | Local model only, opt-in | ₹0 | Not default; nothing downloaded by Lane D |
| Civil adapter | Stdlib only | `python -m lexagent.civil_adapter` | No | ₹0 | New, read-only |
| Review package | Stdlib builder → offline HTML/JSON/CSV zip | `scripts/review_package_sprint08.py` | No | ₹0 | Coordinator regenerates final zip |
| Review dashboard | Loopback-only local server, hash-chained audit | `lexagent/review_dashboard.py` | No | ₹0 | Local runtime |
| CI | GitHub Actions `ci.yml` (+ manual dispatch) | PR/push gates | No generation | ₹0 free tier | Existing |
| Cloud workflows | `chief-cloud-agent.yml`, daily/weekly crons, `staging-verify.yml` (manual) | GitHub Actions | **Carry `GEMINI_API_KEY` secrets** (see §4 P1) | ₹0 claimed, billing unverified | Paused/owner-gated; not run by Lane D |
| Container | `Dockerfile` (non-root, `FREE_TIER_ONLY=true`, preview off), `render.yaml` free-tier template | uvicorn | No | ₹0 template | **Proposal only — not executed** |
| PR #52 workflow | `.github/workflows/phase1-live-activation.yml` (Antigravity, draft) | `workflow_dispatch` + WIF | Would call Gemini if dispatched | ₹0 claimed | **Not merged/dispatched; §7** |

## 3. Security

Existing controls (unchanged by Lane D; `docs/SECURITY-MODEL.md`):
owner bearer auth (constant-time), preview read-only, SSRF allowlist +
DNS checks + TLS verify always, prompt-injection regex quarantine with
`<untrusted_data>` wrapping, credential redaction, path confinement
(`security.py`/`config.py`/`firestore.rules` edit-blocked), shell=False +
executable allowlist, append-only hash-chained `execution_events`,
free-tier-only billing guard, browser hardening headers. Review surface:
dashboard hash-chained decisions, thread lock, Content-Length limits,
export CSRF checks, CSP; package JS `esc()` (quotes escaped), https-only
evidence hrefs, CSV formula-injection guards (Sprint06/07/08 builders +
dashboard), per-file SHA-256 manifest, blank decisions, approve != publish.

Lane D additions: adapter fail-closed scope checks (above), correction
traceability/warning in every package surface, stale Gate 0 summary
removed from generated packages, dynamic sprint labelling/storage key
(no decision-store collision across snapshots).

Known security residuals: injection/PII guards are regex-only (P2-5);
reviewer identity in dashboard/package is unauthenticated free text
(loopback/offline only); dashboard CSP retains `unsafe-inline` (static
HTML outside lane files); hash chains are tamper-evidence, not
tamper-proofing; embed subprocess inherits full environment (P2-6,
proposal only). No secret was read, printed, or moved by this lane.

## 4. P1 / P2 register (carried, honest status)

Source: `docs/AUDIT-SPRINT09-FINDINGS.md` at base head, updated for Lane D.

| ID | Item | Status |
|---|---|---|
| P1-1 | Benchmark dev/eval near-twins; dev-tuned results overstate generalisation | **Retained** (benchmark lane) |
| P1-2 | FP elimination in-sample; fresh challenge FP3/FN1 (Sprint09), zero target missed, human validation 0 | **Retained as caveat** |
| P1-3 | Benchmark stack not wired into production path | **Repaired Sprint09** (runtime facade); eval modules retained for frozen-hash reproducibility; `reliability_sprint09` safeguards are the next runtime-import candidate |
| P1-4 | Dashboard/package stale snapshot | **Resolved** (latest-snapshot loading; Lane D: dynamic labels + fresh Gate 0 summary) |
| P1-5 | Package XSS (attribute/scheme) | **Resolved** (esc + https allowlist, all builders) |
| P1-6 | Live-model path: missions route router proposer + cron workflows carrying `GEMINI_API_KEY`; Gemini free-tier/billing binding unverified (self-attestation not bound to key/project) | **Retained — production blocker** (§8). No live call authorised without verified billing safeguards, credential binding, separate owner approval; mocked/deterministic never counts as live |
| P2-1 | Duplication (3 package builders, retrieval/graph stacks) | Inventoried, retained; shared-module consolidation proposed, frozen hashes untouched |
| P2-2 | Dead/production-unreachable code | Inventoried, retained |
| P2-3 | CSV formula injection | **Resolved** incl. Sprint06 JS residual (Lane D) |
| P2-4 | Dashboard audit limits | Mostly resolved; residuals in §3 |
| P2-5 | Injection quarantine regex-only | Retained (protected files) |
| P2-6 | Embed subprocess env pass-through | Proposal only (benchmark lane) |
| P2-7 | Graph "verified" standard mixes carried edges | Documented, retained; do not quote verified fraction as single-standard |
| P2-8 | Hash scope limits (excerpt-only, non-recomputable source hashes) | Documented, retained |
| P2-9 | Dictionary provenance undated | Retained (retrieval lane) |
| P2-10 | Correction traceability: 9/14 draft corrections have no primary-evidence anchor in snapshot | **Surfaced, not resolved** (Lane D warning everywhere); resolution needs legal-lane primary evidence + human review |

## 5. Legal coverage

- Corpus under review: Pilot-500 verbatim claims, 100 each from
  Ch65/75/76/77/78 compiled manuscripts. Committed Sprint09 snapshot:
  supported 14 / partially-supported 308 / awaiting-human-review 171 /
  contradicted 2 / outdated 5; 14 draft corrections (draft-only, never
  applied). Anchor match = maximum partially-supported; `supported`
  requires proposition-level evidence + human review; 0 promoted by
  Lane D. (Sprint10 legal lane may move awaiting→partial; coordinator
  inserts final counts in §6.)
- Human review: **0/500 claims, 0/14 corrections** approved. PA
  explanations are Muse-drafted, pending Sim sign-off — not manuscript
  text, not language-signed. Ch65 legal sign-off remains subject to Sim.
- Gate 0 **OPEN** (2/12, 3 partial, 7 unmet): counsel Q01–Q14 unanswered,
  five permission drafts UNSENT, silence is not permission. No bulk
  ingestion, publication, commercial use, or official-verified (Level A)
  labelling — **Level A 0**.
- Known gaps (honest abstain): Punjab fee schedules not located (no
  figures invented), PLRA/Registration-deposit/Special Marriage Act
  section text, BNSS s.96 operative text, Bankers commencement Gazette
  PDF; specimen/MCQ/checklist/practice lines excluded from anchor moves.
- Adapter verification is manuscript-location evidence only; it is not
  legal verification and promotes nothing.

## 6. Benchmarks — coordinator to complete

Lane D deliberately does not fill RC1 numbers (parallel lanes own them;
any number here must come from a frozen, dated run at the integrated
head, with human-validation denominator stated).

| Metric | RC1 value | Run / frozen set | Human validation |
|---|---|---|---|
| Fresh challenge FP / FN | FP30 / FN3 (Hybrid & +Graph; zero-unsupported NOT met) | Sprint10 frozen 162, sha256 005ac7fe, single eval | 0/162 |
| Correct abstention | 0.6296 | Sprint10 frozen 162 | — |
| Retrieval R@1 / MRR (hybrid, +graph) | 0.8765 / 0.9234 (graph delta 0) | Sprint10 frozen 162 | — |
| Pilot-500 counts (final snapshot) | supported 14 / partial 317 / awaiting 162 / contradicted 2 / outdated 5 | Sprint10 adjudication | 0/500 |
| Draft corrections (linked / warning) | 15 legal total; package carries 14 (5 linked / 9 warning), new CH75-N003 in legal data | Sprint10 | 0/15 |
| Full test suite at integrated head | see Sprint10 report (coordinator run) | `.venv/bin/pytest -v` + `lexagent.cli verify-audit` | — |
| Package zip bytes / SHA-256 | 547049 / ad4cc59d03514a8d3eea48ed470ac73e0dea66a063241d319e76f28bbbff9c08 | `LEXAGENT_REVIEW_SNAPSHOT=latest` | — |

Prior context only (not RC1): Sprint09 fresh 162-query challenge FP3/FN1,
correct abstention 0.9630, human validation 0/162; Sprint08 challenge
FP17. Dev-set results are in-sample per P1-1 and must be labelled so.

## 7. PR #52 compatibility (Antigravity, read-only file list)

Method: GitHub connector `pull_request_read` `get_files` list only —
18 files, no patch review, nothing modified. PR #52 is draft
`feat/live-agent-cloud-readiness` at `393b781c3d4f`, based on our branch
at `25d05cc` (Sprint08), i.e. behind base head `9766a3b` by the Sprint09
commits (28 files). It adds `.github/workflows/phase1-live-activation.yml`
(WIF workflow), `lexagent/phase1_activation.py`,
`scripts/phase1-wif-runner.py`, five `docs/SPRINT-A0*.md`, four test
files; modifies `frontend/api.js`, `lexagent/api.py`, `lexagent/chief.py`,
`lexagent/cloud_worker.py`, `lexagent/model_router.py`, `lexagent/queue.py`.

Compatibility assessment:

- **No file overlap** with Lane D files (civil adapter, package builders,
  RC1 docs) and **no textual overlap** with the 28 files changed
  `25d05cc..9766a3b` — a rebase/merge is likely textually clean. That is
  not a safety finding.
- **Semantic risk is the blocker**: PR #52 predates the Sprint09 runtime
  facade/deterministic-default verify path. Its `api.py`/`chief.py`/
  `model_router.py`/`queue.py` changes must be re-reviewed against
  `runtime_pipeline` safeguards (FP downgrade, selective graph, audit,
  draft-correction) to prove the live path cannot bypass them, and
  against P1-6 (billing/credential binding, cron `GEMINI_API_KEY`).
- The WIF workflow must not be dispatched, and its expected-SHA binding
  (per task context) means any dispatch target must be the exact
  re-reviewed integrated head — never the stale `25d05cc` base. Protected
  environment, branch restriction, readiness reset, and rollback must be
  verified on the integrated branch before any owner decision.
- Gate 0 OPEN / Level A 0 / `publication_allowed=false` apply to PR #52
  equally: a successful synthetic smoke call would prove connectivity
  only, not legal verification, and authorises no publication.
- Recommendation: coordinator rebases PR #52 onto the integrated RC1
  head in a draft branch, re-runs its tests plus the full suite, and
  holds merge/dispatch for Babbu's separate explicit approval. Lane D
  made no change to PR #52.

## 8. Production blockers (all must clear before any production step)

1. Gate 0 closure: counsel opinion Q01–Q14, permission position per
   source, Babbu+Sim sign-off criterion — currently OPEN 2/12.
2. Human legal review: 0/500 claims, 0/14 corrections; Sim PA sign-off
   outstanding; 9 corrections missing primary evidence (P2-10).
3. Level A 0: no official-verified labelling or publication.
4. Live-model governance (P1-6): verified ₹0 billing safeguards bound to
   the actual key/project, credential binding, separate owner approval
   per activation; cron workflows carrying `GEMINI_API_KEY` reconciled
   with the paused/manual-only position; missions-route proposer decision.
5. Benchmark honesty: P1-1 dev rebuild or in-sample labelling; P1-2 zero-FP
   target missed; human validation of challenge sets.
6. PR #52 rebase + semantic re-review (§7) before any merge/dispatch.
7. Owner-retained decisions: merge, deployment, paid spending, admin,
   DB migration, public legal publication, data licensing, deletion —
   none delegated to this lane or RC1.
8. Professional-conduct position for commercial operation (advocate)
   resolved before payments/commercial launch.

## 9. Rollback + deployment proposal — NOT EXECUTED

Proposal only; Lane D executed none of it and no step is authorised by
this document.

Deployment proposal (if Babbu later approves, in order): (1) coordinator
integrates lanes on the draft branch, full suite + `verify-audit` green
at exact head, package regenerated and hash-recorded; (2) Babbu reviews
RC1 + §6 numbers + PR #52 disposition and gives explicit written
approval naming scope; (3) deploy only the deterministic runtime
(`FREE_TIER_ONLY=true`, preview off, real dispatch off, no live key in
environment) to the free-tier template target with health check
`/api/health`; (4) smoke-test read-only endpoints, confirm
`publication_allowed=false` surfaces and no publish route; (5) announce
nothing publicly — Gate 0 still governs content.

Rollback proposal: keep the previous known-good image/commit pinned;
on any failed health/auth/audit check, stop the service, revert to the
pinned commit (no DB migration in RC1, so no data rollback; audit DB
preserved read-only for inspection), revoke any token issued for the
attempt, reset any readiness variable to false, and record the incident
in the development register. For PR #52/WIF specifically: remove IAM
bindings first (immediate effect), then delete service account/role/pool
per its own rollback procedure — only under owner approval. Manuscript
and website state need no rollback: Lane D never modified them.

## 10. Lane D verification

`env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY
.venv/bin/python -m pytest tests/test_sprint10_civil_adapter.py
tests/test_sprint08_review_package.py -q` — see coordinator report for
exact count at integration (parallel lanes dirty in the same tree; full
suite is the coordinator's integration step per AGENTS.md, together with
`.venv/bin/python -m lexagent.cli verify-audit`).
