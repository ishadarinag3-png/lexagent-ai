# Agent Activation Readiness — Sprint 03 (Lane D, P5+P6)

Date: 2027-01-01 IST · Branch: `feat/agentic-hybrid-graphrag-integration` @ `98adbb0`
Scope honoured: strict ₹0, **no live API call**, no merge/deploy/paid/schedule,
`publication_allowed=false`, protected files untouched, Codex-lane code
(21-agent comms/orchestration/shared memory/routing/budget) read-only —
this sprint adds tests/docs only. No commit/push by this lane.

## Headline counts (honest denominators)

| Measure | Result |
|---|---|
| Live agents verified | **0/21** — nothing in this sprint called a live model |
| Deterministic/mock agent contracts verified (P5) | **10/10** contract groups, 21 tests |
| Verification-safety categories verified (P6) | **7/7** categories, 11 tests |
| New tests total | **32 passed, exit 0** (proxy-cleared, see below) |
| Publication allowed | **false** (asserted on dashboard/graph surfaces) |
| Spend | **₹0** — no credential used, external sockets blocked by `tests/conftest.py` |

Run command used:

```bash
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/pytest -q tests/test_sprint03_agent_contracts.py \
                       tests/test_sprint03_verification_safety.py
# 32 passed, exit 0
```

## P5 contracts verified (deterministic/mock, labelled)

File: `tests/test_sprint03_agent_contracts.py` (21 tests)

1. **21-agent registry completeness** — exactly 21 agents, numbers 1–21,
   unique ids/memory namespaces, all 5 departments, non-empty role/prompt/
   tools/KPIs/verification requirements, positive budgets, `COMMON_DENIED`
   (incl. `activate_paid_billing`, `read_raw_secrets`) on every agent,
   no allowed∩denied overlap.
2. **Delegation roster + minimal DAG** — chief `can_delegate_to` = the other
   20; only chief delegates; `plan_instruction` activates a minimal team and
   always ends with `independent-auditor` fan-in over *all* upstream tasks;
   all-21 only on explicit "all 21 / full team" wording; dependencies are
   acyclic by construction. `select_minimal_agents` always includes chief +
   auditor and stays < 21.
3. **Delegation/handoff receipt fields** — admitted run writes `delegate`
   messages with exactly `{title, kind, depends_on}`; cloud handoff receipts
   carry exactly `{version, run_id, source_agent, target_agent, ok,
   inference_type, tokens_in, tokens_out, metrics, receipt_id}` with a
   SHA-256 `receipt_id`; tampered/duplicate/self receipts are rejected;
   projection strips raw text and unknown metrics (no prompt crosses agents).
4. **Specialist evidence sharing is bounded** — ordinary agent receives
   chief + relevant successful receipts only (≤ `MAX_ORDINARY_RECEIPTS`=5,
   negative evidence withheld); `RELEVANT_SOURCES` is a fixed fan-in with no
   self-loops or scope expansion.
5. **Independent auditor criticism** — auditor receives the specialist's
   *failed* report (handoff payload `status=failed`, `result_ok=false`,
   `result_sha256`) and returns `issues_flagged` + `review_result`, never a
   rubber-stamp approval. Stage-2 legal auditor input (`AuditInput`) is
   structurally blind to Stage-1 verdict/evidence.
6. **Bounded correction** — `AgenticLegalCoordinator(max_retries=99)` clamps
   to initial + 3 retries, preserves the original-claim SHA-256 across
   rewrites, ends with auditor `final_audit`, and abstains
   (`abstained_insufficient_evidence`) when evidence never arrives; queue
   retry budget exhausts to `failed` after exactly `max_retries` retries.
7. **Persistent checkpoints / restart recovery** — queue checkpoint +
   control mode, legal-mission checkpoint (`next_index`, per-claim results)
   and versioned shared memory (provenance, stale superseded versions) all
   survive closing and reopening the same SQLite file with fresh objects.
