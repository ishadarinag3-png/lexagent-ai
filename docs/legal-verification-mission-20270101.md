# Legal Intelligence, Verification & RAG Mission Evidence (2027-01-01)

- **Mission ID**: `lmis_3617035b49c0`
- **Executed at (UTC)**: `2027-01-01T06:48:16.538717+00:00`
- **Active agent roles**: `chief-supervisor`, `sci-research`, `phhc-research`, `judgment-verifier`, `statutory-research`, `rag-engineer`, `independent-auditor`
- **Inference mode**: **`deterministic_only`** (`GEMINI_API_KEY` is UNSET in VM; live Gemini inference was **not** simulated or claimed; cost: **₹0.00**)
- **Repository access blockers (live HTTP 403)**: `Consolidated-civil-law-website`, `crimimal-law-updation-v5-antigravity`, `Consolidated-and-good-ai-studio` — Chapters 90 & 95 were **not** retrieved from the blocked Civil repo.
- **Publication allowed**: **`false`** (0 records auto-published; `authenticity_confirmed: false` on all PDFs pending cryptographic/revocation policy & owner review).

## 1. Authoritative Source Probes (11 Official Portals, Strict TLS)

| Code | Portal | Reachable | HTTP | TLS Verified | CAPTCHA | Manual Required | Error / Notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `INDIACODE` | https://indiacode.gov.in/ | `True` | `200` | `True` | `False` | `False` | OK |
| `EGAZETTE` | https://egazette.gov.in/ | `False` | `None` | `False` | `None` | `True` | [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to get local issuer certificate (_ssl.c:1011) |
| `SCI` | https://www.sci.gov.in/ | `True` | `200` | `True` | `False` | `False` | OK |
| `SCR_SCI` | https://scr.sci.gov.in/ | `True` | `200` | `True` | `True` | `True` | OK |
| `PHHC` | https://highcourtchd.gov.in/ | `False` | `None` | `None` | `None` | `True` | [Errno 111] Connection refused |
| `ECOURTS_SERVICES` | https://services.ecourts.gov.in/ | `True` | `200` | `True` | `True` | `True` | OK |
| `ECOURTS` | https://judgments.ecourts.gov.in/ | `True` | `200` | `True` | `True` | `True` | OK |
| `PUNJAB_GOV` | https://punjab.gov.in/ | `False` | `None` | `None` | `None` | `True` | timed out |
| `REVENUE_PUNJAB` | https://revenue.punjab.gov.in/ | `False` | `None` | `None` | `None` | `True` | timed out |
| `JAMABANDI_PUNJAB` | https://jamabandi.punjab.gov.in/ | `True` | `200` | `True` | `False` | `False` | OK |
| `SANGRUR_DCOURTS` | https://sangrur.dcourts.gov.in/ | `True` | `200` | `True` | `False` | `False` | OK |

