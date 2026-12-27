# Indian Legal Intelligence Database — LexAgent evidence gate (v1)

Base inspected: LexAgent private main commit b897e81c586871c25a077ef87ba62120a0a1998c, 27 December 2026. This is an additive isolated development increment, not a release or migration.

## Verified code baseline / limitations

- Existing Python 21-agent architecture: `lexagent/chief.py`, `cloud_worker.py`, `legal_research.py`, SQLite WAL + FTS5, Firestore state sync, owner-gated publication, free-tier model and cloud-worker controls.
- Source discovery prioritizes SCI, eSCR, then PHHC. Existing official downloader verifies TLS, bounds PDFs and follows checked redirects. It does not bypass CAPTCHA. The deployment register reports a previously downloaded SCI judgment preserved unpublished and a SAMPLE record; this branch does not read deployment data or independently re-fetch it.
- Former lifecycle check only verified a local hash, PDF marker, URL allowlist string, some extracted text and metadata; synthetic bytes with official-looking URLs could pass the existing test. Source proof and complete extraction must be independently checked before milestone counting. The existing extraction loops over only the first 40 pages and truncates stored text. Tesseract presence only emits an OCR recommendation; no production OCR pipeline, statutory effective-date versioning, grounded paragraph citation graph, or proven million-record search exists. FTS5/TF-IDF is not semantic-vector RAG.
- GitHub Actions: default branch court discovery and cloud poll schedules exist; prior reported deterministic agent runs do not themselves establish live LLM calls, budget compliance or the safety of a production database write. No additional workflow or cloud run enabled by this increment.
- Firestore sync currently uses table snapshots with bounded pagination, not a million-document data plane. Original PDF files must be preserved in controlled content-addressed storage separate from ephemeral Cloud Run state. Do not treat a database row or a source mirror as proof an original PDF still exists.

## Running a read-only milestone audit

Use a locally authorized, consistent SQLite snapshot and its matching content-addressed originals directory:

```sh
python -m lexagent.corpus_audit --db /path/to/snapshot.db --pdf-dir /path/to/originals \
  --manifest /path/to/new-evidence-manifest.jsonl
```

The audit opens SQLite read-only, makes no network or AI requests and never changes publication or any existing rows. The optional manifest must be a new file; output is metadata and text hashes/offsets, not extracted case text. Review it before transferring to other systems. All test inputs are explicitly synthetic and isolated; they do not count as real judgments.

The live `fetch_pdf_and_stage` entry point now records an internal source receipt only after actual HTTP 200 TLS-verified downloaded PDF bytes whose requested URL, final URL and redirect chain match a deliberately narrow court-specific host policy (SCI/eSCR and PHHC). The dedicated SCI API must have the known year/case/PDF path shape; ambiguous traversal paths are rejected. The current LexAgent downloader permits `escr.sci.gov.in` but not `scr.sci.gov.in`; this increment intentionally does not expand its network allowlist. Review the actual e-SCR host and authorization separately. Direct byte ingestion, desktop copies and mirrors cannot mint receipts via that entry point. Raw content SHA, bytes, retrieval timestamp, origin, and court are bound. Wrong-hash canonical-key duplicates, cross-court aliases and educational samples are not given receipts. Receipt is a trusted internal process record, not a court signature; a separate untrusted import must never be allowed to supply a promoted receipt. Existing lifecycle and owner approvals are unchanged.

The funnel distinguishes:

- candidate: no source receipt, missing artifact, or not yet source-matched;
- source_matched: receipt + original local hash and PDF magic validated, but incomplete extraction, lifecycle review or grounded metadata pending;
- fully_verified / authentic: source-matched plus all six independent verifier checks, current independent verifier, complete actual PDF page extraction, grounded court/title/date and case number or citation; full original text injection scan; deterministic page-local evidence IDs;
- quarantined: rejected lifecycle, origin/receipt/hash mismatch or unsafe full text; educational: separate exclusion, no authentic promotion;
- indexed: deliberately not measured (0), not inferred from the legacy FTS table. Separate indexed-coverage metrics are future work.

