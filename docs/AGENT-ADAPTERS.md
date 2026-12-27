# Agent Adapter Design — Bob, OpenHands, Muse, ChatGPT Dot

Design only. **Installation is not integration**: an agent counts as
integrated only when its adapter below is implemented, permissioned, and
verified with execution evidence (output inspected, tests run, diff
reviewed). No agent receives unrestricted credentials; every adapter is
scoped, revocable, logged, and bounded by the ₹0 budget lock.

## Common rules (all agents)

- **Permissions:** least-privilege per lane; branch/PR only, never direct
  `main`, never merge/deploy without owner approval; no production secrets.
- **Task ownership:** one owner per file area (table below); shared files
  (`api.py`, `queue.py`, `model_router.py`, `dev_tools.py`, `pyproject.toml`,
  workflows) need a documented handoff before a second agent edits them.
- **Resource limits:** free-tier only; daily token/request caps enforced by
  atomic reservation; stop when free allowance is exhausted; no paid
  services or overages.
- **Execution logs:** every run records agent, task, branch, commit hashes,
  commands/tests run, and result — in the PR body or run report, never with
  credential material.
- **Independent verification:** the agent that wrote code never solely
  verifies it; a different agent/owner re-runs tests and reviews the diff
  before merge. Claimed output without artifacts counts as no output.

## Per-agent adapters

### IBM Bob — local MCP read-only (verified) + optional coding lane
- **Interface:** Bob Shell MCP client. Connected 27 Dec 2026,
  workspace-scoped, to LexAgent's stdio MCP server with exactly four
  sanitized read-only tools (health, agent registry, task status,
  execution summaries); MCP client smoke verified. Bob itself was not run
  headless for that verification, and Bob headless runs have a history of
  zero-output timeouts — any Bob coding output must be independently
  verified before acceptance.
- **Permissions:** read-only status via MCP; coding only in an isolated
  worktree/branch (security/backend lane), draft PRs, no secrets.
- **Limits/logs/verification:** Bobcoin/plan balance is owner-checked in
  Bob's panel (not visible via CLI); commits + test evidence required.

### Muse — manager, security/integration lane, connector consumer
- **Interface:** GitHub connector (read; branch/PR via isolated clone),
  scheduled/background runs within finite allowance; future Muse custom
  connector to LexAgent `/api/service/*` with scoped read token in Secure
  Vault (design in `SECURE-INTEGRATION.md`, not yet created — needs
  merge/deploy + owner secure entry).
- **Permissions:** security, integration, verification, coordination;
  protected-file edits only under recorded owner approval.
- **Limits/logs/verification:** conserve allowance, phase-gated reports
  with exact counts; independent re-verification of other agents' claims.

### OpenHands — orchestration/software-engineering lane
- **Interface:** repository branch/PR workflow (its actual supported
  interface); no direct LexAgent runtime credential. Future: scoped worker
  token only if it must claim cloud runs, with expiry.
- **Ownership:** `lexagent/agents.py`, `lexagent/chief.py`, queue DAG/lease
  logic, planner dispatch wiring (the missing edit/PR dispatch), frontend
  CSP refactor.
- **Verification:** Muse/owner re-runs suite; planner changes need
  selection-coverage tests (9 specialists currently unselectable).

### ChatGPT Dot — legal database lane
- **Interface:** repository branch/PR workflow on
  `legal-intelligence/ingestion-supervision`; no LexAgent runtime
  credential.
- **Ownership:** `lexagent/legal_research.py`, judgment tables/schema,
  source legality register inputs, `verification.injection_safe`
  population contract consumed by the API quarantine filter.
- **Gates:** Gate 0 + Level A restrictions; fictional samples preserved
  and labelled; source URL + hash + paragraph evidence + dedupe +
  verification before any publication (see INTEGRATION-CHECKLIST.md).
- **Verification:** independent judgment-sample audit; no bulk ingestion
  before Gate 0 clears.

## Status honesty

| Agent | Adapter state |
|---|---|
| IBM Bob | MCP read-only connected + smoke-verified locally; coding lane unproven headless |
| Muse | GitHub read + branch/PR demonstrated; LexAgent connector designed, not created |
| OpenHands | Lane defined; no adapter implemented or verified here |
| ChatGPT Dot | Lane defined; branch exists; contract (`injection_safe`) pending |
