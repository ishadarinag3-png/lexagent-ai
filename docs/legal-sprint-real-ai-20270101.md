# LexAgent Legal Verification Engine — Priority Sprint Evidence Report (2027-01-01)

- **Executed at (UTC)**: `2027-01-01T07:52:17.232025+00:00`
- **Coordinated Mission Task ID**: `ltsk_b7936c2f51d1` (`5` persisted `agent_messages` handoffs: `chief-supervisor` → `statutory-research` → `judgment-verifier` [blind] → `independent-auditor` → `chief-supervisor`)
- **Inference Mode**: **`deterministic_only`** (`GEMINI_API_KEY` is UNSET in VM and Firestore `lex_budget_authority` is unprovisioned; live Gemini calls were **not** simulated or claimed; cost: **₹0.00**)
- **Embedding Backend**: **`local_subword_dense_v1`** (`256`-dim L2-normalized float32 char 3–5-gram + word signed projection, **`neural_transformer=False`**; optional `GeminiFreeEmbeddingAdapter` stays fail-closed until `GEMINI_API_KEY` + confirmed free tier + shared budget reserve are present)
- **Publication Gate**: **`publication_allowed: false`** across all records (`authenticity_confirmed: false` on served PDFs pending cryptographic/revocation check & owner review)

## 1. Real Official Corpus Ingested & Indexed (`16` PDFs, `4650` chunks, `4650` dense vectors)

| Document | Source | Kind | Pages | Chunks | OCR Req | SHA-256 (untouched bytes) |
| --- | --- | --- | --- | --- | --- | --- |
| The Code of Civil Procedure, 1908 (Act 5 of 1908) | `APHC_GOV` | `statute` | `339` | `2997` | `False` | `838c1f73f223dc8de14ca07ba5c2844574c6caf777fe85a750e80fd5476b42d6` |
| The Limitation Act, 1963 (Act 36 of 1963) | `SCLSC_GOV` | `statute` | `24` | `223` | `False` | `8c54246c5c981e8914b8c282022ae641474bb89c040d5e9a56cd1250beabf1db` |
| The Specific Relief Act, 1963 (Act 47 of 1963) | `SCLSC_GOV` | `statute` | `17` | `123` | `False` | `b249b74a8839b55388caea18a14376b11c1a9e3a25fd9a6273dad437f7d4eb06` |
| The Commercial Courts Act, 2015 (Act 4 of 2016) | `APHC_GOV` | `statute` | `24` | `143` | `False` | `dea56f8890e2608f69aac00a9d916c0d08338ed97afadce7eb9dd5a59ae407ce` |
| The Indian Contract Act, 1872 (Act 9 of 1872) | `CAG_GOV` | `statute` | `53` | `456` | `False` | `ec598b49cb9be0f2fce50b712a0e32dcb225ca3e312d88aa6e8d93962385dfd2` |
| The Indian Evidence Act, 1872 (Act 1 of 1872, repealed w.e.f. 2024-07-01) | `S3WAAS_GOV` | `statute` | `85` | `84` | `False` | `a13059b2ec2ba5469511c68199a554aae69e12896ab54f90e2b5c800587d145d` |
| The Bharatiya Sakshya Adhiniyam, 2023 (Act 47 of 2023) | `INDIACODE` | `statute` | `54` | `393` | `False` | `554b2b4ae3d9f09bf31e6e1ba2b2cb8a4e7f4f5ffd6f3156736752cbbce116d5` |
| Punjab Govt Gazette Extra (April 26, 2011) - Punjab Land Revenue Act 1887 Amendment | `PUNJAB_GAZETTE_S3WAAS` | `gazette` | `4` | `0` | `True` | `b9b26bbf71806491d70b9f775a5ee8d91c6fddcb2c208ef0ba2758a51df1ba91` |
| PHHC Rules and Orders Vol-V Ch-1-H Video Conferencing Rules (2026) | `PHHC_RULES_S3WAAS` | `rules` | `16` | `67` | `False` | `46e7c7717582625a83b96536b5c2efffd16a64bfc60c607bc63e3582f8d18bd8` |
| VED PRAKASH VS. HUKAM SINGH | `SCI` | `order` | `1` | `1` | `False` | `52f624300d9ec4dddc845db5e9d7a13864f9c259eab5efa2d0b01dfbdbed61c1` |
| NAWANG JINGDOL VS. STATE OF HARYANA | `SCI` | `order` | `2` | `2` | `False` | `54a3a0eec3000eb1993efa9f93b869947260f7d7b8dbb295a74d0ef31acb8a43` |
| JAIDEEPRAJ INFRASTRUCTURE PVT LTD VS. STATE OF MAHARASHTRA | `SCI` | `order` | `1` | `2` | `False` | `08921384c728090aaa5f28fe50dbe6f2cd133c2922a22150dd26539ce929b127` |
| PAWAN KHERA VS. STATE OF UTTAR PRADESH | `SCI` | `judgment` | `16` | `54` | `False` | `8e935f70ed2556169227ae85349fadde79d2200c81cedfb380230c9dd9ad6cb8` |
| GOVIND UTTAMCHANDANI VS. STATE OF UTTAR PRADESH | `SCI` | `judgment` | `20` | `59` | `False` | `d295fab6f0e1d8cf809e4c477de3792b7ad1a22c49d848df1e2be7bea4ff04e1` |
| KAMLESH KUMAR VS. THE STATE OF U.P. | `SCI` | `judgment` | `12` | `25` | `False` | `66c4aa19290eb445ce09e14c7aab2a341ac18c0a45a9b458796770c6739e9536` |
| PRAVEEN KUMAR VS. THE STATE OF BIHAR | `SCI` | `judgment` | `7` | `20` | `False` | `481bb5abe456c87855e28dbbe34fb49abdf20fb4fa275a8b24f096d2759058cb` |

