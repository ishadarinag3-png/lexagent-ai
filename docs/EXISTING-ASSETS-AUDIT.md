# Existing Assets Audit

**Audit Date**: 2026-12-27 (UTC)

## 1. Target LegalTech Repository

- **Repository**: `https://github.com/ishadarinag3-png/Crimimal-law-version-4-consolidateion-to-phases`
- **Identity**: Criminal Law Practice Academy (CLPA) — *Developed by Shergill*
- **Stack**: Next.js 15.4.9, React 19.2.1, TypeScript 5.9.3, Tailwind CSS 4.1.11, Zod 4.6.7, `@google/genai`, Firebase 13.5.0, `bun test`.
- **Branches**:
  - `main` (`1e807fc6`): Phase 08 completed (Daily Judgments Governance, 6 court adapters, hardened `firestore.rules`).
  - `clpav4` (`821f84c3`, PR #1 open): 47 ahead / 3 behind `main`; Phases 09–40 demonstration + `.github/workflows/clpav4-quality.yml`.
  - `glow-development` (`62bd57fc`): 125 ahead / 3 behind `main`; includes `lib/judgments-archive.ts` referencing 16 official `api.sci.gov.in` Supreme Court PDFs (marked *Draft — Legal Verification Pending*, preserving `SAMPLE_JUDGMENTS`).
- **Firebase & Billing**:
  - Project: `intelligent-cosine-kghtt` (**WARNING**: `billingEnabled: true` — LexAgent enforces read-only posture against this project!).
  - Isolated Firestore Database: `ai-studio-c194453a-9f2e-4abf-80c2-d86a48ee2b34` (strictly isolated from Civil Academy).

## 2. Initial Google AI Studio LexAgent AI App (1 Chief + 12 Specialists)

- **GitHub Status**: Not present in `gh repo list` or `gh search code "LexAgent"`.
- **Google Drive Status**: Not present under `"LexAgent"`, `"lex"`, `"chief"`, or inside the `Google AI Studio` folder (`1yv5HNaXEbJPO7i9SRwQM5ZflNoCOjQ4S`).
- **Google AI Studio Spanner History** (`applet_access_history.json`, downloaded from Drive):
  - `b54843c0-be23-4953-ab49-569d64412c59` — `"Untitled"` (last accessed `2026-12-27T04:03:45Z`, 13 minutes before this session).
  - `d4d813b5-45bd-4cc0-93de-feb08687a5dc` — `"Universal Agent OS"` (*Enterprise-grade autonomous AI agent operating system, execution harness, model router, and security governance platform*, last accessed `2026-12-26T11:46:05Z`).
  - Neither applet's source code is exported to GitHub or Drive.
- **How to Import It**:
  1. Open the app in **Google AI Studio**.
  2. Click **Download ZIP** or **Export to GitHub** (create a private repo and attach it to this Antigravity project).
  3. Upload the ZIP or attach the repo so the 12 specialist prompts, Gemini wiring, and tested UI components can be diffed and merged into `lexagent/agents.py` without duplicating functionality.

## 3. Drive Archive Note

During the initial audit, the shared Drive proxy hit a temporary per-minute `RATE_LIMIT_EXCEEDED` quota before large zip archives (`clpa-github-ready-autonomous-loop.zip`, `Consolidated-and-good-ai-studio-main.zip`, `indian-caselaw-toolkit-main.zip`) could be downloaded. `applet_access_history.json` succeeded once quota cooled down.

## 4. Official Indian Court Portal Reachability (from Remote VM, TLS Verified)

| Source | URL | Result | Notes |
|---|---|---|---|
| Supreme Court API | `https://api.sci.gov.in/` | **HTTP 200** | Official PDF download verified in Test B (`2026 INSC 115`) |
| Supreme Court Web | `https://www.sci.gov.in/` | **HTTP 200** | Reachable |
| eCourts Judgments | `https://judgments.ecourts.gov.in/` | **HTTP 302** | Redirects; CAPTCHA-protected (never bypassed) |
| India Code | `https://www.indiacode.nic.in/` | **HTTP 301** | Reachable |
| P&H High Court | `https://highcourtchd.gov.in/` / `phhc.gov.in` | **Connection Failed / Timeout** | Typical geo/egress block outside India |
| eSCR | `https://escr.sci.gov.in/` | **Timeout** | Typical egress block outside India |
| Gazette of India | `https://egazette.gov.in/` | **SSL Cert Error (curl 60)** | Strict TLS NOT disabled; flagged for manual link intake |