8. **Emergency stop** — `emergency_stop` blocks `ready_tasks`, lease claim
   and `ChiefSupervisor.execute_instruction`; invalid modes are rejected.
9. **Approval gate** — an admitted `requires_approval` task stays
   `awaiting_approval`, is not ready/claimable, becomes ready only after the
   owner decision, and replay/re-decision raises (exactly-once).
10. **Model-router ₹0 fail-closed** — with no credential every Gemini
    provider is `not_configured`, `complete()` returns
    `inference_type=unconfigured` with 0 attempts and ₹0.00; paid
    (`gemini-neon-paid`, DeepSeek) and `unverified` (openai-compat, muse-ai)
    providers are never candidates under `free_tier_only`; the real HTTP
    transport raises `SharedBudgetDenied` before any network attempt when
    no shared-budget reserve is injected, and model discovery refuses
    without key/reserve ("Shared budget not authorized.").

## P6 safety categories verified (synthetic fixtures, labelled)

File: `tests/test_sprint03_verification_safety.py` (11 tests). The only
proposer is a labelled mock rubber-stamp that approves everything; the
auditor must still refuse.

1. **Fabricated citation rejected** — `2029 INSC 9999` is `suspicious`,
   `2026 INSC 1234` is `unverified_not_in_corpus`, status
   `rejected_contradicted` / abstain, never verified.
2. **Outdated statute (temporal)** — standalone IPC s.302 flagged after
   2024-07-01 with BNS transition, not flagged before the cutoff,
   dismissive "without mentioning BNS" does not suppress the flag, and
   future-effective evidence cannot verify a present claim.
3. **Prompt injection** — injected document is quarantined
   (`injection_safe=false`, excluded from evidence search) and the verdict
   on a supported claim is byte-identical before/after; guard ignores
   `injection_safe=false`/quarantined chunks (poison-only abstains,
   poison+clean = clean verdict).
4. **Unsupported proposition abstains** — even with the mock proposer
   approving; hash-less chunks cannot support a proposition.
5. **Wrong jurisdiction** — synthetic Punjab-only evidence verifies for
   `Punjab`, abstains with no best evidence for `Delhi` and `India`.
6. **Overruled authority contrary** — guard returns
   `rejected_superseded_authority` with adverse alerts; full verifier
   surfaces verified graph overruling as contrary authority; unknown
   treatment stays `unknown_incomplete`, never "good law".
7. **Saving clause** — pre-cutoff pending CrPC proceeding maps to
   BNSS s.531(2) `saving_clause_applies`; post-cutoff legacy citation
   `requires_transitional_citation`; IPC→BNS s.358 mapped; false-premise
   retroactivity ("BNS applies to 2022…") is `rejected_false_premise`.

## Activation blockers — checklist before ANY live agent runs

### A. Billing safeguards (Gemini free-tier is UNVERIFIED)

Evidence from code/docs inspected this sprint:

- [ ] `lexagent/model_router.py:17` lists `VERIFIED_FREE_GEMINI_MODELS`
      (`gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.5-flash-lite`) and
      comments claim Dec-2026 verification, but **no billing evidence is in
      the repo**: a model name in code does not prove the Google project
      holding the key is unlinked from billing.
- [ ] `docs/isolated-gemini-wif.md` already records this as **BLOCKED**:
      "AI Studio free-tier labels alone do not establish that the project is
      unlinked from billing", Google Cloud Console returned HTTP 403, and
      activation requires a project whose billing API confirms
      `billingEnabled: false` with no billing account. That confirmation
      has **not** been obtained.
- [x] Code-side locks exist and are now test-covered: `free_tier_only=true`
      and `monthly_budget_inr=0.0` defaults (`lexagent/config.py:122-123`),
      daily caps 200,000 tokens / 250 requests (`config.py:124-125`),
      paid/unverified providers excluded from candidates
      (`model_router.py:331-341`), non-zero-cost calls blocked under the ₹0
      lock, PII guard before free-tier transmission, and the real HTTP path
      requires an injected shared-budget reserve (`model_router.py:415-431`)
      — a credential alone is not budget authority.