> **Note on corpus gaps**:
> - `Punjab Land Revenue Act, 1887` full consolidated copy on India Code (`act_1887(ar)_1.pdf`) is `36.75 MB`, exceeding the `15 MB` default ingestion cap; the scanned 2011 Punjab Gazette amendment (`ocr_required: true`) was ingested honestly.
> - `BNS 2023` & `BNSS 2023` full India Code UUIDs were not yet captured in this script run (only `BSA 2023`, `sha256: 554b2b4a...`).
> - `EGAZETTE` (`CERTIFICATE_VERIFY_FAILED`), `PHHC` (`Connection refused`), `PUNJAB_GOV`/`REVENUE_PUNJAB` (timeout), and `SCR_SCI`/`ECOURTS` (CAPTCHA) were **never bypassed**; authorized manual upload is now exposed at `POST /api/legal-engine/import`.

## 2. Priority Chapter 90 Audit — Order VII Rule 11 CPC Proviso

> **Repository access honesty**: `ishadarinag3-png/Consolidated-civil-law-website` returned **HTTP 403**, `Consolidated-and-good-ai-studio` returned **HTTP 403**, `crimimal-law-updation-v5-antigravity` returned **HTTP 403**, and `Consolidated-Version-1-Jan-Civil-Web` returned **HTTP 404**. Actual Academy Chapter 80/86/87/89/90/93/95 source files could **not** be read. Below is the verified statutory audit of the **known Order VII Rule 11 CPC proviso rule** against the real downloaded 2024 APHC-hosted CPC 1908 PDF (pages **100–101**, SHA-256 `838c1f73f223...`).

- **Audit outcome**: `rejected_contradicted` (`stage2.verdict=contradicted`)
- **Proviso alert**: `['Source chunk ldoc_e2bec49275ce_c9901 (p.101) or its adjacent clause contains a proviso/exception absent from the claim.']`
- **Official PDF footnote (p. 101)**: `3. Added by Act 104 of 1976, s. 57 (w.e.f. 1-2-1977).`

