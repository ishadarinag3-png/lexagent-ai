# LexAgent ↔ CLPA Atomic Integration Checklist

Reconciles the 27 Dec 2026 integration audit score **8.0/27 = 29.6%**.
Same 27 atomic items, rescored in three **separate, never-blended** columns:

- **Deployed** — production today (LexAgent `main` b897e81 on Cloud Run,
  CLPA GitHub `main` 1e807fc). The security branch changes nothing here.
- **Branch** — `fix/security-remediation-2026-12-27` (draft PR #2, unmerged,
  undeployed). Code + executed tests only; not operational in production.
- **Projected** — after owner-approved merge/deploy **and** the Phase 2 CLPA
  owner-admin connection. A projection, not a claim.

Scoring: 1 = implemented with evidence, 0.5 = partial/untested/optional,
0 = missing. "Operational-verified" requires independent runtime evidence.

| # | Atomic requirement | Deployed | Branch | Projected | Evidence / note |
|---|---|---|---|---|---|
| 1.1 | CLPA target repo configured in LexAgent | 1 | 1 | 1 | `lexagent/config.py` target_repo |
| 1.2 | Cloud CLPA checkout in Actions | 0.5 | 0.5 | 0.5 | Optional, secret presence unverifiable read-only |
| 1.3 | Reciprocal CLPA→LexAgent link/CI | 0 | 0 | 1 | Projected: CLPA owner-admin service panel |
| 2.1 | LexAgent→CLPA API probe | 0.5 | 0.5 | 0.5 | Env-gated uptime GET only |
| 2.2 | CLPA→LexAgent API calls | 0 | 0 | 1 | Projected: scoped `/api/service/*` fetch, 200/401 proof required |
| 2.3 | Versioned contract/events | 0 | 0 | 0.5 | Branch adds `docs/SECURE-INTEGRATION.md` design; no versioned contract yet |
| 3.1 | DB project mapping/isolation known | 0.5 | 0.5 | 0.5 | Hard isolation guard; sessions no longer sync (branch) |
| 3.2 | Shared DB read/write | 0 | 0 | 0 | Deliberately isolated; not planned |
| 3.3 | Judgment/data sync | 0 | 0 | 0 | Gate 0-gated, Phase 3 of plan |
| 4.1 | Owner identity aligned | 0.5 | 0.5 | 0.5 | Same sole-owner email constant |
| 4.2 | SSO / token exchange | 0 | 0 | 0.5 | Projected: server-side scoped-token exchange, no SSO |
| 4.3 | Scoped service credential | 0.5 | 1 | 1 | Branch: read+worker hash-only tokens, expiry, revocation, rate limit, audit — executed tests |
| 5.1 | Map/read/search/scan tools | 0.5 | 0.5 | 0.5 | Real tools; planner dispatch still missing (OpenHands lane) |
| 5.2 | Scheduled cloud analysis | 0.5 | 0.5 | 0.5 | Cron exists; secret/runtime unverified |
| 6.1 | Worktree/edit/PR pipeline | 0.5 | 0.5 | 0.5 | Branch adds secret scan + branch validation; dispatch wiring missing |
| 6.2 | CLPA CI gate on PRs | 0 | 0 | 0 | CLPA GitHub repo has no workflows |
| 6.3 | Human approval gate | 0.5 | 0.5 | 0.5 | Draft-PR convention; branch protection still OFF |
| 7.1 | LexAgent judgment staging/verification | 0.5 | 0.5 | 0.5 | Dot lane; quarantine enforced at API (branch) |
| 7.2 | Transfer LexAgent→CLPA intake | 0 | 0 | 0 | No manifest pipeline yet |
| 7.3 | CLPA intake/publish path | 0.5 | 0.5 | 0.5 | Validate/dry-run only, automation disabled |
| 8.1 | LexAgent FTS/TF-IDF search | 0.5 | 0.5 | 0.5 | Parallel, not shared |
| 8.2 | CLPA embedding search | 0.5 | 0.5 | 0.5 | Parallel, not shared |
| 8.3 | Shared index/search API | 0 | 0 | 0 | Phase 4 of plan |
| 9.1 | Academy users → LexAgent agents (UI/API/entitlements/quotas) | 0 | 0 | 0 | Last phase; not started |
| 10.1 | Actions cron + cloud worker | 0.5 | 0.5 | 0.5 | Scheduled checks plausible PC-off |
| 10.2 | Verified deployment/secrets | 0 | 0 | 1 | Projected: post-deploy 200/401 + secret-by-name verification |
| 10.3 | Autonomous fix/merge/deploy/alert | 0 | 0 | 0 | Merge/deploy remain owner-approved; no alerting |
| | **Total** | **8.0/27 = 29.6%** | **8.5/27 = 31.5%** | **12.5/27 = 46.3% (projected)** | |

The branch moves only item 4.3 (scoped credential, now implemented and
adversarially tested). Everything else the branch fixes is security
hardening inside LexAgent, not integration surface — counting it as
integration progress would inflate the score. The genuine-connection jump
requires the Phase 2 CLPA connection plus deployment, and stays labelled
projected until authorized-200/unauthorized-401 evidence exists with the
owner's PC off.

## Phase 4 legal-information gates (checklist, all must hold)

- [x] Fictional educational judgments preserved and labelled (`is_sample=1`
  never deleted; excluded from default judgment API responses).
- [x] Authenticated judgments kept separate from simulations (lifecycle +
  `is_sample` + injection-safety filter at the API layer).
- [ ] Original source URL + document hash required before publication
  (fields exist; enforcement is Dot's legal-DB lane).
- [ ] Paragraph-level evidence recorded for every published proposition.
- [ ] Deduplication by canonical key/content hash before staging.
- [ ] Verification before publication; only Level A (official-verified)
  gets an official badge. Level A count is currently 0.
- [ ] Gate 0 (source legality/privacy register + counsel review) cleared
  before any bulk ingestion or commercial publication. Gate 0 is open.

See `docs/AGENT-ADAPTERS.md` for Phase 3 agent coordination design and
`docs/SECURE-INTEGRATION.md` for the connector/token design.

## V5 update (27 Dec 2026, Babbu-declared active target)
Active CLPA target is now `ishadarinag3-png/crimimal-law-updation-v5-antigravity`
(default branch `commercial-launch`); LexAgent config/AGENTS/workflow retargeted
from the old CLPA repo in this branch. V5 owner-admin LexAgent status connection
implemented on V5 branch `feat/lexagent-owner-status` (owner-gated route,
server-only scoped read token, allowlist sanitization, admin panel, unit +
CI integration tests; local authorized 200 / unauthorized 401 verified).
Scores never blended: deployed production unchanged **8.5/27 = 31.5%**
(V5 repo evidence incl. CI existence), both integration branches unmerged
**11.0/27 = 40.7%**, projected after owner merge/deploy + token/env setup
**13.0/27 = 48.1% projected**. PC-off production proof post-deploy only.
