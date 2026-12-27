# Resume verification — 27 December 2026 (IST)

## Scope and test evidence

Recovered all 59 tracked files of the existing private LexAgent AI repository at commit `883aca87f9a2f9bb46c8f59379f60cf2bc646fee`, verified file blob hashes, and continued the existing Python/FastAPI, SQLite/Firestore REST, PWA and 21-agent codebase. The earlier OpenHands TypeScript implementation is not this repository; it is not replaced here.

- Baseline Python suite: 28 passed. Revised suite: 39 passed (unit and integration tests, including FastAPI authorization and PWA HTTP assets, not full device browser E2E). Python compile and all frontend JS syntax checks passed. Git diff whitespace check passed. No npm project, TypeScript compiler, or configured lint command in this LexAgent repository; npm commands were run on CLPA instead. No claim that the prior app's npm or WebKit results validate this one.
- SQLite integrity and SHA-256 audit chain passed on a local runtime after 65 real events. Tests include bounded retries, expired lease recovery, restored mission ID, disabled agents, emergency stop, rejected tool outcomes, failed durability checkpoint, cold-start failure, SQLite WAL-aware backup, approval controls, mock-provider 429/quota fallback and bounded model-plan validation.
- Direct Firebase emulator REST authorization: privileged test administrator wrote/read a document; nine client operations (anonymous, owner-named Firebase identity, other authenticated identity × get/list/write) denied. These rules intentionally deny every Firebase client; deployed app uses server-side ADC and owner bearer token, not Firebase login. Live unauthenticated /api/overview returned 401; live Firestore client read returned 403. Live authorized Firestore admin write/read and Firebase user sign-in are not verified in this session.
- Existing deployed app health returned HTTP 200 at https://lexagent-ai-626961294297.asia-southeast1.run.app with preview disabled and free-tier-only flag true. This PR does not deploy or alter that live service.
- Baseline GitHub CI run 52080425803 succeeded; manual workflow-dispatch health/ingest run 52080154778 succeeded. These do not prove an unattended cron run; revised cron workflows have not yet executed against the revised deployment.

## Actual Chief execution

Local mission `run_d025d5e920d0`: "Inspect repository architecture and security, assess recent court judgments, run health and quota audits, and independently review the evidence." Run stored in isolated SQLite. Twelve roster members selected including Chief; 11 specialist tasks, 6 completed, 4 failed, 1 blocked, final completed_with_issues. Rule-based planning (no eligible model credentials); not a live LLM demonstration. Real tools operated on the existing CLPA checkout. Completed: software architecture, performance inspection, static security scan, SQLite audit, cost ledger, independent audit. Failed: QA (inventory only, not actual CI), website/integration check (unavailable integrations), SCI public listing (DNS failure inside runtime), PHHC probe (DNS failure after bounded retries). RAG dependency correctly blocked. Independent audit reviewed negative results. Separately, the real PDFs and HTML were obtained by the authorized HTTPS workspace route and staged in the revised app's isolated test DB.

The revised Chief can select validated read-only task templates from a configured free model response, with bounded JSON output and distinct deterministic fallback reporting. Mocked provider tests only. This is deliberately not arbitrary model-directed shell or live tool-calling; no full 20-specialist independent live model sweep. No API credentials were exposed or added; model API quota/availability is not independently verified.

## CLPA repository demonstration

Source checkout at `1e807fc61cce7322f6105d9072810b29a50a2d9f`. Non-destructive audit found a defense-in-depth gap in private/loopback hostname classification (trailing-dot internal names and some IPv6 addresses). Official allowlist already restricted direct URLs; no exploit claim. Fixed only the hostname classifier and regression tests. npm lint, TypeScript typecheck, production build, 66 unit tests, 27 HTTP smoke tests passed. Actual branch `feat/lexagent-ssrf-hostname-hardening-dec27` and commit `8484f77725e7f94130e2a650109fcf0d6c712848` created; draft PR #2: https://github.com/ishadarinag3-png/Crimimal-law-version-4-consolidateion-to-phases/pull/2 . Main unchanged. GitHub connector performed the write in this development session; this does not establish the LexAgent runtime GitHub write permission or a model-driven repair capability.

