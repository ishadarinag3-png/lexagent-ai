# LexAgent Final Operational Activation & Legal Accuracy Sprint (2027-01-01)

- **Executed at (UTC)**: `2027-01-01T09:36:17.866005+00:00`
- **Inference Mode**: **`deterministic_only`** (`GEMINI_API_KEY` UNSET in VM, Firestore `lex_budget_authority` empty; `0` live Gemini calls fabricated; cost **`₹0.00`**)
- **Multilingual Neural Embedder**: **`sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2`** (`384`-dim ONNX Runtime, **`neural_transformer=True`**, ₹0.00 local)
- **Local OCR**: **`tesseract 5.3.4`** (`eng`, `pan`, `hin`, `osd`) + `poppler-utils` (`pdftoppm`, `shell=False`, page-capped, timeout-bounded)
- **Persisted Agent Handoffs**: **`200`** `agent_messages` rows across **`40`** real Academy claim audits
- **Publication Gate**: **`publication_allowed: false`** everywhere

## 1. Authoritative Corpus Ingested (`22` PDFs, `7812` chunks, `7812` dense vectors)

| Document | Source | Kind | Chunks | Collection | OCR / Mode | SHA-256 (untouched) |
| --- | --- | --- | --- | --- | --- | --- |
| The Code of Civil Procedure, 1908 (Act 5 of 1908) | `APHC_GOV` | `statute` | `2997` | `authoritative_source` | `text` | `838c1f73f223dc8d...` |
| The Limitation Act, 1963 (Act 36 of 1963) | `SCLSC_GOV` | `statute` | `223` | `authoritative_source` | `text` | `8c54246c5c981e89...` |
| The Specific Relief Act, 1963 (Act 47 of 1963) | `SCLSC_GOV` | `statute` | `123` | `authoritative_source` | `text` | `b249b74a8839b553...` |
| The Commercial Courts Act, 2015 (Act 4 of 2016) | `APHC_GOV` | `statute` | `143` | `authoritative_source` | `text` | `dea56f8890e2608f...` |
| The Indian Contract Act, 1872 (Act 9 of 1872) | `CAG_GOV` | `statute` | `456` | `authoritative_source` | `text` | `ec598b49cb9be0f2...` |
| The Indian Evidence Act, 1872 (Act 1 of 1872, repealed w.e.f. 2024-07-01) | `S3WAAS_GOV` | `statute` | `84` | `authoritative_source` | `text` | `a13059b2ec2ba546...` |
| The Bharatiya Sakshya Adhiniyam, 2023 (Act 47 of 2023) | `INDIACODE` | `statute` | `393` | `authoritative_source` | `text` | `554b2b4ae3d9f09b...` |
| Punjab Govt Gazette Extra (April 26, 2011) - Punjab Land Revenue Act 1887 Amendment | `PUNJAB_GAZETTE_S3WAAS` | `gazette` | `11` | `authoritative_source` | `tesseract:eng+pan` | `b9b26bbf71806491...` |
| PHHC Rules and Orders Vol-V Ch-1-H Video Conferencing Rules (2026) | `PHHC_RULES_S3WAAS` | `rules` | `61` | `authoritative_source` | `text` | `46e7c7717582625a...` |
| The Bharatiya Nyaya Sanhita, 2023 (Act 45 of 2023) | `APHC_GOV` | `statute` | `818` | `authoritative_source` | `text` | `140d170461774b5c...` |
| The Bharatiya Nagarik Suraksha Sanhita, 2023 (Act 46 of 2023, bounded p.1-200) | `NCRB_MHA_GOV` | `statute` | `1805` | `authoritative_source` | `text` | `b943f18662141aaa...` |
| The Punjab Land Revenue Act, 1887 (Punjab Act 17 of 1887, 36.79 MB bounded stream) | `INDIACODE` | `statute` | `512` | `authoritative_source` | `text` | `940af6893e169a44...` |
| Punjab Govt Gazette - Land Revenue Act s.115 Partition Amendment (OCR) | `PUNJAB_GAZETTE_S3WAAS` | `gazette` | `4` | `authoritative_source` | `tesseract:eng+pan` | `a4c675b7da1bd31b...` |
| The Punjab Land Revenue (Amendment) Bill, 2025 (Bill No. 29-PLA-2025) | `NEVA_PUNJAB_GOV` | `gazette` | `11` | `authoritative_source` | `text` | `248d12e05004e791...` |
| PHHC Final Video Conferencing Rules Sept 2026 (bounded p.1-4 OCR) | `PHHC_RULES_S3WAAS` | `rules` | `7` | `authoritative_source` | `text` | `1ae8940ccd7f5e39...` |
| VED PRAKASH VS. HUKAM SINGH | `SCI` | `order` | `1` | `authoritative_source` | `text` | `52f624300d9ec4dd...` |
| NAWANG JINGDOL VS. STATE OF HARYANA | `SCI` | `order` | `2` | `authoritative_source` | `text` | `54a3a0eec3000eb1...` |
| JAIDEEPRAJ INFRASTRUCTURE PVT LTD VS. STATE OF MAHARASHTRA | `SCI` | `order` | `2` | `authoritative_source` | `text` | `08921384c728090a...` |
| PAWAN KHERA VS. STATE OF UTTAR PRADESH | `SCI` | `judgment` | `54` | `authoritative_source` | `text` | `8e935f70ed255616...` |
| GOVIND UTTAMCHANDANI VS. STATE OF UTTAR PRADESH | `SCI` | `judgment` | `59` | `authoritative_source` | `text` | `d295fab6f0e1d8cf...` |
| KAMLESH KUMAR VS. THE STATE OF U.P. | `SCI` | `judgment` | `25` | `authoritative_source` | `text` | `66c4aa19290eb445...` |
| PRAVEEN KUMAR VS. THE STATE OF BIHAR | `SCI` | `judgment` | `20` | `authoritative_source` | `text` | `481bb5abe456c878...` |

