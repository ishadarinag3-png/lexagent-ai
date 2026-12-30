# LexAgent V2 frontend recovery and integration — 2026-12-30

## Source and safety
- GitHub main at e4940dabae68a5b197267814f6a99b5da7f2dfb1 contains the AI Studio export and temporary Node.js adapter. The Python lexagent/api.py path is absent on that revision. Do not deploy main as-is.
- The exact original ZIP is at that immutable commit: `LexAgent-AI-V2-Frontend-Integration.zip`. SHA-256 `56eab3d55f6c7561fbdee77d976ca86fa3d0b514838c1b75164cd05c99a44efd`, 1,128,597 bytes, 23 files. CRC and all 22 listed file digests passed; the manifest does not hash itself. All four supplied screenshots reviewed; they show the preview adapter, not actual cloud execution.
- Base: feat/iphone-simple-ux / PR #34, 3b6098c72f320c50171c4e25f067684d51ac218c. All 141 source blobs reconstructed and checked against GitHub SHA-1 before applying changes. Existing worktree not changed. Keep PR stacked, not merged to main.
- Source API contracts and screenshots are in the original ZIP; they describe the AI Studio preview and may differ from actual backend.
- Only frontend files, a minimal FastAPI headers patch, this document and an integration test are included. No temporary server, in-memory database, credentials, policy files or workflows copied. Existing 21 agents, Python persistence, durable sessions, budgets and orchestrator retained.

## Integration fixes
- Restored 180-day auth UI wording and genuine cookie/CSRF flows. Removed the optional browser-stored privileged GitHub PAT and clear prior session preference. Default Chief submission queues server-side, with explicit local deterministic option. Queued work is not reported as live; dispatch requires authorized worker. Added explicit queued discovery and 21-agent check controls.
- Retrieve durable cloud run summaries alongside SQLite overview, without inventing task results. Only recent recorded messages animate, no repeated historical packet loops, honor reduced motion. Unknown progress when selected task coverage is incomplete; quotas come from actual backend fields and missing values are unavailable, not hard-coded.
- Cache only known same-origin PWA shell assets, never API payloads; revalidate shell and SW, updateViaCache none and check on foreground; tighten script CSP and permit self microphone (browser permission still required).
- New V2.0.1 integrated version. No actual production credentials, token rotation, execution control, schedules, publication, model calls or deployments performed. Browser credentials are not accepted for GitHub dispatch. Instant dispatch requires separately authorized server-side integration.

## Verification
- Original 344 Python tests and 3 subtests passed with clean inherited environment (initial run had one SOCKS proxy dependency failure; rerun without inherited proxy passed).
- 2 new Python contract/auth tests passed; tested real FastAPI through TestClient. JS syntax checks and Node tests of actual versus stale/no message rendering and task coverage passed. Fresh audit SQLite and hash chain valid.
- Actual iPhone-sized browser verification blocked here: Chromium wrapper installed but executable missing; reviewed supplied screenshots only. Verify real WebKit/Chrome and cloud backend in isolated staging after budget/credential approval.
- No production merge/deploy; preserve staging hold. Do not assume API contracts for external services or assert all 21 live agents ran. Existing live runtime/worker protocol, V5 GitHub authorization, budget and staging prerequisites remain to be verified. Main's destructive sync must be reconciled explicitly before eventual production approval.
