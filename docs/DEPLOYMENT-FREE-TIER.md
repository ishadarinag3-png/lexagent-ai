# ₹0 Free-Tier Deployment & iPhone Setup Guide

> **Budget Guarantee**: `LEXAGENT_FREE_TIER_ONLY=true` is enabled by default. Do **not** attach paid billing or deploy to billed `intelligent-cosine-kghtt` without explicit Owner review.

## 1. Local / Self-Hosted Quickstart

```bash
cd /home/antigravity/lexagent-ai
uv venv .venv --python 3.12
uv pip install --python .venv/bin/python -e ".[dev]"
.venv/bin/python -m lexagent.cli init-owner-token
.venv/bin/python -m lexagent.cli serve --host 127.0.0.1 --port 8090
```

Read your generated owner token from `data/owner_token.secret` (mode `0600`) and paste it into **Settings → Owner Authentication** inside the PWA to unlock privileged controls.

## 2. Unattended ₹0 Cloud Cron (GitHub Actions)

1. Create a **private** GitHub repository (e.g., `ishadarinag3-png/lexagent-ai`) and push this directory.
2. GitHub Actions automatically activates:
   - `ci.yml` — full `pytest` + syntax + audit-chain verification on push/PR.
   - `daily-legal-research.yml` — runs daily at `03:00 UTC` (`08:30 IST`), uploads JSON artifact (no production writes).
   - `daily-health-security.yml` — runs daily at `04:00 UTC` (`09:30 IST`), checks health/security + SQLite backup integrity.
   - `weekly-audit-report.yml` — runs Mondays at `05:00 UTC` (`10:30 IST`), uploads 90-day report artifact.
3. Optional GitHub Repository Variable: `LEXAGENT_TARGET_WEBSITE_URL` (your live deployed CLPA URL).
4. Note: GitHub Free grants **2,000 Actions minutes/month** on private repos (unlimited on public repos) — LexAgent workflows take ~1 minute/day (~30 min/month).

## 3. Hosting the iPhone PWA Command Centre at ₹0

Because this VM's `localhost` is unreachable from your phone, deploy this repo to a free HTTPS host:

- **Option A — Render Free Web Service** (blueprint included in `render.yaml`):
  - Connect your private `lexagent-ai` GitHub repo on Render.
  - Set `LEXAGENT_ALLOW_PREVIEW=false` (recommended for internet-exposed hosts), `LEXAGENT_OWNER_TOKEN`, and optional `GEMINI_API_KEY` / `TELEGRAM_*` env vars.
  - Note: Render Free sleeps after inactivity and has an ephemeral filesystem unless paired with external persistence or GitHub Actions artifacts.
- **Option B — Oracle Cloud / Home Mini-PC / Tailscale HTTPS**:
  - Run `Dockerfile` on a free-tier ARM instance or home server for persistent SQLite storage + 24/7 Telegram polling.
- **Do NOT** deploy to `intelligent-cosine-kghtt` without checking billing (`billingEnabled: true`).

## 4. Installing on Your iPhone

1. Open the deployed `https://...` URL in **Safari** on your iPhone.
2. Tap **Share** → **Add to Home Screen** → **Add**.
3. Open **LexAgent AI** from your Home Screen (runs full-screen standalone with safe-area insets, Classical Light / Imperial Dark / Focused Reading modes, and English / Punjabi Gurmukhi / Hindi).
4. Go to **Ops (Settings)** → paste your `LEXAGENT_OWNER_TOKEN` → **Unlock Owner Mode**.

## 5. Connecting Optional Private Telegram Bot

1. Message `@BotFather` → `/newbot` → save `TELEGRAM_BOT_TOKEN`.
2. Message `@userinfobot` → save your numeric ID as `TELEGRAM_ALLOWED_USER_ID`.
3. Generate a random `TELEGRAM_WEBHOOK_SECRET`.
4. Set webhook via HTTPS:
   `https://api.telegram.org/bot<TOKEN>/setWebhook?url=https://<YOUR_HOST>/api/telegram/webhook&secret_token=<WEBHOOK_SECRET>`
   Or run `.venv/bin/python -m lexagent.cli telegram-poll` on an always-on host.
5. Every message or button callback from any other Telegram user ID is rejected and logged.

## 6. Connecting LexAgent MCP Server to Antigravity

Add to your Antigravity MCP config (`mcp_config.json`):

```json
{
  "mcpServers": {
    "lexagent-ai": {
      "command": "/home/antigravity/lexagent-ai/.venv/bin/python",
      "args": ["-m", "lexagent.mcp_server"]
    }
  }
}
```