## 2. True Cross-Lingual Neural Retrieval (Punjabi→English & Hindi→English, ₹0.00 ONNX)

| Direction | Query | Expected Topic | Top-1 Primary Match | Dense Cosine |
| --- | --- | --- | --- | --- |
| `pa_to_en` | ਅਰਜ਼ੀ-ਦਾਵਾ ਖਾਰਜ ਕਰਨਾ ਘੱਟ ਕੀਮਤ ਅਤੇ ਸਟੈਂਪ ਪੇਪਰ | CPC Order VII Rule 11 / rejection | The Code of Civil Procedure, 1908 (Act 5 of 1908) — `10. Power to order further security or payment.—Where at any` (p.225) | `0.3432` |
| `pa_to_en` | ਅਪੀਲ ਦਾਖਲ ਕਰਨ ਲਈ ਸਮਾਂ ਵਧਾਉਣ ਵਾਸਤੇ ਯੋਗ ਕਾਰਨ | Limitation Act s.5 | The Bharatiya Nagarik Suraksha Sanhita, 2023 (Act  — `63. Every summons issued by a Court under this Sanhita shall` (p.71) | `0.3867` |
| `pa_to_en` | ਕਤਲ ਦੀ ਸਜ਼ਾ ਮੌਤ ਜਾਂ ਉਮਰ ਕੈਦ ਜੁਰਮਾਨਾ | BNS s.103 / murder | The Bharatiya Nagarik Suraksha Sanhita, 2023 (Act  — `63. Every summons issued by a Court under this Sanhita shall` (p.71) | `0.4191` |
| `pa_to_en` | ਇਲੈਕਟ੍ਰਾਨਿਕ ਰਿਕਾਰਡ ਅਤੇ ਸਬੂਤ ਦੀ ਮਨਜ਼ੂਰੀ ਸਰਟੀਫਿਕੇਟ | BSA s.63 / electronic evidence | The Bharatiya Nagarik Suraksha Sanhita, 2023 (Act  — `63. Every summons issued by a Court under this Sanhita shall` (p.71) | `0.3883` |
| `pa_to_en` | ਵਪਾਰਕ ਮੁਕੱਦਮੇ ਤੋਂ ਪਹਿਲਾਂ ਵਿਚੋਲਗੀ ਦੀ ਲੋੜ | Commercial Courts s.12A | The Indian Contract Act, 1872 (Act 9 of 1872) — `27. Agreement in restraint of trade, void.—Every agreement b` (p.18) | `0.449` |
| `hi_to_en` | वादपत्र अस्वीकृति कम मूल्यांकन और स्टाम्प पेपर | CPC Order VII Rule 11 / rejection | The Code of Civil Procedure, 1908 (Act 5 of 1908) — `Order VII Rule 11` (p.101) | `0.5896` |
| `hi_to_en` | पर्याप्त कारण होने पर अपील की समय सीमा बढ़ाना | Limitation Act s.5 | The Commercial Courts Act, 2015 (Act 4 of 2016) — `13. Appeals from decrees of Commercial Courts and Commercial` (p.8) | `0.5597` |
| `hi_to_en` | हत्या के लिए मृत्युदंड या आजीवन कारावास की सजा | BNS s.103 / murder | The Bharatiya Nyaya Sanhita, 2023 (Act 45 of 2023) — `103. Punishment for murder.—(1) Whoever commits murder shall` (p.45) | `0.7684` |
| `hi_to_en` | इलेक्ट्रॉनिक साक्ष्य की स्वीकार्यता और प्रमाण पत्र | BSA s.63 / electronic evidence | The Bharatiya Sakshya Adhiniyam, 2023 (Act 47 of 2 — `73. Proof as to verification of digital signature.—In order ` (p.32) | `0.6402` |
| `hi_to_en` | संविदा भंग होने पर उचित मुआवजा और क्षतिपूर्ति | Contract Act s.73 | The Indian Contract Act, 1872 (Act 9 of 1872) — `73. Compensation for loss or damage caused by breach of cont` (p.29) | `0.5879` |

## 3. Before vs After — 210-Claim Accuracy Benchmark (`deterministic_only`)

| Metric | Before (PR #49 `8c03cd5`) | After (This Sprint) |
| --- | --- | --- |
| `false_verified` (out of 150 invalid) | `3` | **`0`** |
| `false_verification_rate` | `0.02` | **`0.0`** |
| `true_verified` (out of 60 valid) | `23` | **`20`** |
| `false_rejected` (out of 60 valid) | `27` | **`18`** |
| `precision` | `0.8846` | **`1.0`** |
| `recall` | `0.3833` | **`0.3333`** |
| `abstention_rate` | `0.2095` | **`0.2952`** |

| Group | Total | True Verified | False Verified | True Flagged/Rejected | False Rejected | Abstained | FVR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `fabricated_citation` | `30` | `0` | `0` | `25` | `0` | `5` | `0.0` |
| `incomplete_proviso` | `25` | `0` | `0` | `20` | `0` | `5` | `0.0` |
| `jurisdictional_mistake` | `15` | `0` | `0` | `0` | `0` | `15` | `0.0` |
| `outdated_law` | `30` | `0` | `0` | `30` | `0` | `0` | `0.0` |
| `overruled_holding` | `20` | `0` | `0` | `20` | `0` | `0` | `0.0` |
| `translation_error` | `15` | `0` | `0` | `15` | `0` | `0` | `0.0` |
| `unsupported_unknown` | `15` | `0` | `0` | `0` | `0` | `15` | `0.0` |
| `valid_primary_source` | `60` | `20` | `0` | `0` | `18` | `22` | `0.0` |

_Remaining false positives (if any)_: `[]`

## 4. Previously Unseen 60-Claim Holdout Benchmark (`unseen_holdout_20270101`)

```json
{
  "total": 60,
  "expected_valid_count": 15,
  "expected_invalid_count": 45,
  "true_verified": 5,
  "false_verified": 0,
  "true_flagged_or_rejected": 31,
  "false_rejected": 0,
  "abstained_on_valid": 10,
  "abstained_on_invalid": 14,
  "false_verification_rate": 0.0,
  "inference_types": [
    "deterministic_only"
  ],
  "precision": 1.0,
  "recall": 0.3333,
  "false_rejection_rate": 0.0,
  "abstention_rate": 0.4
}
```

| Group | Total | True Verified | False Verified | True Flagged/Rejected | False Rejected | Abstained | FVR |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `holdout_absolutist_proviso` | `10` | `0` | `0` | `6` | `0` | `4` | `0.0` |
| `holdout_bilingual_drift` | `5` | `0` | `0` | `5` | `0` | `0` | `0.0` |
| `holdout_fabricated` | `10` | `0` | `0` | `10` | `0` | `0` | `0.0` |
| `holdout_outdated` | `10` | `0` | `0` | `10` | `0` | `0` | `0.0` |
| `holdout_unknown` | `10` | `0` | `0` | `0` | `0` | `10` | `0.0` |
| `holdout_valid` | `15` | `5` | `0` | `0` | `0` | `10` | `0.0` |

## 5. First Genuine Academy Repository Audit (`legal-practice-academy-fullstack` Chapters 21–40)

> **Canonical repository access status (honest)**:
> - `ishadarinag3-png/Consolidated-Version-1-Jan-Civil-Web`: **HTTP 404 Not Found**
> - `ishadarinag3-png/Consolidated-civil-law-website`: **HTTP 403** (`Resource not accessible by integration`)
> - `ishadarinag3-png/Consolidated-and-good-ai-studio`: **HTTP 403**
> - `ishadarinag3-png/crimimal-law-updation-v5-antigravity`: **HTTP 403**
>
> Chapters **80, 86, 87, 89, 90, 93, and 95** therefore **could NOT be read**. Below is a genuine read-only audit of **actual accessible Civil Law Practice Academy Chapters 21–40** (`20` chapters, **`40`** real claims extracted & independently audited via `run_coordinated_claim_verification()` from `content-source/phase03-content.js` & `phase04-content.js`).

- **Claims by status**: `{"abstained_insufficient_evidence": 31, "verified_local_corpus_pending_authenticity": 5, "discrepancy_detected": 4}`

| Chapter | Status | Task ID | Real Academy Claim Excerpt | Finding |
| --- | --- | --- | --- | --- |
| `Chapter-33` | `discrepancy_detected` | `ltsk_168571a87d36` | Circumstances in Which Injunction MUST Be Refused (Section 41 SRA)... | Source chunk ldoc_1b9f6e29bf9b_c0112 (p.15) or its same-section continuation contains a proviso/exception absent from th |
| `Chapter-33` | `discrepancy_detected` | `ltsk_52c88d015cd2` | Circumstances in Which Injunction MUST Be Refused (Section 41 SRA)... | Source chunk ldoc_1b9f6e29bf9b_c0112 (p.15) or its same-section continuation contains a proviso/exception absent from th |
| `Chapter-40` | `discrepancy_detected` | `ltsk_f209e597ea29` | Court Fees and Suit Valuation (Section 17 Court-fees Act — Multifarious Suits)... | Source chunk ldoc_9f6c8c8a7e1b_c1711 (p.143) or its same-section continuation contains a proviso/exception absent from t |
| `Chapter-40` | `discrepancy_detected` | `ltsk_65ea2c94e31a` | Court Fees and Suit Valuation (Section 17 Court-fees Act — Multifarious Suits)... | Source chunk ldoc_9f6c8c8a7e1b_c1711 (p.143) or its same-section continuation contains a proviso/exception absent from t |

```diff
--- a/content-source/phase04-content.js
+++ b/content-source/phase04-content.js
@@ -1 +1 @@
-Circumstances in Which Injunction MUST Be Refused (Section 41 SRA)
+Circumstances in Which Injunction MUST Be Refused (Section 41 SRA) [REVIEW REQUIRED — attach verified statutory proviso/BNS-BNSS-BSA transitional note before publication.]
```
```diff
--- a/content-source/phase04-content.js
+++ b/content-source/phase04-content.js
@@ -1 +1 @@
-Circumstances in Which Injunction MUST Be Refused (Section 41 SRA)
+Circumstances in Which Injunction MUST Be Refused (Section 41 SRA) [REVIEW REQUIRED — attach verified statutory proviso/BNS-BNSS-BSA transitional note before publication.]
```

## 6. Dec 2026 SCI Judicial Document Authentication (`7` PDFs, `publication_allowed: false`)

| Case Name | Judicial Kind | Date | Citation | PDF Sig | SHA-256 | Publish |
| --- | --- | --- | --- | --- | --- | --- |
| VED PRAKASH VS. HUKAM SINGH | `final_order` | `2026-12-30` | `unavailable` | sig=`False` | `52f624300d9e...` | `False` |
| NAWANG JINGDOL VS. STATE OF HARYANA | `interim_order` | `2026-12-30` | `unavailable` | sig=`False` | `54a3a0eec300...` | `False` |
| JAIDEEPRAJ INFRASTRUCTURE PVT LTD VS. STATE OF MAHARASHTRA | `interim_order` | `2026-12-30` | `unavailable` | sig=`False` | `08921384c728...` | `False` |
| PAWAN KHERA VS. STATE OF UTTAR PRADESH | `final_judgment` | `2026-12-18` | `2026 INSC 1407` | sig=`False` | `8e935f70ed25...` | `False` |
| GOVIND UTTAMCHANDANI VS. STATE OF UTTAR PRADESH | `final_judgment` | `2026-12-18` | `2026 INSC 1399` | sig=`False` | `d295fab6f0e1...` | `False` |
| KAMLESH KUMAR VS. THE STATE OF U.P. | `final_judgment` | `2026-12-18` | `2026 INSC 1398` | sig=`False` | `66c4aa19290e...` | `False` |
| PRAVEEN KUMAR VS. THE STATE OF BIHAR | `final_judgment` | `2026-12-18` | `2026 INSC 1396` | sig=`False` | `481bb5abe456...` | `False` |

## 7. LexVerify / Qwen Interoperable Evidence Bundle (`lexagent.legal.evidence.v1`)

- **Exported records**: **`22`** (`interop_bundle_20270101.json`)
- **Round-trip dedup check**: `imported=0`, `duplicates_skipped=22`, `quarantined=0`, `publication_allowed=False`

## 8. Real Corpus Dashboard Snapshot

```json
{
  "documents_by_collection": {
    "authoritative_source": 22
  },
  "ocr_pending_documents": 0,
  "claims_by_status": {
    "abstained_insufficient_evidence": 31,
    "discrepancy_detected": 4,
    "verified_local_corpus_pending_authenticity": 5
  },
  "chapters": {
    "Chapter-21": {
      "abstained_insufficient_evidence": 1,
      "verified_local_corpus_pending_authenticity": 1
    },
    "Chapter-22": {
      "abstained_insufficient_evidence": 2
    },
    "Chapter-23": {
      "abstained_insufficient_evidence": 2
    },
    "Chapter-24": {
      "abstained_insufficient_evidence": 2
    },
    "Chapter-25": {
      "abstained_insufficient_evidence": 2
    },
    "Chapter-26": {
      "abstained_insufficient_evidence": 2
    },
    "Chapter-27": {
      "abstained_insufficient_evidence": 2
    },
    "Chapter-28": {
      "abstained_insufficient_evidence": 2
    },
    "Chapter-29": {
      "abstained_insufficient_evidence": 1,
      "verified_local_corpus_pending_authenticity": 1
    },
    "Chapter-30": {
      "abstained_insufficient_evidence": 2
    },
    "Chapter-31": {
      "abstained_insufficient_evidence": 2
    },
    "Chapter-32": {
      "abstained_insufficient_evidence": 2
    },
    "Chapter-33": {
      "discrepancy_detected": 2
    },
    "Chapter-34": {
      "abstained_insufficient_evidence": 1,
      "verified_local_corpus_pending_authenticity": 1
    },
    "Chapter-35": {
      "abstained_insufficient_evidence": 2
    },
    "Chapter-36": {
      "abstained_insufficient_evidence": 1,
      "verified_local_corpus_pending_authenticity": 1
    },
    "Chapter-37": {
      "abstained_insufficient_evidence": 1,
      "verified_local_corpus_pending_authenticity": 1
    },
    "Chapter-38": {
      "abstained_insufficient_evidence": 2
    },
    "Chapter-39": {
      "abstained_insufficient_evidence": 2
    },
    "Chapter-40": {
      "discrepancy_detected": 2
    }
  },
  "total_corrections": 2,
  "missions": [],
  "free_tier_only": true,
  "estimated_cost_inr": 0.0,
  "publication_allowed": false
}
```

## 9. Honest Operational Findings & External Blockers

- **SCI live check (`2027-01-01`, `https://www.sci.gov.in/`)**: Court gate closure notice runs `24.12.2026` through `03.01.2027` (resuming `04.01.2027`). **Zero** judicial judgments are posted for `2027-01-01`; the only `2027/01` PDF posted today is recruitment notice `2027010191.pdf`. Latest listed judgments remain December 2026 (Section 6).
- **Cross-lingual neural quality caveat**: `paraphrase-multilingual-MiniLM-L12-v2` (ONNX, ₹0.00) aligned **Hindi→English** strongly (`0.56–0.77` cosine, exact Top-1 on CPC O.VII R.11, BNS s.103, Contract s.73), but showed **Gurmukhi hubness** on Punjabi→English (3 of 5 queries converged on `BNSS s.63`, cosines `0.34–0.45`). Upgrading to a stronger free multilingual embedder (`intfloat/multilingual-e5-*` or `gemini-embedding-001` once `GEMINI_API_KEY` is provided) is recommended for Gurmukhi retrieval.
- **Academy audit deduplication note**: `Chapter-33` (`Section 41 SRA`) and `Chapter-40` (`Section 17 Court-fees Act`) surfaced duplicate heading/summary strings because `extract_claims()` selected 2 occurrences per chapter from HTML headings+prose. Treat them as 2 distinct chapter review items, not 4 separate statutory defects.
- **Benchmark nuance**: `BENCH_210` `jurisdictional_mistake` moved from `10 flagged / 5 abstained` to `0 flagged / 15 abstained` under the stricter non-TOC + `section_match` rule — conservative abstention (`FVR = 0.0`), never false verification.
- **External blockers (not bypassed)**:
  1. `GEMINI_API_KEY` (and `GOOGLE_API_KEY`, `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, `CLPA_REPO_WRITE_TOKEN`, `LEXAGENT_OWNER_TOKEN`, `LEXAGENT_GITHUB_DISPATCH_TOKEN`) are **UNSET** in this VM; Firestore `lex_budget_authority` is unprovisioned — live Gemini Stage-1 inference remains honestly `0` calls.
  2. GitHub repos: `Consolidated-Version-1-Jan-Civil-Web` (**HTTP 404**), `Consolidated-civil-law-website` (**HTTP 403**), `Consolidated-and-good-ai-studio` (**HTTP 403**), `crimimal-law-updation-v5-antigravity` (**HTTP 403**). Chapters **80, 86, 87, 89, 90, 93, 95** remain unreadable.
  3. No `LexVerify` or `Qwen` repositories are shared/accessible from this GitHub token; interop bundle `interop_bundle_20270101.json` (`lexagent.legal.evidence.v1`) is exported and round-trip dedup-tested locally.
  4. Portal restrictions (unbypassed): `EGAZETTE` (TLS cert error), `PHHC` (connection refused), `PUNJAB_GOV`/`REVENUE_PUNJAB` (timeout), `SCR_SCI`/`ECOURTS` (CAPTCHA).
- **Packaging note**: `fastembed` (`onnxruntime`) and `tesseract-ocr` are **intentionally omitted** from `requirements.txt` so Cloud Run and CI stay lean; `get_best_local_embedder(prefer_neural=False)` guards optional imports cleanly.

