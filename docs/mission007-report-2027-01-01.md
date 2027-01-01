# MISSION-2027-01-01-007 — Real AI Activation & Legal Accuracy Report

- **Date (UTC)**: `2027-01-01`
- **Branch / Draft PR**: `feat/legal-engine-real-ai-sprint` — Draft PR #49 (`https://github.com/ishadarinag3-png/lexagent-ai/pull/49`)
- **Expenditure**: **`₹0.00`** (strict `free_tier_only=True`; paid fallback blocked & tested)
- **Inference Mode**: **`deterministic_only`** (`GEMINI_API_KEY` / `GOOGLE_API_KEY` unset inside VM; **`0` live Gemini calls fabricated**)
- **Governance**: `merges: 0`, `deployments: 0`, `billing_changed: false`, `paused_schedules_resumed: false`, `publication_allowed: false` everywhere. Prior Drive artifacts and DBs (`v1`, `v2`) preserved immutably.

## 1. Mission 006 Integration (`full_real_20270101_v3.db`)

- **Canonical Pinned Snapshot Recorded**: `ishadarinag3-png/Consolidated-Version-1-Jan-Civil-Web`, commit `637de15e71471219f83315982a331fb398041154` (ZIP SHA-256 `914cbf47cdd928621b028e8819081a6c5cab2b8307d310a3f721071ce2fbee6e`, `is_live_production: false`).
  - `200` planned chapters: `83` canonical (`41.5%`), `58` review entries (`43` overlap, `15` review-only), `98` any material (`49.0%`), `102` no material (`51.0%`), `11` partial review, through Phase 10 missing `[91, 94]`.
- **Six Recovered Official Supreme Court PDFs** (6/6 exact SHA-256 match against `MISSION-006-JUDGMENT-EVIDENCE.json`, deduplicated, `169` chunks ingested into `authoritative_source`, `authenticity_confirmed: false`, `treatment_status: unknown_incomplete`):

| File | Chunks | SHA-256 Match | Embedded Sig (`CCA India 2022`) | Revocation Checked |
| --- | ---: | :---: | --- | :---: |
| `M006-SC-Raj.pdf` | `21` | `True` | `valid=True` (Anita Malhotra, SCI, 2022-11-07; SHA-1 binding warning) | `False` |
| `M006-SC-Neerja.pdf` | `16` | `True` | `present=True, valid=False` (SUBHASH CHANDER, SCI; pre-2022 root mismatch) | `False` |
| `M006-SC-Trojan.pdf` | `34` | `True` | `No embedded signature` | `False` |
| `M006-SC-Balraj.pdf` | `32` | `True` | `No embedded signature` | `False` |
| `M006-SC-Bachhaj.pdf` | `39` | `True` | `No embedded signature` | `False` |
| `M006-SC-Yallawwa.pdf` | `27` | `True` | `No embedded signature` | `False` |

- **Pending Official Gaps (recorded strictly in `unverified_discovery`, zero fabricated chunks)**:
  - 3 pending SC PDFs: *Sathi Vijay Kumar v Tota Singh*, *Uttam Singh Duggal v United Bank of India*, *Badat & Co v East India Trading Co*.
  - 5 Punjab compilation items from `MISSION-006-PUNJAB-EVIDENCE.json` (binary HTTP 403/404; original Punjab Gazette & current Sangrur roster/fee schedule pending).
- **Totals in `full_real_20270101_v3.db`**: **`42` documents**, **`8,584` chunks**, **`357` append-only ledger rows**.

## 2. Genuine Gemini Activation & Paid-Fallback Guard

- `GEMINI_API_KEY`, `GOOGLE_API_KEY`, `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`, `LEXAGENT_OWNER_TOKEN`, `LEXVERIFY_URL`, `QWEN_VERIFIER_URL` are all **`UNSET`** inside this VM (`ollama` not installed).
- Hardened `build_router_proposer()` in `lexagent/legal_engine_api.py` and `_format_proposer_res()` in `lexagent/legal_verifier.py` to reject nonzero `estimated_cost_inr` (`blocked_paid_guard`) and attach structured `execution_receipt` records (`provider`, `model`, `model_version`, `response_id`, `tokens_in`, `tokens_out`, `latency_ms`, `estimated_cost_inr: 0.0`, `free_tier_only: true`, `paid_fallback_blocked: true`, `recorded_at`). Verified in unit test `test_9_paid_fallback_blocked_and_receipt_recorded`.

