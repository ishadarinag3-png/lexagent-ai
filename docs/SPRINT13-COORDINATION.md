# Sprint13 Lane D — Coordination: PRs #51/#52/#54/#55 + Preflight Run Review

Date: 2027-01-02 · Read-only inspection via GitHub connector (account
`b3e6a286c82b42658b91ff1de757fffb`): PR get/files/comments/check-runs and
file contents at head refs. **Nothing merged, modified, commented on or
dispatched by this lane.** No secrets read or reproduced; project numbers,
service-account and provider identifiers from the workflow are deliberately
not repeated here. Live activation remains **ChatGPT-owned**; the
`colab_embeddings.py` conflict remains **Antigravity-lane** (report only).

## 1. Stack state (verified 2027-01-02)

All four PRs are open drafts, none merged. #52/#54/#55 are all based on the
PR #51 branch head, so this is a stack, not four independent PRs.

| PR | Head | Base | Files | Mergeable | Checks (head) |
|---|---|---|---:|---|---|
| #51 Hybrid RAG+GraphRAG Sprints 01–10 | `c190d54` | `feat/legal-engine-real-ai-sprint` @ `6001b60` | 232 (+183,459/−37) | clean | test-and-audit success, run 53251406289 |
| #52 Live-agent cloud readiness / Phase 1 | `aea7342` | PR #51 branch @ `c190d54` | 25 (+4,997/−56) | unstable | test-and-audit success 53302920076; **phase1-preflight success 53306144177; phase1-live skipped** |
| #54 Sprint 11 reliability/RAG/Graph | `090f782` | PR #51 branch @ `c190d54` | 16 (+18,930/−24) | unstable | test-and-audit success 53309065654 |
| #55 Master research + RRF parity (this branch) | `4ea6804` | PR #51 branch @ `c190d54` | 8 (+864) | unstable | test-and-audit success 53320678980 |

Comments on all four PRs: **none** (empty). "Unstable" with green checks
means mergeability is not clean against the base as GitHub currently sees
it — treat every merge below as rebase + fresh CI, never a button merge.
PR #52's body is stale: it cites head `bf4786f` and older CI, while the
actual head is `aea7342`; body/head sync is owed by its owner (ChatGPT lane)
before any review relies on the body.

## 2. Overlaps, duplicates, regression risks

Pairwise file overlap among #52/#54/#55 (from PR file lists):

- **#52 ∩ #54 = exactly one file: `lexagent/colab_embeddings.py`** — added
  independently in both, with different content (blob SHA `b5da8306…` on
  #52 vs `6c37e3f3…` on #54). This is the known conflict. Surrounding
  duplication: #52 adds `docs/COLAB-GPU-EMBEDDING-CHECKPOINT-GUIDE.md` +
  `tests/test_colab_embeddings_checkpoint.py`; #54 adds
  `docs/SPRINT11-COLAB-DRIVE-GUIDE.md` + `scripts/colab_benchmark_embeddings.py`
  (no checkpoint test). Both claim stdlib-only WAL-safe Drive checkpoints
  with SHA-256/integrity check and `publication_allowed=False`. **Resolution
  is Antigravity's**: pick one implementation as canonical, port the other
  PR's tests/script/guide onto it, delete the duplicate — do not merge both
  and do not let merge order silently choose.
- **#52 ∩ #55 = none. #54 ∩ #55 = none** at file level. Semantic overlap
  remains: #54 rewires `lexagent/runtime_pipeline.py` (query expansion v3,
  reliability v3 layer, multi-hop evidence) and `lexagent/legal_engine_api.py`
  (chunk-ID aliasing vs PII regex); #55 modifies `lexagent/legal_rag.py`
  (opt-in RRF fusion, linear default) + adds `lexagent/fusion.py`. Combined,
  retrieval behaviour is the product of both — regression risk is in the
  combination, not in a textual conflict.
