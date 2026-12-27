---
name: lexagent-ops
description: Operate LexAgent AI's 21-agent workforce, legal research engine, security audits, and scheduled maintenance against Criminal Law Practice Academy while preserving strict ₹0 budget and owner approval gates.
---

# LexAgent AI Operations Skill

Use this skill inside Google Antigravity App, CLI, or Mobile when managing LexAgent AI tasks.

## Invariants
1. **Strict ₹0 Budget**: Keep `LEXAGENT_FREE_TIER_ONLY=true`. Pause/queue tasks if free quotas are exhausted. Never enable paid billing.
2. **Owner Approval Gates**: Never push to `main`, merge PRs, deploy to production, delete data, modify `firestore.rules` or `lexagent/security.py`, or publish unverified judgments without explicit Owner approval.
3. **Zero Fabrication & Authentic Courts**: Verify TLS strictly (`verify=True`), never bypass CAPTCHAs, compute SHA-256 hashes, and preserve all `is_sample=1` educational judgments.
4. **Isolation**: Only target Criminal Law Practice Academy (`intelligent-cosine-kghtt` / `ai-studio-c194453a-9f2e-4abf-80c2-d86a48ee2b34`).

## Common Commands
- Status: `.venv/bin/python -m lexagent.cli status`
- Audit chain check: `.venv/bin/python -m lexagent.cli verify-audit`
- Delegate to Chief: `.venv/bin/python -m lexagent.cli ask "<instruction>"`
- Probe courts: `.venv/bin/python -m lexagent.cli discover-probe --source ALL`
- Fetch & verify official PDF: `.venv/bin/python -m lexagent.cli fetch-pdf "<https://api.sci.gov.in/...pdf>" --court SCI`
- Start PWA command centre: `.venv/bin/python -m lexagent.cli serve --host 127.0.0.1 --port 8090`
- Run MCP server for Antigravity: `.venv/bin/python -m lexagent.mcp_server`