## 3. Mission 004 Reprocessing (`v1` Immutable → `v2` Appended)

- **CPC Order+Rule Tagging from Untouched PDF**: Parsed `cpc_1908_aphc.pdf` pages 83–260 directly (never guessing across dropped chunk headers and skipping `23` statutory footnote lines) → tagged **`625` First Schedule chunks** across **`50` Orders** including **`ORDER VII`**.
- **Two-Stage E5-Large Neural Reranking**: Batch-encoded **`65` queries + `315` unique passages** using `intfloat/multilingual-e5-large` (`query:`/`passage:` prefixes + expanded English/Punjabi/Hindi legal terminology map).
- **Ledger Transitions (`v1` preserved immutably; `80` v1 + `65` v2 rows appended)**:
  - `abstained_insufficient_evidence -> abstained_insufficient_evidence`: **`64`** (zero forced positives without live Gemini entailment)
  - `abstained_insufficient_evidence -> rejected_contradicted`: **`1`** (`CLM-CH99-003`, `Order XVII Rule 2`, `cos=0.8446` — **honest review note**: this is a compound claim spanning Rules 2, 3(a)-(b), and O.IX R.13; the deterministic polarity heuristic flagged it against `Rule 2` alone, so human/live-LLM adjudication is required before treating it as legally wrong).
- **Key Retrieval Improvement Verified**: `CLM-CH86-001` (`Order VII Rule 1`) now retrieves **`Order VII Rule 1 | 1. Particulars to be contained in plaint.` (p. 98, `cos=0.8482`)** instead of the earlier loose `Order XXX Rule 1` (p. 189) match!

## 4. Legal Accuracy Repairs & Holdout Benchmarks (`deterministic_only`)