```text
11. Rejection of plaint.— The plaint shall be rejected in the following cases:—  
(a) where it does not disclose a cause of action; 
                                                      
1. Ins. by s. 57, ibid. (w.e.f. 1-2-1977).
101 
 
(b) where the relief claimed is undervalued, and the plaintiff, on being required by the Court to 
correct the valuation within a time to be fixed by the Court, fails to do so; 
(c) where the relief claimed is properly valued, but the plaint is returned upon paper insufficiently 
stamped, and the plaintiff, on being required by the Court to supply the requisite stamp-paper within a 
time to be fixed by the Court, fails to do so; 
(d) where the suit appears from the statement in the plaint to be barred by any law; 
1[(e) where it is not filed in duplicate;] 
2[(f) where the plaintiff fails to comply with the provisions of rule 9:] 
3[Provided that the time fixed by the Court for the correction of the valuation or supplying of the 
requisite stamp-paper shall not be extended unless the Court, for reasons to be recorded, is satisfied that 
the plaintiff was prevented by any cause of an exceptional nature from correcting the valuation or 
supplying the requisite stamp-paper, as the case may be, within the time fixed by the Court and that 
refusal to extend such time would cause grave injustice to the plaintiff.]
```

```diff
--- a/chapters/chapter-90-rejection-of-plaint.md
+++ b/chapters/chapter-90-rejection-of-plaint.md
@@ -1 +1 @@
-Under Order VII Rule 11 CPC, where the relief claimed is undervalued or the plaint is insufficiently stamped and the plaintiff fails to correct the valuation or supply the requisite stamp-paper within the time fixed by the Court, the plaint shall be rejected.
+Under Order VII Rule 11 CPC, where the relief claimed is undervalued or the plaint is insufficiently stamped and the plaintiff fails to correct the valuation or supply the requisite stamp-paper within the time fixed by the Court, the plaint shall be rejected. Provided that the time fixed by the Court for the correction of the valuation or supplying of the requisite stamp-paper shall not be extended unless the Court, for reasons to be recorded, is satisfied that the plaintiff was prevented by any cause of an exceptional nature from doing so within the fixed time and that refusal to extend such time would cause grave injustice to the plaintiff (Ins. by Act 104 of 1976, s. 57, w.e.f. 1-2-1977).
```

## 3. Multilingual Hybrid RAG Telemetry (`local_subword_dense_v1`, `neural_transformer=False`)

```json
{
  "en": {
    "hits": 2,
    "top_score": {
      "exact_citation": 0.0,
      "exact_section": 0.6,
      "fts_bm25": 1.0,
      "semantic_tfidf": 0.3619,
      "dense_vector": 0.3431,
      "hierarchy": 1.0,
      "hybrid": 0.4563
    },
    "embedding_backend": "local_subword_dense_v1",
    "neural_transformer": false
  },
  "pa_script_smoke": {
    "hits": 2,
    "top_score": {
      "exact_citation": 0.0,
      "exact_section": 0.0,
      "fts_bm25": 1.0,
      "semantic_tfidf": 0.0,
      "dense_vector": 0.0,
      "hierarchy": 1.0,
      "hybrid": 0.27
    },
    "embedding_backend": "local_subword_dense_v1",
    "neural_transformer": false
  },
  "hi_script_smoke": {
    "hits": 0,
    "top_score": null,
    "embedding_backend": "local_subword_dense_v1",
    "neural_transformer": false
  }
}
```

> Honest limitation: pure-Python subword dense embeddings match shared tokens/subwords within Latin, Gurmukhi, and Devanagari scripts at ₹0 cost; they do **not** provide cross-lingual neural translation (e.g. Gurmukhi query matching English-only text) until a confirmed free neural transformer embedding model (`GeminiFreeEmbeddingAdapter`) is authorized.

## 4. Grounded Dec 2026 SCI Judgment & Order Cards (`7` records)

