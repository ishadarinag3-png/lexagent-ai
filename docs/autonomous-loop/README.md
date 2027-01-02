# LexAgent Autonomous Self-Correcting Development Loop

Native-first Ralph-pattern loop: fresh-context iteration, externalised state,
rigid quality gates. No external coding-agent framework, no second LLM,
no paid API. Implementation: `lexagent/autonomous_loop.py` (stdlib state
machine) + `ledger.json` (machine-readable) + `PROGRESS.md` (human).

## Cycle (each iteration)
1. Inspect repo/PRs/CI/checkpoint (`ledger.json` checkpoint + GitHub).
2. `python -m lexagent.autonomous_loop next` selects highest-priority
   unblocked task for the lane.
3. Acceptance criteria must exist before `in_progress` (enforced).
4. Implement on isolated draft branch; syntax/dependency/security/regression.
5. Relevant frozen benchmark; diagnose failures: error → root cause →
   hypothesis → smallest fix → targeted rerun → full regression.
6. Max 5 repair attempts, then quarantine; authorization-sensitive failure
   blocks the task. Never weaken tests/benchmarks/safeguards.
7. Independent review gate; commit only validated work; update ledger +
   PROGRESS.md; checkpoint records commit + next task.

## Quality gates
regression, security, retrieval, legal_evidence, citation_accuracy, fp_fn,
resources_cost, independent_review. Completion is refused in code unless
every applicable gate passed. Software tests never prove legal correctness;
GraphRAG stays optional unless measurable improvement is demonstrated.

## Framework evaluation (summary)
Adapt: Ralph pattern (core), LangGraph checkpoint/interrupt patterns,
pytest (already integrated). Dev-only candidates: Hypothesis (MPL-2.0,
property tests), Promptfoo (MIT, CI deterministic assertions, telemetry
pinned offline). Reject inside Muse: OpenHands/SWE-agent/Aider/DSPy
(require second LLM/API key, Docker/heavy, ₹0 + egress breach), DeepEval
(duplicates pytest/Promptfoo, LLM-judge default). Borrow patterns only:
Aider repo-map/atomic commits, SWE-agent cost caps/pre-submit review,
OpenHands single-writer lease.

## Native capability evidence / limits
Supported: terminal, GitHub connector + draft PRs + CI, subagents
(depth ≤2), background exec, cron (parent-created schedules only),
persistent workspace/checkpoints, approval cards.
Not supported / unproven: unlimited background execution (usage quota),
PC-off autonomous operation, Docker sandbox guarantee, self-approval of
merge/deploy/spend. Existing paused schedules (RC1 loop, Civil loop) stay
disabled; a new loop schedule needs Babbu's explicit approval via parent.

## Safety
₹0, draft PR only, `publication_allowed=false`, Gate 0 open, human approval
and emergency-stop preserved, forbidden actions listed in ledger and
refused by process (merge/deploy/paid/live API/credential/IAM/schedule
resumption/publication/permission dispatch).