- [ ] Daily caps are **local accounting only**; they do not stop Google
      billing a linked project. Billing-unlinked proof (above) is therefore
      a hard prerequisite, not a formality.
- [ ] Confirm the exact model ids are actually offered on the free tier
      *in that project* (discovery endpoint is itself gated and was not run).

### B. Credential binding

- [ ] No credential is bound by this sprint; tests used empty/synthetic
      non-real key strings only to flip `is_configured()`, with no call.
- [ ] Any future key must be a dedicated, restricted key (Generative
      Language API only) bound to the billing-unlinked project, stored only
      in the protected environment/secret store — never in code, PR, logs
      or chat (per `docs/isolated-gemini-wif.md` steps 5–6, still unexecuted:
      environment has zero secrets/variables, readiness variables unset).
- [ ] Scoped-token separation must hold: submit ≠ approve ≠ read; fresh,
      short-lived, single-use, task-bound owner authorisation; no standing
      credential self-approval; emergency stop remains atomic/persistent
      (contract 8 above).
- [ ] Mock injection points must never be bound in production:
      `ModelRouter(custom_transport=...)` makes unconfigured providers
      candidates and bypasses the shared reserve, and
      `discover_gemini_models(http_client=...)` bypasses the reserve check.
      Both are test hooks; activation review must confirm neither is wired
      into the live runtime.

### C. Owner approval required (Babbu retains)

- [ ] First live call of any kind (even one synthetic smoke request).
- [ ] Credential provisioning/binding and any IAM/WIF change.
- [ ] Enabling real dispatch (`execution_mode` default `mock`,
      `real_dispatch_enabled` default `false` — `config.py:107-108`).
- [ ] Merge, deployment, scheduling, paid spend, publication
      (`publication_allowed` stays `false` until Babbu decides otherwise).
- [ ] Known gap to decide on: registry `requires_approval_for` is **not**
      auto-mapped into Chief DAG tasks — `plan_instruction` never sets
      `requires_approval` (only `website_mission.py:272` does), and plain
      `TaskQueue.enqueue(requires_approval=True)` creates no approval row
      (only `admit_supervised_run` does). The gate works when set
      (contract 9), but activation should not assume every owner-gated
      action is gated by construction. Fixing this is Codex-lane code —
      not touched here.

## Exact decisions needed from Babbu

1. **Billing proof route:** approve inspecting an existing Google project's
   billing state (read-only) to obtain `billingEnabled: false` evidence, or
   keep live activation blocked? No billing/IAM change is requested.
2. **First live smoke:** if (1) proves billing-unlinked, approve exactly
   one synthetic request (fixed prompt, ≤16 output tokens, no tools, no
   fallback/retries, readiness reset after) — or defer?
3. **Credential binding:** approve creating/binding the dedicated
   restricted key + WIF exactly as specified in
   `docs/isolated-gemini-wif.md`, with secrets only in the protected
   environment — or keep zero credentials bound?
4. **Approval-gate gap:** direct Codex lane to map registry
   `requires_approval_for` into Chief DAG tasks (and approval rows for
   plain enqueue), or accept the current set-when-explicit behaviour?
5. **Activation scope after smoke:** which agents (if any) may run live,
   on what task types, with what daily caps — or remain deterministic-only
   (live 0/21) until a later sprint?

Until Babbu answers, the correct state is: **live 0/21, deterministic/mock
contracts 10/10, safety 7/7, publication_allowed=false, ₹0 spent.**

## Files (single-writer, this lane only)

- `tests/test_sprint03_agent_contracts.py` — 21 deterministic/mock tests.
- `tests/test_sprint03_verification_safety.py` — 11 synthetic safety tests.
- `docs/AGENT-ACTIVATION-READINESS-SPRINT03.md` — this document.

No other files were modified; no commit/push/merge/deploy/schedule.
