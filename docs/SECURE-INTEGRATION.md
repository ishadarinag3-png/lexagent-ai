# Secure Integration — Muse ↔ LexAgent AI (Phase 3, 27 Dec 2026)

Status: implemented on branch `fix/security-remediation-2026-12-27`, **not
deployed**. Nothing in this document authorizes merge or production
deployment; both require the owner's explicit approval. No secret values
appear in this document — environment variable *names* only.

Production host (already documented in `docs/DEVELOPMENT-REGISTER.md`):
`lexagent-ai-626961294297.asia-southeast1.run.app` (Cloud Run, asia-southeast1).

## 1. What is exposed, and what is not

Initial integration surface — sanitized, read-only, scoped-token only:

| Surface | Route / tool | Returns |
|---|---|---|
| Health | `GET /api/service/health`, MCP `lexagent_health` | ok, app name, version, control mode |
| Agent registry | `GET /api/service/agents`, MCP `lexagent_agent_registry` | id, number, name, department, role (21 agents) |
| Task status | `GET /api/service/tasks`, MCP `lexagent_task_status` | id, assigned agent, status, timestamps |
| Execution summaries | `GET /api/service/runs`, MCP `lexagent_execution_summaries` | id, status, timestamps |

Explicitly **not** exposed to any service token or MCP client: terminal
execution, arbitrary filesystem access, owner/worker credentials, task
dispatch (`/api/chief/ask`), judgment/memory content, repo file contents,
goals, logs, checkpoints, agent outputs, error details, file paths,
session data, or any mutation endpoint. The former MCP tools
`lexagent_ask_chief`, `lexagent_search_judgments`, `lexagent_memory_search`
and `lexagent_security_scan` were removed in Phase 3; tests assert the
exact four-tool surface.

## 2. Scoped credentials (least privilege)

Three distinct credentials, never interchangeable:

- **Owner** (`LEXAGENT_OWNER_TOKEN` / cookie sessions): full control.
  Never given to a connector, worker, or MCP client.
- **Worker** (`LEXAGENT_WORKER_TOKEN_HASH` on the server; raw token only in
  GitHub Actions secrets): cloud claim/progress/ingest endpoints only.
  Rejected (401) on `/api/service/*`.