Milestones use deduplicated authenticated counts, not candidate listings, downloads, or legacy verified statuses. These automated checks are conservative and are not legal review, handling-rights confirmation, or publication permission. Empty pages, OCR, ambiguous court identity or missing metadata are deferred for review. Original decisions with nonstandard captions may be false negatives; review with source evidence, never guess.

## Academy interop (manifest v1)

JSONL row contract coordinated with Academy candidate staging. The exact Academy branch synthetic fixture was executed offline using its Poppler extractor. One emitted candidate, raw SHA and paragraph offsets/ID matched; the test-only explicit row mapping into LexAgent's audit returned one candidate and zero authenticated. This is interface evidence, not a production importer.

- `schema_version`: string `1`; `document_class`: judgment (repository scope; not independent document-type adjudication);
- `court`: SCI (including eSCR) or PHHC for source-matched records;
- `source_id`: registry ID, `sci-daily-judgments` or `phhc-orders-judgments`; `record_id` is the separate local LexAgent row identifier;
- `source_url`: original authoritative PDF URL (final URL after verified redirects);
- `sha256`: lowercase hex digest of raw PDF bytes;
- `verification_status`: candidate, source_matched, fully_verified, quarantined; `dataset_type`: candidate, authentic, educational, quarantined;
- `paragraphs`: array of `{paragraph_id,page,start_char,end_char,text_sha256}`, with page one-based, start inclusive/end exclusive Unicode codepoint offsets in pypdf-extracted page text, IDs `p:<sha256>:<page>:<start_char>:<end_char>`. These are deterministic blank-line-delimited evidence blocks, not necessarily the court's numbered paragraphs. Extractor version, page count and extraction status accompany evidence. Poppler and pypdf can produce different offsets; compare only using the corresponding original extractor version, not by assuming equal IDs across extractors;
- optional legacy lifecycle, source receipt, extraction issues and `publication_rights_status: unreviewed`, `indexed: false` are audit metadata. Legacy candidates without hashes and fictional rows without URLs are not valid Academy candidate imports and must remain separate.

Academy stage must reject promoted states until dedicated owner-reviewed, independently grounded handoff is implemented. Do not convert fully verified records into candidates to evade that gate; no automatic cross-database write is added here.

## Next reviewable milestones

1. Validate official source permission, retrieval rate/terms and source manifests. Dattam/AWS candidate metadata may aid discovery; mirror URLs alone are not authentication. SCI and PHHC first. Authenticate from approved sources, record network receipts and keep immutable originals. Treat PHHC republication rights as separate from access; human review required.
2. Audit a small authorized pilot, reconcile prior verified rows, isolate sample records, implement resumable deterministic queue with per-source backoff, reject duplicate/canonical-key collisions instead of losing review evidence; checkpoint batches and store original hashes/parsers/page evidence.
3. Add actual controlled multilingual OCR and extraction quality sampling before claiming complete coverage. Extend source registry only after court-level identity checks, policy and permission review.
4. Build statutory versions for IPC, BNS, CrPC, BNSS, Indian Evidence Act, BSA and CPC from official India Code/Gazette; preserve versions, amendments, commencement evidence, savings provisions and effective intervals rather than asserting equivalence.
5. Partition indexing storage outside ephemeral app state, enforce educational quarantine in search/RAG; verify retrieval Recall@k and citation/source consistency; append explicit paragraph-anchored citation edges and independent review. Keep synthetic evaluation separate.
6. Process and report 10k → 35k → 100k → 250k → 500k → 1M unique fully verified records only when measured. Report errors, OCR coverage, rights status, duplicates and indexed coverage separately. No paid service enablement, corpus publication or production merge without owner approval.

No task here fetches live legal content or records a real corpus count. This branch should be independently tested and reviewed before integration.