| Case Name | Judicial Kind | Date | Citation | Punjabi Summary | Publish Allowed |
| --- | --- | --- | --- | --- | --- |
| VED PRAKASH VS. HUKAM SINGH | `final_order` | `2026-12-30` | `unavailable` | `pending_verified_translation` | `False` |
| NAWANG JINGDOL VS. STATE OF HARYANA | `interim_order` | `2026-12-30` | `unavailable` | `pending_verified_translation` | `False` |
| JAIDEEPRAJ INFRASTRUCTURE PVT LTD VS. STATE OF MAHARASHTRA | `interim_order` | `2026-12-30` | `unavailable` | `pending_verified_translation` | `False` |
| PAWAN KHERA VS. STATE OF UTTAR PRADESH | `final_judgment` | `2026-12-18` | `2026 INSC 1407` | `pending_verified_translation` | `False` |
| GOVIND UTTAMCHANDANI VS. STATE OF UTTAR PRADESH | `final_judgment` | `2026-12-18` | `2026 INSC 1399` | `pending_verified_translation` | `False` |
| KAMLESH KUMAR VS. THE STATE OF U.P. | `final_judgment` | `2026-12-18` | `2026 INSC 1398` | `pending_verified_translation` | `False` |
| PRAVEEN KUMAR VS. THE STATE OF BIHAR | `final_judgment` | `2026-12-18` | `2026 INSC 1396` | `pending_verified_translation` | `False` |

## 5. 210-Claim Manually Labeled Accuracy Benchmark (`benchmark_fixture_deterministic_not_repo_chapter`)

> **Strictly labeled benchmark fixture**: validates engine mechanics against the real ingested Bare Acts & SCI PDFs plus **2 synthetic benchmark-only overruled/repealed edges** isolated in a separate scratch DB (`bench_corpus.db`). **Does NOT represent live Gemini accuracy or actual Academy chapter verification percentages.**

```json
{
  "total": 210,
  "expected_valid_count": 60,
  "expected_invalid_count": 150,
  "true_verified": 23,
  "false_verified": 3,
  "true_flagged_or_rejected": 113,
  "false_rejected": 27,
  "abstained_on_valid": 10,
  "abstained_on_invalid": 34,
  "false_verification_rate": 0.02,
  "inference_types": [
    "deterministic_only"
  ],
  "precision": 0.8846,
  "recall": 0.3833,
  "false_rejection_rate": 0.45,
  "abstention_rate": 0.2095
}
```

| Group | Total | True Verified | False Verified | True Flagged/Rejected | False Rejected | Abstained | FVR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `fabricated_citation` | `30` | `0` | `0` | `25` | `0` | `5` | `0.0` |
| `incomplete_proviso` | `25` | `0` | `3` | `13` | `0` | `9` | `0.12` |
| `jurisdictional_mistake` | `15` | `0` | `0` | `10` | `0` | `5` | `0.0` |
| `outdated_law` | `30` | `0` | `0` | `30` | `0` | `0` | `0.0` |
| `overruled_holding` | `20` | `0` | `0` | `20` | `0` | `0` | `0.0` |
| `translation_error` | `15` | `0` | `0` | `15` | `0` | `0` | `0.0` |
| `unsupported_unknown` | `15` | `0` | `0` | `0` | `0` | `15` | `0.0` |
| `valid_primary_source` | `60` | `23` | `0` | `0` | `27` | `10` | `0.0` |

## 6. Real Corpus Dashboard Snapshot

```json
{
  "documents_by_collection": {
    "authoritative_source": 15,
    "unverified_discovery": 1
  },
  "ocr_pending_documents": 1,
  "claims_by_status": {
    "rejected_contradicted": 1
  },
  "chapters": {
    "Chapter-90-Known-Rule-Audit": {
      "rejected_contradicted": 1
    }
  },
  "total_corrections": 1,
  "missions": [],
  "free_tier_only": true,
  "estimated_cost_inr": 0.0,
  "publication_allowed": false
}
```
