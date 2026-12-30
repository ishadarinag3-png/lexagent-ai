# LexAgent AI V2 — Frontend Export Manifest

- **Package**: `LexAgent-AI-V2-Frontend-Integration.zip`
- **Frontend Version**: `2.0.0`
- **Generated (UTC)**: `2026-12-30T11:49:41Z`
- **Authoritative Target Repo**: `ishadarinag3-png/lexagent-ai` (Python FastAPI + SQLite/Firestore)
- **Compatibility Status**: **Pending independent verification against the live Python FastAPI backend** (`.venv/bin/pytest -v` and `.venv/bin/python -m lexagent.cli verify-audit`).

## Excluded Intentionally

- `server.js` (temporary AI Studio Node.js preview adapter)
- `lib/` (`data.js`, `security.js`, `store.js` — temporary in-memory store)
- `package.json`, `package-lock.json`, `bun.lock`, `node_modules/`
- `.env*`, credentials, tokens, and secrets

## Modified / Added Files in This Package

| File | Size (bytes) | SHA-256 |
|---|---:|---|
| `frontend/activity.js` | 13294 | `923a7bb3a0372d9e0cc585492cd8e5887da3c67089ae07ebba22a53053298c28` |
| `frontend/api.js` | 6727 | `3804f33278fabf4501ef3187a7a78c8298a52b6981b47b4387f1eeac5d0904db` |
| `frontend/app.js` | 75289 | `9c950910683e8d4529fb3f3b3b05bc3c7b2347fb9d476b31a626621d469e8c52` |
| `frontend/apple-touch-icon.png` | 28620 | `9f79bb10eeaaa5f158805eb3e61aa4395861ce8e2ca32eb661a281ec5b8f8f3e` |
| `frontend/i18n.js` | 17638 | `d91ae684fa47c67931843f8359cd486fb7b0cb8d20dd4ea30e7f4c2764865b06` |
| `frontend/icon.svg` | 629 | `629dff875f9b72dab3f927a18b0f137df1cc0fe4de00fee9cd595a0efe191016` |
| `frontend/index.html` | 23248 | `7ff57e8e566ea91b01cf8aa8c9bb2cd3591d991b2c16ca52de50ccadb88ddfee` |
| `frontend/manifest.webmanifest` | 939 | `0ab7fffdb586f9a371a07547994e84b3987b2e3a90325176d0386d1c07da5138` |
| `frontend/pwa-192x192.png` | 32386 | `6676230bd76c06ca42abba96855af8f3af0414b3218ca9a86812a4c6c2a27d18` |
| `frontend/pwa-512x512.png` | 215938 | `8ecffe6254b430d68e85b8556e7a3cbfa2975750a0079b3be18633e5800d59c1` |
| `frontend/pwa-maskable-512x512.png` | 147475 | `97be01652c6476158a62c2e368f6e2f5dae7269764bdc36f0df83a7c74a65c20` |
| `frontend/styles.css` | 26094 | `b29db9c8d19f14ce4146c4929780c3e718c9b31fb03ac0ad21ab2a90f8c689dd` |
| `frontend/sw.js` | 2202 | `f38386d84053eb2d6172b685007c3e7cab81eb663a1ab369a30699b4a1c4301b` |
| `frontend/theme-init.js` | 541 | `30c0c26a70cfb60647be8678853703bb24de06b6efb33ce8241f6c76faa90f61` |
| `frontend/version.json` | 300 | `1b44734ee29e6a07e2dbeb62997acbd8e90c3cad88fe057390c7ba67a39de2a7` |
| `frontend/visuals.js` | 20646 | `91e396e8f4f8f3298837825a1b3072504f6b07df867d3db6b7ff191e146f50fe` |
| `docs/INTEGRATION-V2-HANDOFF.md` | 8733 | `0f897b50c0c474252370caefecf3adac117f34434237fd00226843506b94cf7a` |
| `docs/API-COMPATIBILITY-V2.md` | 13829 | `bfb1aa40e2da6b7148a67190a36456d3b1f9b3285e1718dfc4a8c81ebfd139d7` |
| `docs/screenshots/home-iphone-390x844.png` | 79500 | `258ffa0cfeaf2285880cd22037f7618f0092087589d6cf2e1e27315ecfe1758a` |
| `docs/screenshots/mode-a-agent-network.png` | 233117 | `9b96a5db7119e4b25137724e2de103141de394867ecc81f8b79a9fc8144a3e16` |
| `docs/screenshots/mode-b-virtual-office.png` | 155130 | `471a35d03c3845e5a31ae9b47f40acb607e38b403ced3fbb5a92b2de274650da` |
| `docs/screenshots/mode-c-mission-workflow.png` | 202496 | `8d58018050589396beb37daf1d902b28a997d17ad26d927908739e14e8462bb5` |

## Verification & Test Results (Container)

| Check | Result | Notes |
|---|---|---|
| JS Syntax (`node --check` on all `frontend/*.js`) | PASS | Zero syntax errors |
| Live HTTP & MIME Checks (port 3000) | PASS | `200 OK` on HTML, CSS, ES modules, PNG icons, `manifest.webmanifest`, `sw.js`, `version.json`, `/api/*` |
| CSP Header Verification | PASS | `script-src 'self'` (zero `'unsafe-inline'` scripts) |
| `sw.js` Offline Cache Matching | PASS | `ignoreSearch: true` enabled for `?v=2.0.0` URLs; `/api/*` never cached |
| Visual Render Assertions (`visuals.js` & `activity.js`) | PASS | Zero fake packets when idle, `percent: null` when no mission, strict `SAMPLE` separation |
| Real Headless Chromium Screenshots | PASS | Mode A (`mode-a-agent-network.png`), Mode B (`mode-b-virtual-office.png`), Mode C (`mode-c-mission-workflow.png`), Mobile iPhone 390×844 (`home-iphone-390x844.png`) |
| Python FastAPI Suite (`.venv/bin/pytest -v`) | NOT RUN | Python backend not present in this container |
| Audit Verification (`verify-audit`) | NOT RUN | Python CLI not present in this container |
| PDF Extraction (`pypdf`) & GitHub Push | NOT RUN | No Python runtime or `.git` repo in this container |

## Visual Bugs Found & Fixed During Screenshot QA

1. Added global `[hidden] { display: none !important; }` in `frontend/styles.css` so `.notice-strip { display: flex; }` and `.btn { display: inline-flex; }` no longer override hidden banners/controls.
2. Widened Agent Network SVG `viewBox` (`1120 × 706`) and padded all 4 department zone boxes in `frontend/visuals.js` so no node circles or text labels overlap zone boundaries.
3. Enabled desktop wrapping (`@media (min-width: 1024px)`) and uniform `min-height: 102px` cards on Mode C pipeline strips so all 10 Legal Research and 11 Website Engineering stages render cleanly together on desktop while remaining swipeable on iPhone.

## Known Limitations

- **Production Python verification pending**: Copy `frontend/` onto an isolated branch in `ishadarinag3-png/lexagent-ai` and execute `.venv/bin/pytest -v` + `.venv/bin/python -m lexagent.cli verify-audit` before any Draft PR merge.
- **Screenshots show read-only preview state**: Live animated message packets and private timeline events require an authenticated Owner session against real task/message records.
- **PDF ingestion & verification**: Requires Python FastAPI `pypdf` backend.
- **Sample vs real judgments**: Preserve fictional `is_sample=1` records separately from authenticated judicial records.