## Court evidence

Five public SCI judgments, all dated 18 December 2026 (listing date and PDF ending checked). Actual PDFs downloaded from official viewer iframe URLs; raw SHA-256 calculated before normalization; raw files begin with 24 whitespace bytes. All five parsed via two extractors, staged in isolated app DB, independently recomputed hash, repeat submissions detected as duplicates. No production writes. All remain pending verification. Case numbers 2, 4, 5 are from official public listing but PDF appeal-number fields are blank, so independent number verification requires review. Court: Supreme Court of India. PHHC portal returned HTTP 403 from workspace route; no recent High Court record authenticated. eSCR and eCourts search not bypassed. Current app legal source probes failed DNS from this environment; strict SSRF/DNS and TLS protections were not relaxed.

Raw signature validation gave digest mismatch on every served file. Separate normalized parsing copies showed valid signature digests, but three certificate issuers were not trusted by the local tool and two certificates showed expired. No trusted certificate chain/revocation/time-stamp verification in this run. Public listing is evidence of source, not a complete publication clearance. Do not publish, imply authenticated signatures, or treat listing metadata alone as legal authority. Manual verification/clearance pathway and durable PDF object storage still required. No existing educational records deleted.

### 1. Maguni Charan Jena v. Kailash Chandra Sahoo (dead) through LRs & Anr. — 2026 INSC 1416

- Case number: Crl.A. 6219/2026 (PDF confirmed)
- Official viewer: https://www.sci.gov.in/view-pdf/?diary_no=174272025&type=j&order_date=2026-12-18&from=latest_judgements_order
- Original PDF: https://www.sci.gov.in/sci-get-pdf/?diary_no=174272025&order_date=2026-12-18&type=j&from=latest_judgements_order
- Raw SHA-256: `6c7c5b8ce778a3724515eda7cdd6993c79b82aacdf5acada09d663cc928686b0`
- 4 pages; 77357 bytes; 5645 characters extracted by Poppler; 4330 characters extracted/stored by application.
- Duplicates: no duplicate in batch; repeated ingestion detected five out of five. Production duplicate status unknown.
- Status: source-confirmed retrieval, manual authenticity and publication review required.

### 2. Awdhesh Kumar Sinha v. Nitu Sinha & Another — 2026 INSC 1404

- Case number: Crl.A. 6206/2026 (listing only)
- Official viewer: https://www.sci.gov.in/view-pdf/?diary_no=131422026&type=j&order_date=2026-12-18&from=latest_judgements_order
- Original PDF: https://www.sci.gov.in/sci-get-pdf/?diary_no=131422026&order_date=2026-12-18&type=j&from=latest_judgements_order
- Raw SHA-256: `17038a14e3c4395298cf79f0f34ed69d2d4802be8049faf88bec6b87268a89a9`
- 39 pages; 334959 bytes; 51403 characters extracted by Poppler; 48442 characters extracted/stored by application.
- Duplicates: no duplicate in batch; repeated ingestion detected five out of five. Production duplicate status unknown.
- Status: source-confirmed retrieval, manual authenticity and publication review required.

### 3. Raj Singh & Anr. v. State of Haryana — 2026 INSC 1409

- Case number: Crl.A. 336/2025 (PDF confirmed)
- Official viewer: https://www.sci.gov.in/view-pdf/?diary_no=374922024&type=j&order_date=2026-12-18&from=latest_judgements_order
- Original PDF: https://www.sci.gov.in/sci-get-pdf/?diary_no=374922024&order_date=2026-12-18&type=j&from=latest_judgements_order
- Raw SHA-256: `89046469739c880eab4ab8ff20fe57c4711407de40273a44280e52023f6f04f6`
- 19 pages; 280069 bytes; 36059 characters extracted by Poppler; 31593 characters extracted/stored by application.
- Duplicates: no duplicate in batch; repeated ingestion detected five out of five. Production duplicate status unknown.
- Status: source-confirmed retrieval, manual authenticity and publication review required.