- Versus #51 (sequential, since #52/#54/#55 sit on its head): #52 modifies
  `scripts/confirm-free-gemini.py` (added in #51 — the credential/billing
  gate, see §3); #54 modifies `lexagent/legal_engine_api.py` and
  `lexagent/runtime_pipeline.py` (both from #51); #55 modifies
  `lexagent/legal_rag.py` (from #51). No conflict if #51 lands first;
  landing any of #52/#54/#55 without #51 is not coherent.
- #52-only risk surface: `.github/workflows/phase1-live-activation.yml`
  (workflow registration — note its jobs only run on
  `refs/heads/review/controlled-civil-activation-20270101`, owner actor,
  attempt 1), `lexagent/chief.py`, `cloud_worker.py`, `queue.py`,
  `model_router.py`, `phase1_activation.py`, `api.py`, `frontend/api.js`.
  This is the live-activation/security lane; highest blast radius.
- #54-only risk: reliability v3 is additive over frozen Sprint09/10, but it
  changes runtime decisions (downgrade-only must be re-proven after rebase);
  Sprint 11 challenge FP13/FN1, graph delta 0.0 — no promotion implied.
- Sprint13 Lane D files (this lane, uncommitted on #55's branch):
  `lexagent/backlog_sprint13.py`, `tests/test_sprint13_backlog.py`,
  `docs/SPRINT13-LEGAL-BACKLOG.md`, `docs/SPRINT13-COORDINATION.md` —
  overlap with nothing in #51/#52/#54.

## 3. Independent sanitized review — run 53306144177

What it was: a `workflow_dispatch` run of the Phase 1 controlled-activation
workflow attached to PR #52's head checks. Jobs: **phase1-preflight —
success** (2027-01-02 13:49:23–13:49:31 UTC, ~8s) and **phase1-live —
skipped**. The immediately prior dispatch (run 53303511894, 13:24 UTC) had
preflight **failure**, live skipped — consistent with the parent report of a
replacement key being installed between the two runs, though no comment,
receipt or log visible through the connector proves a rotation occurred.
PR #52 has no comments; the redacted receipt artifact and job logs are not
readable through the connector's read tools, so this review is check-run
conclusion + workflow/runner code at head `aea7342`, not a receipt read.

What success proves (code-path inference: the runner exits non-zero on any
blocker, so a green step means every check below passed at that time, on
that SHA, with the then-configured secret/variables):

- Dispatch gates held: owner actor, attempt 1, `mode=preflight`, exact
  40-char expected SHA matching the checked-out SHA, pinned project/model/
  WIF provider/service-account variable values as coded.
- WIF exchange produced a short-lived (300s) read-only Google credential
  (cloud-platform.read-only + cloud-billing.readonly scopes).
- **Credential binding verified**: `verify_binding()` looked the configured
  Gemini API key up via the API-keys lookup endpoint and confirmed its
  parent is the pinned project; the key itself was never printed.
- **Billing-disabled verified at run time**: billing info for the pinned
  project reported billing not enabled and no billing account linked.
- **Model metadata verified with that key**: metadata GET for the pinned
  model returned the expected model name with `generateContent` among
  supported methods.
- **Zero generation**: preflight mode makes no generation request
  (0 tokens, ₹0 by construction); phase1-live was skipped, so no live
  agent call occurred in this run. Live-LLM remains **0/21**.

What it does **not** prove:

- That the key is a "replacement" (no rotation evidence visible), its
  restrictions (API/referrer/IP), or that it will still be valid/bound later.
- Remaining free-tier quota (the runner itself notes RPM/RPD/TPM cannot be
  read via API on an unlinked project) or that a live call would succeed.
- That billing will stay disabled/unlinked, or anything about any other
  project, key, agent or workflow (including the three cron workflows
  previously flagged as carrying a Gemini key).
- Readiness-flag state (`LEXAGENT_PHASE1_READY` / authorized-SHA variables
  are not visible here), owner approval for a live run, or safety of any
  SHA other than the one dispatched. A preflight on the final integrated
  SHA is still required before any live dispatch.

**Credential-blocker update (only this much changes):** the earlier P1
"Gemini free-tier asserted, self-attestation unbound to key/project" is now
**answered for the pinned project/model/key as configured on 2027-01-02**:
binding + billing-disabled were machine-verified in a zero-generation
preflight, not merely attested. Everything else stays blocked: no live
call without Babbu's separate owner approval, readiness variables set for
the exact final SHA, fresh preflight on that SHA, and ChatGPT-lane
ownership of activation. This lane recommends no dispatch and made none.

## 4. Reconciliation plan (read-only proposal — do NOT merge on this doc)

Owner decisions (Babbu) gate every step; draft status and
`publication_allowed=false` throughout; ₹0; no deploy.

1. **#51 first**, into its base branch (not main), after owner review of
   the 232-file Sprint 01–10 stack. Everything else is based on its head.
2. **#55 second** (smallest, opt-in RRF with linear default; include the
   Sprint13 Lane D files once committed by the parent lane). Rebase onto
   post-#51 base, fresh CI, confirm fusion default unchanged.
3. **#54 third**: rebase, re-run full tests + Sprint 10/11 challenge
   regression (FP is the primary endpoint; do not tune on challenge),
   re-prove downgrade-only reliability and PII-alias behaviour in
   combination with #55's fusion change.
4. **#52 last, ChatGPT-owned**: Antigravity resolves the
   `colab_embeddings.py` duplication first (canonical implementation +
   ported tests); sync PR body to actual head; security re-review of
   chief/queue/model-router/workflow changes; fresh zero-generation
   preflight on the final integrated SHA; live dispatch only on Babbu's
   separate approval with readiness variables bound to that SHA, and
   mandatory readiness reset afterwards.
5. At each step: exact-head CI green, test count recorded, no silent
   file drops (especially the duplicate colab guide/test/script), and
   counts in docs updated from evidence, not copied forward.

If #52 must land before #54 for activation reasons, the colab resolution
inverts (canonical = #52's, #54 drops its copy and ports its benchmark
script) — but the security-review and fresh-preflight gates do not move.
