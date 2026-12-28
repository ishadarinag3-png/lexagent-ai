# Official statute document metadata pilot

Scope: a deterministic, finite discovery manifest and duplicate-safe candidate queue for owner review. **Not** a live crawler, byte download, validated statutory text, amendment/currency check, section-level authority, academy ingestion or publication. No model calls or paid execution. The legacy judgment workflow and sample educational records are unchanged.

## Evidence and manifest

The research lane opened the following replacement India Code official bitstream URLs on 28 December 2026 IST. Each document displayed **As on 6 October 2025**. That is a document-specific date, not evidence of validity/currency as of December 2026. These URLs are public official indexed sources; the application does not fetch their bytes. The earlier legacy India Code host/URLs and all aliases are intentionally rejected so the same source cannot be submitted via a URL variant. The manifest is code-pinned and cannot be expanded by request or model output.

| Official Act | Act ID | Official indexed document |
| --- | --- | --- |
| The Bharatiya Nyaya Sanhita, 2023 | 2023-45 | https://indiacode.gov.in/server/api/core/bitstreams/8007a80e-259b-429d-9ca4-1a2f474b5000/content |
| The Bharatiya Nagarik Suraksha Sanhita, 2023 | 2023-46 | https://indiacode.gov.in/server/api/core/bitstreams/73f93470-5f6a-4f0f-bc23-1309e32b9554/content |
| The Bharatiya Sakshya Adhiniyam, 2023 | 2023-47 | https://indiacode.gov.in/server/api/core/bitstreams/fa0f7526-d871-41f2-a644-2a42952211f5/content |

New sources or editions require independent source checking and a reviewed manifest update; do not add aliases or infer URLs. The candidate ID hashes the exact allowed **URL**, not the PDF bytes. Optional `source_sha256` is only a caller assertion. It is not generated from URL/page text and cannot be interpreted as verified. A record with such a value always has `source_sha256_asserted: true`; otherwise both fields are omitted. Owner approval is metadata review only, and does not change hash authority.

## API contract

All routes are non-public and preserve previous role/scoped-token and owner auth gates; cookie mutations use existing CSRF protection.

- `GET /api/service/provision-sources` — existing read scope or owner. Returns `{items, count}` where items include exact `act`, `source_url`, `act_id`, `source_as_of`, `indexed_source_checked_on`.
- `GET /api/service/provisions` — existing read scope or owner. Returns `{items, count}`. Each item contains `id`, `act`, `source_url`, `status`, `created_at` and the optional asserted hash fields above. Only known finite manifest IDs are read.
- `POST /api/service/provisions` — owner or existing task-submit scope. Strict bounded JSON `{act, source_url, source_sha256?}`; omit hash if unknown. Existing title/URL pair must exactly match manifest. One immutable record per source. `201` returns the created public record plus `created:true`, and `200` returns the previously created record plus `created:false` for exact replay. Conflicting hash assertions result in `409`; no editing or resetting review by replay.
- `POST /api/service/provisions/{id}/review` — authenticated **owner only**, not task-approve scope. Body `{decision:"approved"}` or `{decision:"rejected"}`. Only pending records are eligible; terminal review cannot replay or reverse. Approved status is `approved_metadata_only`, rejected status `rejected`. This is not a publish action or verified legal authority.

The IDs are `prov_` followed by lowercase SHA-256 of URL. `created_at` is UTC ISO 8601. The only statuses are `pending_review`, `approved_metadata_only`, `rejected`. No raw request body, reviewer identity/email, section text, client facts, private material, or instructions are stored in candidate state; additional fields, invalid input and non-exact URLs fail closed with generic messages.

## Durability and operational constraints

Canonical state is the isolated LexAgent Firestore `lex_statute_document_candidates` collection, not academy Firestore and not the asynchronous SQLite mirror. It uses the existing conditional REST commit primitive and the current shared control guard. No Firestore rules, security code, config, secrets, IAM or billing changes are part of this pilot. New submissions and metadata review require initialized shared `running` control and `free_tier_only=true`; absent canonical storage, stop/pause, failed authorization, unexpected record shape or uncertain commit deny the mutation. A replay of the identical record is a read-only operation even during stop. Unknown state cannot be silently overwritten. After an uncertain commit, inspect canonical GET results before deciding whether to retry. No automatic retry of failed commits.

A finite three-record manifest bounds storage and reads for each request, but cloud quotas/runtime cost are not independently verified by local fixtures. Do not enable billing. The existing owner must configure canonical isolated Firestore and establish its control state; local no-Firestore instances fail closed rather than writing ephemeral candidates.

## Offline acceptance tests

`tests/test_durable_provisions.py` exercises the actual FastAPI endpoints and production conditional-commit implementation over an independent mocked versioned Firestore REST transport. It verifies exact official source discovery manifest, duplicates across process replacement, asserted hash immutability, owner-only terminal review, private/extra/oversized/invalid inputs, no canonical store or emergency stop failures, concurrent submission/review commits (only one succeeds), ambiguous commit read-only reconciliation, and corrupted persisted-state denial. No external portal, provider, GitHub write, publication, or paid service is exercised.