### 4. Hindusthan National Glass and Industries Limited v. M/s Jeel Kandla Service & Ors. — 2026 INSC 1408

- Case number: C.A. 16202/2026 (listing only)
- Official viewer: https://www.sci.gov.in/view-pdf/?diary_no=313012026&type=j&order_date=2026-12-18&from=latest_judgements_order
- Original PDF: https://www.sci.gov.in/sci-get-pdf/?diary_no=313012026&order_date=2026-12-18&type=j&from=latest_judgements_order
- Raw SHA-256: `ebe277a03d18d9dd396f47646e2882aa716e148c53799bd7e3b1b475567a7ef9`
- 18 pages; 304225 bytes; 25843 characters extracted by Poppler; 22658 characters extracted/stored by application.
- Duplicates: no duplicate in batch; repeated ingestion detected five out of five. Production duplicate status unknown.
- Status: source-confirmed retrieval, manual authenticity and publication review required.

### 5. Pawan Khera v. State of Uttar Pradesh & Anr. — 2026 INSC 1407

- Case number: Crl.A. 6216/2026 (listing only)
- Official viewer: https://www.sci.gov.in/view-pdf/?diary_no=115122025&type=j&order_date=2026-12-18&from=latest_judgements_order
- Original PDF: https://www.sci.gov.in/sci-get-pdf/?diary_no=115122025&order_date=2026-12-18&type=j&from=latest_judgements_order
- Raw SHA-256: `8e935f70ed2556169227ae85349fadde79d2200c81cedfb380230c9dd9ad6cb8`
- 16 pages; 247796 bytes; 27100 characters extracted by Poppler; 24366 characters extracted/stored by application.
- Duplicates: no duplicate in batch; repeated ingestion detected five out of five. Production duplicate status unknown.
- Status: source-confirmed retrieval, manual authenticity and publication review required.

## Readiness and cost

Proposed changes prevent success on failed/missing tools and keep real task outcomes, add resumable mission API/PWA, durable checkpoints and size safeguards, bounded SCI public listing discovery, raw PDF integrity and duplicate checks, conservative manual-review status, and persistent owner-controlled scheduler with online SQLite backups. The new workflows trigger authenticated persistent schedules rather than detached throwaway snapshots. They require the existing URL+owner secret, fail closed without them, and have a bounded eight-minute job timeout. They cannot run the revised workflow on the old deployed runtime and prove the new controls; merge and deployment approval needed. Emergency stop blocks new scheduled work and leases, but cannot necessarily cancel already running external requests. Cloud Run scales to zero between requests; GitHub cron is the intended supported wake-up alternative, not a guaranteed continuous worker. Cross-instance/durable lease recovery and production authenticated write/read still need live tests.

No paid API or billing activated. Target ₹0 within actual free account quotas; account-level billing and remaining GitHub Actions/Cloud quotas not independently accessible. With ~64 jobs/month (two daily and one weekly) and an 8-minute maximum per job, scheduled-run ceiling is approximately 512 Linux runner minutes/month before CI; actual run time may be lower, quota availability must be checked by owner. Firestore writes and Cloud Run requests are not guaranteed free if account allocation is exceeded; do not enable billing or paid fallback. Daily model budget logic is fixture-tested, not a live provider quota test.

Remaining: approved server-side free-model credential and privacy review, truly model-driven specialist function calling and 20-agent live execution, safe runtime GitHub integration and automated repair proposals, real isolated CI results in app, Firebase Auth as requested, PHHC authorized access, signature chain/revocation and publication review, persistent PDF storage, scheduled workflow deployment + real unattended run, authoritative production Firestore access test. No merge or deployment in this work.
