# LexAgent AI — System Architecture & Antigravity Compatibility

## 1. High-Level Architecture

LexAgent AI is built as a **standalone, zero-trust autonomous workforce** separate from the public-facing Criminal Law Practice Academy (`Crimimal-law-version-4-consolidateion-to-phases`) to enforce least-privilege isolation and prevent blast-radius exposure.

```mermaid
flowchart TD
    iPhone["iPhone PWA Command Centre (EN/PA/HI)"] --> API["FastAPI Backend + RBAC"]
    TG["Private Telegram Bot (Owner ID Locked)"] --> API
    AGY["Antigravity App / CLI / Mobile (MCP Client)"] --> MCP["lexagent/mcp_server.py (stdio MCP)"]
    API --> Chief["Chief Supervisory Agent (DAG Planner)"]
    MCP --> Chief
    Chief --> Queue["SQLite WAL Durable Queue (Leases/Checkpoints/Retries)"]
    Chief --> Mem["Versioned Memory Store (FTS5 + Provenance)"]
    Chief --> Bus["A2A Message Bus + Hash-Chained Audit Log"]
    Queue --> Eng["Engineering Dept (8 Specialists, Git Worktrees)"]
    Queue --> Legal["Legal Research Dept (6 Specialists, TLS/SSRF/SHA-256)"]
    Queue --> Infra["Infra & Security Dept (5 Specialists)"]
    Queue --> Audit["Independent Auditor (#21)"]
    Chief --> Router["Multi-Provider Model Router (₹0 Lock)"]
    Router --> Gemini["Gemini Free Tier / Antigravity SDK"]
    Router --> OpenAI["OpenAI-Compat Free / Ollama / LiteRT"]
    Cron["GitHub Actions Free Cron"] --> CLI["lexagent.cli (Headless Unattended)"]
```

## 2. Official Antigravity Compatibility & Cost Matrix (Verified Dec 2026)

| Capability | Status | Free Tier (₹0)? | Usage in LexAgent AI |
|---|---|---|---|
| `google-antigravity` Python SDK (`0.1.24`) | Installed in `.venv` | Yes (with free AI Studio `GEMINI_API_KEY` or local Ollama/LiteRT) | `lexagent/antigravity_adapter.py` maps all 21 agents to real `SubagentConfig`, `BudgetConfig`, `policy.deny_all()` |
| MCP Server (`mcp==2.4.1`) | Implemented | Yes | `lexagent/mcp_server.py` exposes tools natively to Antigravity App/CLI/Mobile |
| Project Skills & `AGENTS.md` | Implemented | Yes | `.agent/skills/lexagent-ops/SKILL.md` + `AGENTS.md` |
| Isolated Git Worktrees | Implemented | Yes | `DevWorkspace.create_worktree()` isolates every code edit |
| Antigravity Models (`Gemini Helium` / `Hydrogen`) | Available on Free | Yes (weekly limit) | Documented in `antigravity.google/docs/models.md` |
| **Antigravity Cloud Automations** | **Not on Free** | **No** (Pro/Ultra/Team/PAYG) | **Not used**; replaced with **GitHub Actions free cron** (`.github/workflows/*.yml`) |
| Antigravity Mobile (`iOS 26+`) | Supported on personal Free | Yes | Can connect to Remote Agents / Remote Control alongside LexAgent PWA |

## 3. Permanent 21-Agent Workforce

1. **Executive Management**: `chief-supervisor`
2. **Software Engineering**: `software-architect`, `frontend-dev`, `backend-dev`, `database-engineer`, `fullstack-integrator`, `ui-ux-designer`, `qa-testing`, `debugging-repair`
3. **Legal Research**: `sci-research`, `phhc-research`, `judgment-verifier`, `statutory-research`, `rag-engineer`, `legal-content`
4. **Infrastructure & Security**: `cybersecurity`, `devops-deployment`, `website-monitor`, `performance-optimizer`, `resource-cost-manager`
5. **Independent Oversight**: `independent-auditor`

Each agent carries its own system instructions, allow/deny tool lists, execution budgets (`max_model_calls`, `max_tool_calls`, `max_total_tokens`, `timeout_seconds`), memory namespace, KPIs, verification requirements, and approval gates.

## 4. Database Schema (SQLite WAL + FTS5)

Tables: `system_control`, `tasks`, `agent_messages`, `execution_events` (SHA-256 hash-chained), `memory_entries` + `memory_fts`, `judgments` + `judgments_fts`, `schedules`, `approvals`, `usage_ledger`, `integration_checks`, `dev_register`, `agent_state`, `runs`.
