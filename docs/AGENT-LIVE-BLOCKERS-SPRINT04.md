# Agent Live-Prep Blockers — Sprint 04 (Lane D)

Date: 2027-01-02 IST · Branch: `feat/agentic-hybrid-graphrag-integration`
@ base head `4cf4d76` · Strict ₹0, **no live API call made or authorised
by this document**, no merge/deploy/paid/schedule, protected files
untouched, no commit/push by this lane.

**Headline: live-LLM verified 0/21 · deterministic/mock contracts 10/10
groups (Sprint 03, 21 tests) · safety categories 7/7 (11 tests) ·
Gate 0 OPEN · Level A 0 · `publication_allowed=false` · ₹0 spent.**
Deterministic/mock execution is never live execution and must never be
reported as such. This checklist restates the Sprint 03 blockers
(`docs/AGENT-ACTIVATION-READINESS-SPRINT03.md` §A–C, decisions D1–D5)
with exact citations at head `4cf4d76`, verified by reading the code —
no credential was used and no network call was made.

## Blocker 1 — Billing: Gemini "verified free tier" is an unverified assertion

- [ ] `lexagent/model_router.py:16` comments "Verified Dec 2026 official
  Gemini API Free Tier models" and `lexagent/model_router.py:17-21` defines
  `VERIFIED_FREE_GEMINI_MODELS = ("gemini-4-hydrogen", "gemini-3.8-flash",
  "gemini-3.5-flash-lite")`; `:93` notes call one the "Strongest verified
  free-tier Gemini model", and `:274-275` labels listed models
  `verified_free_tier`. **This is self-attestation in code, unbound to
  any key or Google project.** No billing evidence is in the repo: a
  model name in code does not prove the project holding a future key is
  unlinked from billing.
- [ ] `docs/isolated-gemini-wif.md:3` records status **BLOCKED, no
  provider call**: Google Cloud Console returned HTTP 403 on inspection
  and retry, and "AI Studio free-tier labels alone do not establish that
  the project is unlinked from billing". `:7` requires an existing
  project whose billing API confirms `billingEnabled: false` with no
  billing account. That confirmation has **not** been obtained.
- [ ] Exact free-tier availability of the three model ids *in that
  project* is unconfirmed (the discovery endpoint is itself gated and
  was not run).
- Code-side locks that exist but do **not** remove this blocker:
  `free_tier_only=true`, `monthly_budget_inr=0.0`
  (`lexagent/config.py:122-123`), daily caps 200,000 tokens / 250
  requests (`config.py:124-125`), paid/unverified providers excluded
  under `free_tier_only` (`model_router.py:307`, `:339`), non-zero-cost
  calls blocked under the ₹0 lock (`model_router.py:578`), PII guard
  before free-tier transmission (`model_router.py:529`), and the real
  HTTP path requiring an injected shared-budget reserve — a credential
  alone is not budget authority (Sprint 03 §A). **Daily caps are local
  accounting only; they do not stop Google billing a linked project.**
  Billing-unlinked proof is a hard prerequisite, not a formality.

## Blocker 2 — Credential binding: absent

- [ ] No credential is bound. The GitHub environment
  `lexagent-isolated-smoke` has zero secrets/variables and readiness
  variables are unset (`docs/isolated-gemini-wif.md:3`); Sprint 03 tests
  used empty/synthetic non-real key strings only, with no call.
- [ ] Any future key must be dedicated and restricted (Generative
  Language API only), bound to the billing-unlinked project from
  Blocker 1, and stored only in the protected environment/secret store —
  never in code, PR, logs, or chat (`docs/isolated-gemini-wif.md`
  steps 5–6, still unexecuted). The guarded smoke script must recheck
  key binding and live billing before any single request (`:26`).
- [ ] Scoped-token separation must hold: submit ≠ approve ≠ read; fresh,
  short-lived, single-use, task-bound owner authorisation; no standing
  credential self-approval; no owner-token fallback; emergency stop
  atomic/persistent (Sprint 03 contract 8).
- [ ] Mock injection points must never be bound in production:
  `ModelRouter(custom_transport=...)` makes unconfigured providers
  candidates and bypasses the shared reserve, and
  `discover_gemini_models(http_client=...)` bypasses the reserve check.
  Both are test hooks; activation review must confirm neither is wired
  into the live runtime.
- [ ] Three cron workflows still carrying `GEMINI_API_KEY` (Sprint 03 /
  2027-01-01 audit finding) must be resolved or explicitly accepted by
  Babbu before any key exists; manual-only currently holds only for the
  chief workflow. No schedule may be enabled by this checklist.

## Blocker 3 — Owner approval: Babbu D1–D5, each separate

None of D1–D5 has been given. Each needs its own explicit Babbu decision;
a yes to one is not a yes to any other, and silence is not consent.

- [ ] **D1 Billing proof route:** approve read-only inspection of an
  existing Google project's billing state to obtain
  `billingEnabled: false` evidence, or keep live activation blocked?
  (No billing/IAM change is requested.)
- [ ] **D2 First live smoke:** if D1 proves billing-unlinked, approve
  exactly one synthetic request (fixed prompt, ≤16 output tokens, no
  tools, no fallback/retries, readiness reset after), or defer?
- [ ] **D3 Credential binding:** approve creating/binding the dedicated
  restricted key + WIF exactly as specified in
  `docs/isolated-gemini-wif.md`, secrets only in the protected
  environment, or keep zero credentials bound?
- [ ] **D4 Approval-gate gap:** direct the Codex lane to map registry
  `requires_approval_for` into Chief DAG tasks (proposal:
  `docs/CHIEF-APPROVAL-MAPPING-PROPOSAL-SPRINT04.md`), or accept the
  current set-when-explicit behaviour?
- [ ] **D5 Activation scope after smoke:** which agents (if any) may run
  live, on what task types, with what daily caps — or remain
  deterministic-only (live 0/21) until a later sprint?

Also retained by Babbu regardless of D1–D5: enabling real dispatch
(`execution_mode` default `mock`, `real_dispatch_enabled` default
`false` — `lexagent/config.py:107-108`), merge, deployment, scheduling,
paid spend, credential/IAM changes, and publication
(`publication_allowed` stays `false`).

## What "ready" would require, in order

1. D1 given → billing-unlinked evidence (`billingEnabled: false`, no
   billing account) recorded for the exact project.
2. D3 given → restricted key bound to that project, secrets only in the
   protected environment, binding rechecked by the guarded script.
3. D2 given → exactly one synthetic smoke request under the stated
   limits; result (including failure) reported exactly; readiness reset.
4. D5 given → named agents/task types/caps only; everything else stays
   deterministic. Live count then becomes exactly the agents proven by
   live calls (e.g. 1/21), never inferred from mock runs.
5. D4 decided → approval mapping implemented by its owning lane, or the
   gap formally accepted, before owner-gated actions run live.

Until then the correct state is: **live 0/21, deterministic/mock 10/10,
safety 7/7, Gate 0 OPEN, publication_allowed=false, ₹0 spent.**