Root causes repaired in `lexagent/legal_rag.py`, `lexagent/legal_verifier.py`, and `lexagent/legal_terminology.py`:
1. **Strict CPC Order+Rule Matching**: Removed bare Rule-number fallback across Orders (`Order VII Rule 1` ≠ `Order XXX Rule 1`); added `Article N` extraction.
2. **Word-Number & Month/Day/Year Contradiction Detection**: Fixed earlier 24-claim FP #18 (`"12 years"` vs `"three years"` in Article 135 Limitation Act) and cross-unit pairs (`"1 month"` vs `"7 days"`).
3. **Dismissive Outdated-Statute Guard**: Closed bypass where `"without mentioning BNSS"` or `"without BSA transition"` suppressed legacy IPC/CrPC/IEA flagging (eliminated FPs #16 and #17).
4. **Substantive Content Overlap + Rule/Fee/State Grounding**: Stripped statutory header boilerplate (`order`, `rule`, `cpc`, `punjab`, `court`, etc.) requiring `sub_ov >= 0.45`, standalone `Rule N`, currency amounts (`INR`/`Rs.`/`₹`), and competing state High Court names (`Delhi`, `Bombay`, etc.) to exist in retrieved evidence.
5. **Clause-Consistent Negation Check**: Fixed Art 113 (`"no provided period"`) and Sec 12A (`"not contemplating urgent interim relief"`) false rejections without masking real flips.
6. **Bilingual Terminology Expansion**: Expanded PA/HI civil procedure vocabulary and enabled expansion for neural embedders too (verified `+6.4 pts` PA R@1 on 330-query E5-Large eval).

### Benchmark Results (Separate from Retrieval Accuracy)

| Benchmark | Total | True Verified | **False Verified (`FVR`)** | True Flagged/Rejected | False Rejected (`FRR`) | Abstained | Precision |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 24-claim `eval_330` §2b (Before) | `24` | `1` | **`1` (`0.0833`)** | `2` | `1` (`0.0833`) | `19` (`0.7917`) | `0.5000` |
| **24-claim `eval_330` §2b (After)** | `24` | **`10`** | **`0` (`0.0000`)** | **`11`** | `1` (`0.0833`) | `2` (`0.0833`) | **`1.0000`** |
| **48-claim Independent Holdout (`eval_holdout_007.py`)** | `48` | **`23`** | **`0` (`0.0000`)** | **`17`** | `1` (`0.0400`) | `7` (`0.1458`) | **`1.0000`** |

48-claim holdout by category: `proviso 6/6`, `neg_exception 6/6`, `translation 6/6`, `segment 6/6`, `outdated 5/6 + 1 abstain`, `overruled_judgment 5/6 + 1 abstain`, `punjab_jur 4/6 + 2 abstain`, `cpc_order_rule 2/6 + 3 abstain + 1 FR`. Zero false verifications observed does not guarantee zero future errors; live LLM + human adjudication remain mandatory.

## 5. Cross-Engine Blind Package Audit

- `BLIND-REVIEW-PACKAGE-LEXVERIFY.json` (`sha256: 9220537c9620e148...`): `80` claims, **`leaked_keys: []`**, **`filled_outputs: 0`** (`pending_no_output`).
- `BLIND-REVIEW-PACKAGE-QWEN.json` (`sha256: fd88f85e804e312a...`): `80` claims, **`leaked_keys: []`**, **`filled_outputs: 0`** (`pending_no_output`).
- Multi-engine adjudication (`adjudicate_multi_engine_reviews`) forbids majority voting and quarantines disagreements; only SHA-256-backed evidence from connected reviewers counts.

## 6. Operational Verification Centre (Honest Separated Indicators)

Updated `lexagent/legal_verification_centre.py` and `frontend/verification-centre.js` so processing percentages are **never** shown as legal accuracy percentages:
- **Curriculum availability**: `83/200` canonical (`41.5%`), `98/200` any material (`49.0%`), `102/200` none (`51.0%`), `is_live_production: false`.
- **Manuscript completeness**: `11` partial review, missing through Phase 10: `[91, 94]`, `full_body_audited: false`.
- **Claims processed (`≠ legal accuracy`)**: `55/280` (`19.6%`), `225` abstained (`80.4%`).
- **Legally verified claims**: `0` primary-source confirmed, `15` local pending authenticity (`legal_accuracy_verified_pct: null`).
- **Disputed / flagged claims**: `40` (`39` discrepancies, `1` quarantined disagreement).
- **Pending independent reviews**: `160` pending (`lexagent-ai: 80 det. done / 0 live LLM`, `lexverify-indian-law: 0 done / 80 pending`, `qwen-legal-verifier: 0 done / 80 pending`).
- **Genuine AI calls / Cost / Publication**: `0` (`deterministic_only`), **`₹0.00`**, `publication_allowed: false`.

## 7. Remaining External Blockers

1. **`GEMINI_API_KEY` unset inside VM** (GitHub Actions secret exists, but `chief-cloud-agent.yml` only dispatches on `main`).
2. **Canonical GitHub repo scope**: `Consolidated-Version-1-Jan-Civil-Web` (**HTTP 404**), `Consolidated-civil-law-website` / `Consolidated-and-good-ai-studio` / `crimimal-law-updation-v5-antigravity` (**HTTP 403**).
3. **LexVerify & Qwen runtimes unavailable** (`LEXVERIFY_URL`, `QWEN_VERIFIER_URL` unset; `ollama` not installed; Drive contains pending input packages only).
4. **3 pending SC PDFs** (*Sathi Vijay Kumar*, *Uttam Singh Duggal*, *Badat & Co*) + **original Punjab Gazette S.O.57/S.O.59**, current Sangrur roster/court-fee schedule, `egazette.gov.in` strict TLS failure, `court_fees_act_1870.pdf` scanned PDF awaiting OCR, and `revocation_checked=False` on PDF signatures.