- **SCI Public Listings (`2027-01` IST)**: `0` entries (New Year's Day / winter recess; `month_complete: false`).
- **SCI Public Listings (`2026-12` IST)**: `28` entries on homepage (bounded latest listing; `month_complete: false`).

## 2. Real Official Documents Retrieved, Hashed & Indexed

| Title | Kind | Date | Citation | Collection | Chunks | OCR Req | SHA-256 (as served) | Official URL |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| VED PRAKASH VS. HUKAM SINGH | `order` | `2026-12-30` | `unavailable` | `authoritative_source` | `1` | `False` | `52f624300d9ec4dddc845db5e9d7a13864f9c259eab5efa2d0b01dfbdbed61c1` | https://www.sci.gov.in/view-pdf/?diary_no=823432026&type=o&order_date=2026-12-30&from=latest_judgements_order |
| NAWANG JINGDOL VS. STATE OF HARYANA | `order` | `2026-12-30` | `unavailable` | `authoritative_source` | `2` | `False` | `54a3a0eec3000eb1993efa9f93b869947260f7d7b8dbb295a74d0ef31acb8a43` | https://www.sci.gov.in/view-pdf/?diary_no=823272026&type=o&order_date=2026-12-30&from=latest_judgements_order |
| JAIDEEPRAJ INFRASTRUCTURE PVT LTD VS. STATE OF MAHARASHTRA | `order` | `2026-12-30` | `unavailable` | `authoritative_source` | `2` | `False` | `08921384c728090aaa5f28fe50dbe6f2cd133c2922a22150dd26539ce929b127` | https://www.sci.gov.in/view-pdf/?diary_no=823812026&type=o&order_date=2026-12-30&from=latest_judgements_order |
| PAWAN KHERA VS. STATE OF UTTAR PRADESH | `judgment` | `2026-12-18` | `2026 INSC 1407` | `authoritative_source` | `54` | `False` | `8e935f70ed2556169227ae85349fadde79d2200c81cedfb380230c9dd9ad6cb8` | https://www.sci.gov.in/view-pdf/?diary_no=115122025&type=j&order_date=2026-12-18&from=latest_judgements_order |
| GOVIND UTTAMCHANDANI VS. STATE OF UTTAR PRADESH | `judgment` | `2026-12-18` | `2026 INSC 1399` | `authoritative_source` | `59` | `False` | `d295fab6f0e1d8cf809e4c477de3792b7ad1a22c49d848df1e2be7bea4ff04e1` | https://www.sci.gov.in/view-pdf/?diary_no=194842026&type=j&order_date=2026-12-18&from=latest_judgements_order |
| KAMLESH KUMAR VS. THE STATE OF U.P. | `judgment` | `2026-12-18` | `2026 INSC 1398` | `authoritative_source` | `25` | `False` | `66c4aa19290eb445ce09e14c7aab2a341ac18c0a45a9b458796770c6739e9536` | https://www.sci.gov.in/view-pdf/?diary_no=334652026&type=j&order_date=2026-12-18&from=latest_judgements_order |
| PRAVEEN KUMAR VS. THE STATE OF BIHAR | `judgment` | `2026-12-18` | `2026 INSC 1396` | `authoritative_source` | `20` | `False` | `481bb5abe456c87855e28dbbe34fb49abdf20fb4fa275a8b24f096d2759058cb` | https://www.sci.gov.in/view-pdf/?diary_no=736812026&type=j&order_date=2026-12-18&from=latest_judgements_order |
| The Bharatiya Sakshya Adhiniyam, 2023 (Act 47 of 2023) | `statute` | `2023-12-25` | `Act No. 47 of 2023` | `authoritative_source` | `393` | `False` | `554b2b4ae3d9f09bf31e6e1ba2b2cb8a4e7f4f5ffd6f3156736752cbbce116d5` | https://indiacode.gov.in/server/api/core/bitstreams/fa0f7526-d871-41f2-a644-2a42952211f5/content |

## 3. 60-Claim Blind Double-Verification Benchmark (`deterministic_only`)

> Explicitly labeled **`benchmark_fixture_deterministic_not_repo_chapter`** — validates engine mechanics against the real ingested PDFs above; **does not** substitute for real Chapters 90/95 once `Consolidated-civil-law-website` access is granted or for live Gemini Stage-1 reasoning.

```json
{
  "total": 60,
  "expected_valid_count": 15,
  "expected_invalid_count": 45,
  "true_verified": 7,
  "false_verified": 0,
  "true_flagged_or_rejected": 35,
  "false_rejected": 4,
  "abstained_on_valid": 4,
  "abstained_on_invalid": 10,
  "false_verification_rate": 0.0,
  "inference_types": [
    "deterministic_only"
  ]
}
```

Checkpointed pause/resume verified: paused at `next_index=30`, resumed to `next_index=60`, status=`completed`.

## 4. Verification Centre Snapshot & Sample Bilingual Correction Diff

```json
{
  "documents_by_collection": {
    "authoritative_source": 8
  },
  "claims_by_status": {
    "abstained_insufficient_evidence": 14,
    "discrepancy_detected": 5,
    "outdated_law_flagged": 14,
    "rejected_contradicted": 20,
    "verified_local_corpus_pending_authenticity": 7
  },
  "ocr_pending_documents": 0,
  "estimated_cost_inr": 0.0,
  "publication_allowed": false
}
```

```diff
--- a/benchmark/outdated_ipc_example.md
+++ b/benchmark/outdated_ipc_example.md
@@ -1 +1 @@
-Murder punishment is governed exclusively by Section 302 IPC.
+For offences committed on or after 1 July 2024, punishment for murder is governed by Section 103(1) of the Bharatiya Nyaya Sanhita, 2023 (BNS), formerly Section 302 IPC.
```

## 5. Judgment Intelligence Cards (Summary)

Generated `7` grounded judgment/order cards (all `authenticity_confirmed: false`, `subsequent_treatment: "unknown_incomplete"`, `publication_allowed: false`).
