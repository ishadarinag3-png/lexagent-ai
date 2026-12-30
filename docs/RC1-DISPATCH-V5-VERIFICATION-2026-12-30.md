# V2.0.4 dispatch and V5 contract verification

PR #37 reconstructed exactly (tree a17038122390c0e79a56b89041790aa6786eef75).
Baseline: 350 Python tests + 3 subtests passed.

- Instant workflow dispatch is explicitly enabled, pinned to the LexAgent repository and workflow on main, and requires a current daily shared budget and atomic monthly launch reservation. Local queueing remains available without an external launch. Durable resume uses the same gate.
- Charge a conservative 12 minutes per launch separately from 12 minutes per claimed attempt. A lost HTTP response or uncertain commit is not retried automatically. This may underutilize available quota; it prevents counting an unclaimed launch as free. Existing cron/manual starts are not controlled by this change. Keep schedules paused and verify account-wide quota before any real dispatch.
- PWA assets, shell and cache labels aligned at V2.0.4.
- Exact V5 PR #11 files (head c31bbac29edc90f90134ae6d9ea7b0327d415678) fetched via the authorized GitHub connector, each Git blob hash verified. Node 24 built-in test runner used a local module resolver for TypeScript extension and alias resolution; no V5 file edits needed for these tests. SEO regression: 2 passed, 5 failed against base, 7 passed against head.
- Exact V5 PR #11 service contract test connected over loopback HTTP to this Python FastAPI backend using temporary distinct scoped credentials. 2 passed, 0 skipped: all 21 distinct agents, authorized/unauthorized status, idempotent submission, owner approval, readback, replay denial and cancel. Task executor was explicitly mock; external integration probes stubbed. No full V5 checkout or website build.
- Full pytest: 353 passed, 3 subtests passed. JavaScript syntax, cloud progress and fresh SQLite audit passed.

No actual GitHub Actions launch, Gemini call, deployment, merge, live Firestore/IAM change, or schedule changes. Connector access in this session does not provision runtime credentials. Review and confirm production budget and scoped credentials before enabling live work.