- **Read** (`LEXAGENT_READ_TOKEN_HASH` on the server; raw token only in the
  connector's Secure Vault): the four sanitized surfaces above only.
  Rejected (401) everywhere else, including dispatch and queue claim.

Only SHA-256 hashes are stored server-side. Generate/rotate/revoke:

```bash
.venv/bin/python -m lexagent.cli generate-service-token --scope read
.venv/bin/python -m lexagent.cli generate-service-token --scope worker
```

The raw token is printed once to the owner's local terminal; store it
immediately in the secret manager / Secure Vault. Set the printed hash
variable on the server. **Rotate:** generate a new token, replace the hash,
restart/redeploy, then update the vault/Actions secret. **Revoke:** remove
or blank the hash variable and restart/redeploy — the old token then fails
closed with 401. Never commit, log, or paste a raw token into chat, issues,
or PRs.

**Optional expiry:** set `LEXAGENT_READ_TOKEN_EXPIRES_AT` and/or
`LEXAGENT_WORKER_TOKEN_EXPIRES_AT` (ISO 8601, e.g. `2027-01-31T00:00:00Z`).
Once the expiry passes — or if the value is malformed — verification fails
closed with 401 even for the correct token. Unset means no expiry (hash
removal/rotation remains the revocation path). Recommended: 30–90 day
expiry with calendar rotation for both scoped tokens.

Controls on `/api/service/*`: Bearer authentication against the stored
hash (constant-time compare), per-token+IP rate limit (120 requests/minute,
then 429), and an audit event (`service_access`) per authenticated call.
Unauthenticated and wrong-scope calls return 401; failed privileged auth is
also throttled and audit-logged.

## 3. Connector protocol options (officially supported routes)

### (a) Muse custom connector over HTTPS — recommended first

Muse supports custom connectors backed by an API key / Bearer credential
stored in its Secure Vault; the credential is swapped in only on approved
requests to registered hosts and never appears in chat or files.

- Provider slug: `lexagent` (custom connector)
- `api_hosts`: `lexagent-ai-626961294297.asia-southeast1.run.app`
- Auth scheme: API key, placement `Authorization: Bearer <read token>`
- Helper operations (read-only): `health`, `agents`, `tasks`, `runs`
  mapping 1:1 to `/api/service/*`
- The owner completes the secure credential-entry page personally; Muse
  must not receive or enter the raw token.
- Verification after setup: one authorized read (expect 200) and one
  deliberately wrong-token read (expect 401), recorded without values.

Prerequisite: this branch must be merged and deployed by the owner first,
with `LEXAGENT_READ_TOKEN_HASH` set in production. Until then the
connector cannot be created or tested against production.

### (b) Remote MCP (streamable HTTP + OAuth) — future option

The MCP specification supports remote servers over streamable HTTP with
OAuth 2.1 authorization. The installed SDK (`mcp==2.4.1`, pinned) can serve
streamable HTTP, but LexAgent does not yet implement an OAuth authorization
server, token verifier wiring, or per-tool scope enforcement for remote
MCP. That is a separate, owner-approved project; do not expose the current
server remotely.

The current MCP server (`lexagent/mcp_server.py`) is **stdio, local-only**:
it runs as a child process of a local MCP client and inherits that user's
trust. Stdio has no network listener, no authentication handshake, and no
way for a remote Muse connector to reach it — which is why it cannot be
the remote connector, and why its tool surface was reduced to sanitized
read-only projections regardless.

### (c) CLPA owner-admin server-side fetch — integration Phase 1

For Criminal Law Practice Academy integration, the academy backend (never
the browser) may call `/api/service/*` with the read token held in its
server-side secret store, rendering sanitized LexAgent status inside the
owner-admin area only. Academy users get no LexAgent access, no token, and
no agent dispatch through this route. Any future user-facing agent feature
needs its own scoped design, rate limits, and owner approval.

## 4. Threat model (summary)

Assets: owner control, worker queue, legal/client content, judgment data,
₹0 budget, production availability. Adversaries: unauthenticated internet
callers, leaked scoped tokens, prompt-injected content, compromised CI
dependencies, malicious repo content.

Mitigations in this branch: preview fail-closed by default and sanitized
when explicitly enabled; sensitive reads owner-only even in preview;
scoped hash-only tokens with rate limits + audit; worker destination URL
validation (HTTPS + host allowlist); atomic fail-closed budget accounting;
approval-replay and queue-transition guards; prompt-injection quarantine on
search surfaces; secret scanning before commit/PR; pinned dependencies and
SHA-pinned GitHub Actions with step-scoped secrets; session idle/absolute
expiry and rotation revocation; Firestore sync no longer replicates
session/CSRF data and hydration cannot resurrect revoked sessions.

## 5. Production environment checklist (names only)

Set/verify in Cloud Run before any connector use:

- `LEXAGENT_READ_TOKEN_HASH` — hash of the read token (new)
- `LEXAGENT_WORKER_TOKEN_HASH` — hash of the worker token; raw worker token
  only in GitHub Actions secrets; retire owner-token use by workers
- `LEXAGENT_ALLOW_PREVIEW` — unset or `false`
- `LEXAGENT_TRUST_PROXY` — only if the deployment proxy strips/sets
  forwarded headers correctly; otherwise unset/`false`
- `LEXAGENT_APP_URL` + `LEXAGENT_APP_HOST_ALLOWLIST` — worker destination
  must be HTTPS and host-allowlisted
- `LEXAGENT_FREE_TIER_ONLY=true`
- Owner token: strong generated value; rotate if ever shared with workers
- GitHub: enable branch protection on `main` (required PR review + CI
  status check, block force-push/deletion) — currently **OFF** (verified
  Phase 1); this is a repository-settings change for the owner

## 6. Coordination boundaries

- **ChatGPT Dot** — legal database development: owns
  `lexagent/legal_research.py` and judgment data/schema. This branch does
  not modify them.
- **OpenHands** — agent orchestration/software engineering: owns
  `lexagent/agents.py`, `lexagent/chief.py`. This branch does not modify
  them.
- **Muse security lane** — this branch: `api.py`, `auth_sessions.py`,
  `cli.py`, `cloud_worker.py`, `config.py`*, `dev_tools.py`,
  `firestore_sync.py`, `mcp_server.py`, `model_router.py`, `queue.py`
  (approval/transition guards only), `security.py`*, workflows,
  `pyproject.toml`, `requirements.txt`, tests, this document.
  (*repo-protected files changed only under the owner's explicit
  security-remediation approval; flagged in commit messages and the PR.)
- Shared-file rule: whoever merges second rebases and re-runs the full
  suite; overlap files are `api.py`, `queue.py`, `model_router.py`,
  `dev_tools.py`, `pyproject.toml`, `.github/workflows/*`. No lane merges
  to `main` or deploys without owner approval.

## 7. Unresolved risks (not fixed in this branch)

- CSP still allows `'unsafe-inline'` scripts/styles (frontend refactor).
- GitHub dispatch PAT stored in browser `sessionStorage`; logout does not
  clear it (frontend change).
- Telegram authorization checks sender, not `chat_id` (bot change).
- Branch protection on `main` is OFF (owner settings action).
- Production preview state at audit time was unconfirmed from outside;
  owner must verify env after deploy.
- Remote MCP/OAuth not implemented (future project, §3b).
- Tests mock Firestore/Gemini/HTTP; live-service behaviour remains
  unverified until owner-approved deployment checks.

## 8. Owner's exact next steps

1. Review the draft PR; approve or request changes. No merge/deploy by Muse.
2. Enable branch protection on `main` in GitHub settings.
3. On merge/deploy decision: set the §5 environment variables (generate
   read/worker tokens with the CLI above; hashes to Cloud Run, raw read
   token to Secure Vault via the connector setup page, raw worker token to
   GitHub Actions secrets).
4. After deployment: authorized (200) + unauthorized (401) service checks,
   then create the Muse custom connector (§3a) via secure entry.
