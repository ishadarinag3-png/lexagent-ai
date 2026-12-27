# LexAgent AI

> Autonomous Multi-Agent LegalTech Development, Research, and Maintenance System for **Criminal Law Practice Academy (CLPA)**.

Built with **Google Antigravity SDK** (`google-antigravity`), **FastAPI**, **MCP**, **SQLite WAL + FTS5**, **Git worktrees**, **GitHub Actions (₹0 cron)**, an optional **owner-locked Telegram Bot**, and a **mobile-first installable iPhone PWA** in English, Punjabi Gurmukhi (`pa`), and Hindi Devanagari (`hi`) using CLPA's exact Roman design palette (`#782C3C`, `#F8F4EA`, `#EFE0C9`, `#17263D`, `#D6B477`, `#241B20`).

## Key Features
- **21 Permanent Agents** (1 Chief Supervisory Agent + 20 specialists across Software Engineering, Legal Research, Infrastructure & Security, and Independent Oversight).
- **Minimal Selective Activation** & real **DAG orchestration** with parallel execution, worker leases, heartbeats, checkpoints, bounded retries, automatic recovery, and A2A message bus.
- **Native Antigravity Integration**: real `LocalAgentConfig` / `SubagentConfig` / `BudgetConfig` / `policy.deny_all()` builders + **MCP stdio server** (`lexagent/mcp_server.py`) + project skill (`.agent/skills/lexagent-ops/SKILL.md`).
- **Authentic Indian Legal Research Engine**: official allowlist (`api.sci.gov.in`, `www.sci.gov.in`, `escr.sci.gov.in`, `highcourtchd.gov.in`, `judgments.ecourts.gov.in`, `indiacode.nic.in`, `egazette.gov.in`), strict TLS & SSRF defense, zero CAPTCHA bypass, `pypdf` extraction, SHA-256 deduplication, full lifecycle, hybrid FTS5 + TF-IDF search, and preservation of all `is_sample=1` educational records.
- **Strict ₹0 Budget Guard**: `LEXAGENT_FREE_TIER_ONLY=true`, blocks paid-only endpoints, pauses cleanly at daily token cap, uses GitHub Actions free cron instead of paid cloud automations.
- **Zero-Trust Security**: Owner Bearer auth vs read-only Preview mode, hash-chained tamper-evident audit log, prompt-injection quarantine, secret redaction, path traversal/self-modification guards, and sandboxed subprocess execution.

## Quickstart
```bash
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/pytest -v
.venv/bin/python -m lexagent.cli init-owner-token
.venv/bin/python -m lexagent.cli serve --host 127.0.0.1 --port 8090
```

## Documentation
- [ARCHITECTURE.md](docs/ARCHITECTURE.md) — System design, 21 agents, Antigravity compatibility matrix
- [EXISTING-ASSETS-AUDIT.md](docs/EXISTING-ASSETS-AUDIT.md) — CLPA repo audit & Google AI Studio app import guide
- [DEPLOYMENT-FREE-TIER.md](docs/DEPLOYMENT-FREE-TIER.md) — ₹0 GitHub Actions, Render blueprint, iPhone PWA install, Telegram & MCP setup
- [SECURITY-MODEL.md](docs/SECURITY-MODEL.md) — Zero-trust controls & owner approval matrix
- [DEVELOPMENT-REGISTER.md](docs/DEVELOPMENT-REGISTER.md) — Real execution evidence for Acceptance Tests A–F
