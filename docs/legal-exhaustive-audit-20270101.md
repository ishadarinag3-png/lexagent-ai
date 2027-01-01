# LexAgent — Live Activation, Multilingual RAG & Exhaustive Chapter-33 Audit (2027-01-01)

- **Executed at (UTC)**: `2027-01-01T13:49:35.143022+00:00`
- **Inference Mode**: **`deterministic_only`** (`GEMINI_API_KEY` exists in GitHub Actions repo secrets since `2026-12-27`, **UNSET in this Antigravity VM**; `.github/workflows/chief-cloud-agent.yml` only dispatches on `main`; **`0` live Gemini calls fabricated**; cost **`₹0.00`**)
- **Official Corpus**: **`27` PDFs**, **`8404`** chunks (incl. **COMPLETE BNSS 2023 pp. 1–400**, **5 NEW PHHC/Punjab Rules PDFs**, **2011 & 2013 OCR'd Punjab Gazettes**)
- **Bill Isolation Check**: `pb_rev_2025_bill.pdf` → `collection=unverified_discovery`, `hierarchy_rank=15`, `legislative_status=bill_or_draft_not_enacted` (**NEVER enters `authoritative_source`!**)
- **Exhaustive Chapter-33 Audit**: **`106 / 106`** unique substantive claims audited (**ZERO sampling cap!**), **`530`** persisted `agent_messages` handoffs
- **Publication Gate**: **`publication_allowed: false`** everywhere

## 1. Official Corpus Ingested (`27` PDFs, `8404` chunks)

| Document | Source | Kind | Collection | Chunks | OCR / Mode | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| The Code of Civil Procedure, 1908 (Act 5 of 1908) | `APHC_GOV` | `statute` | `authoritative_source` | `2997` | `text` | `838c1f73f223dc...` |
| The Limitation Act, 1963 (Act 36 of 1963) | `SCLSC_GOV` | `statute` | `authoritative_source` | `223` | `text` | `8c54246c5c981e...` |
| The Specific Relief Act, 1963 (Act 47 of 1963) | `SCLSC_GOV` | `statute` | `authoritative_source` | `123` | `text` | `b249b74a8839b5...` |
| The Commercial Courts Act, 2015 (Act 4 of 2016) | `APHC_GOV` | `statute` | `authoritative_source` | `143` | `text` | `dea56f8890e260...` |
| The Indian Contract Act, 1872 (Act 9 of 1872) | `CAG_GOV` | `statute` | `authoritative_source` | `456` | `text` | `ec598b49cb9be0...` |
| The Indian Evidence Act, 1872 (Act 1 of 1872, repealed w.e.f. 2024-07-01) | `S3WAAS_GOV` | `statute` | `authoritative_source` | `84` | `text` | `a13059b2ec2ba5...` |
| The Bharatiya Sakshya Adhiniyam, 2023 (Act 47 of 2023) | `INDIACODE` | `statute` | `authoritative_source` | `393` | `text` | `554b2b4ae3d9f0...` |
| Punjab Govt Gazette Extra (April 26, 2011) - Punjab Land Revenue Act 1887 Amendment | `PUNJAB_GAZETTE_S3WAAS` | `gazette` | `authoritative_source` | `11` | `tesseract:eng+pan` | `b9b26bbf718064...` |
| PHHC Rules and Orders Vol-V Ch-1-H Video Conferencing Rules (2026) | `PHHC_RULES_S3WAAS` | `rules` | `authoritative_source` | `61` | `text` | `46e7c771758262...` |
| The Bharatiya Nyaya Sanhita, 2023 (Act 45 of 2023) | `APHC_GOV` | `statute` | `authoritative_source` | `818` | `text` | `140d170461774b...` |
| The Bharatiya Nagarik Suraksha Sanhita, 2023 (Act 46 of 2023, COMPLETE p.1-400) | `NCRB_MHA_GOV` | `statute` | `authoritative_source` | `2109` | `text` | `b943f18662141a...` |
| The Punjab Land Revenue Act, 1887 (Punjab Act 17 of 1887) | `INDIACODE` | `statute` | `authoritative_source` | `512` | `text` | `940af6893e169a...` |
| Punjab Govt Gazette - Land Revenue Act Amendment (OCR: cites Punjab Act No. 5 of 2013 & s.115) | `PUNJAB_GAZETTE_S3WAAS` | `gazette` | `authoritative_source` | `10` | `tesseract:eng+pan` | `a4c675b7da1bd3...` |
| The Punjab Land Revenue (Amendment) Bill, 2025 (Bill No. 29-PLA-2025 — PROPOSED, NOT ENACTED) | `NEVA_PUNJAB_GOV` | `bill` | `unverified_discovery` | `11` | `text` | `248d12e05004e7...` |
| PHHC Final Video Conferencing Rules Sept 2026 (bounded p.1-4 OCR) | `PHHC_RULES_S3WAAS` | `rules` | `authoritative_source` | `7` | `text` | `1ae8940ccd7f5e...` |
| PHHC Rules and Orders Vol-I Part A (Court Hours, Petition Box, Filing of Plaints) | `PHHC_RULES_S3WAAS` | `rules` | `authoritative_source` | `11` | `text` | `6ccd728d608740...` |
| PHHC Rules and Orders — Court Fees Payable & Suits Valuation Rules (Punjab) | `PHHC_RULES_S3WAAS` | `rules` | `authoritative_source` | `110` | `text` | `ebd84a7cddb917...` |
| PHHC Rules and Orders Vol-IV Chapter 17 (Copying Agency Rules) | `PHHC_RULES_S3WAAS` | `rules` | `authoritative_source` | `86` | `text` | `31b2e5925a87a5...` |
| The Punjab Stamp Rules, 1934 (Notif. No. 998-E&S) | `PUNJAB_GOV` | `rules` | `authoritative_source` | `75` | `text` | `799e6645e52bb2...` |
| PHHC Model Rules on Video Conferencing (Nyaya Shruti, May 2026 — BNSS s.530) | `PHHC_RULES_S3WAAS` | `rules` | `authoritative_source` | `0` | `text` | `46e7c771758262...` |
| VED PRAKASH VS. HUKAM SINGH | `SCI` | `order` | `authoritative_source` | `1` | `text` | `52f624300d9ec4...` |
| NAWANG JINGDOL VS. STATE OF HARYANA | `SCI` | `order` | `authoritative_source` | `2` | `text` | `54a3a0eec3000e...` |
| JAIDEEPRAJ INFRASTRUCTURE PVT LTD VS. STATE OF MAHARASHTRA | `SCI` | `order` | `authoritative_source` | `2` | `text` | `08921384c72809...` |
| PAWAN KHERA VS. STATE OF UTTAR PRADESH | `SCI` | `judgment` | `authoritative_source` | `54` | `text` | `8e935f70ed2556...` |
| GOVIND UTTAMCHANDANI VS. STATE OF UTTAR PRADESH | `SCI` | `judgment` | `authoritative_source` | `59` | `text` | `d295fab6f0e1d8...` |
| KAMLESH KUMAR VS. THE STATE OF U.P. | `SCI` | `judgment` | `authoritative_source` | `25` | `text` | `66c4aa19290eb4...` |
| PRAVEEN KUMAR VS. THE STATE OF BIHAR | `SCI` | `judgment` | `authoritative_source` | `20` | `text` | `481bb5abe456c8...` |

> **Section-level OCR finding**: `pb_rev_2011_gazette.pdf` (`4` pp, `8,875` chars, `13` section hits, `13` `partition` hits, `Notification No. 19-Leg./2011`) and `pb_rev_2011_s115.pdf` (`7` pp, `13,611` chars, **`Punjab Act No. 5 of 2013`** — corrected title from 2011 to 2013 after section-level OCR check!, `6` section hits, `8` `partition` hits).

## 2. CCA India 2022 Cryptographic Signature Verification — 7 Dec 2026 SCI PDFs

Uses existing [`lexagent/pdf_signature.py`](../lexagent/pdf_signature.py) pinned against `cca-india-2022.pem` + `dsc-intermediates.pem`. All 7 PDFs carry **24 leading newline bytes**, so `as_served.valid=False`; `revocation_checked=False` everywhere, so **`authenticity_confirmed=False`** and **`publication_allowed=False`**.

| Case Name | Kind | Date | Citation | `as_served` Valid | Stripped Valid | Signer / Chain / Validity Finding | Publish |
| --- | --- | --- | --- | --- | --- | --- | --- |
| VED PRAKASH VS. HUKAM SINGH | `final_order` | `2026-12-30` | `unavailable` | `False` | `False` | Signed by Deepak Guglani, SUPREME COURT OF INDIA on 2026-12-30, outside certificate validity (e | `False` |
| NAWANG JINGDOL VS. STATE OF HARYANA | `interim_order` | `2026-12-30` | `unavailable` | `False` | `False` | Signed by Deepak Guglani, SUPREME COURT OF INDIA on 2026-12-30, outside certificate validity (e | `False` |
| JAIDEEPRAJ INFRASTRUCTURE PVT LTD VS. STATE OF MAHARASHTRA | `interim_order` | `2026-12-30` | `unavailable` | `False` | `False` | Signed by Deepak Guglani, SUPREME COURT OF INDIA on 2026-12-30, outside certificate validity (e | `False` |
| PAWAN KHERA VS. STATE OF UTTAR PRADESH | `final_judgment` | `2026-12-18` | `2026 INSC 1407` | `False` | `False` | Signed by Jayant Kumar Arora, SUPREME COURT OF INDIA on 2026-12-18, outside certificate validit | `False` |
| GOVIND UTTAMCHANDANI VS. STATE OF UTTAR PRADESH | `final_judgment` | `2026-12-18` | `2026 INSC 1399` | `False` | `True` | MINI, Supreme Court of India; chains to CN=CCA India 2022,O=India PKI,C=IN; signed 2026-12-18;  | `False` |
| KAMLESH KUMAR VS. THE STATE OF U.P. | `final_judgment` | `2026-12-18` | `2026 INSC 1398` | `False` | `True` | ABHINAV KUMAR, Supreme Court of India; chains to CN=CCA India 2022,O=India PKI,C=IN; signed 202 | `False` |
| PRAVEEN KUMAR VS. THE STATE OF BIHAR | `final_judgment` | `2026-12-18` | `2026 INSC 1396` | `False` | `False` | Signed by CHANDRESH, Supreme Court of India on 2026-12-18, outside certificate validity (ended  | `False` |

## 3. Multilingual Legal RAG Benchmark (30 Queries: 15 PA→EN + 15 HI→EN, ₹0.00 Local)

Metrics format: `Recall@1 / Recall@5 / Recall@10 / MRR`.

| Model / Backend | Term Map | PA→EN (`R@1 / R@5 / R@10 / MRR`) | HI→EN (`R@1 / R@5 / R@10 / MRR`) | All (`R@1 / MRR`) |
| --- | --- | --- | --- | --- |
| `local_subword_dense_v1` | `False` | `0.1333` / `0.1333` / `0.3333` / `0.2005` | `0.0` / `0.1333` / `0.4667` / `0.1328` | `0.0667` / `0.1666` |
| `local_subword_dense_v1` | `True` | `0.7333` / `0.8667` / `1.0` / `0.7907` | `0.7333` / `0.8667` / `0.9333` / `0.8048` | `0.7333` / `0.7978` |
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | `False` | `0.2667` / `0.6` / `0.8` / `0.4582` | `0.7333` / `0.9333` / `1.0` / `0.8167` | `0.5` / `0.6374` |
| `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` | `True` | `0.8667` / `0.9333` / `1.0` / `0.9` | `0.9333` / `1.0` / `1.0` / `0.95` | `0.9` / `0.925` |
| `intfloat/multilingual-e5-large` | `False` | `1.0` / `1.0` / `1.0` / `1.0` | `0.9333` / `1.0` / `1.0` / `0.9667` | `0.9667` / `0.9833` |
| `intfloat/multilingual-e5-large` | `True` | `0.9333` / `1.0` / `1.0` / `0.95` | `0.9333` / `1.0` / `1.0` / `0.9667` | `0.9333` / `0.9583` |
| `Qwen/Qwen3-Embedding-0.6B-Q` | `False` | `0.5333` / `0.9333` / `1.0` / `0.7083` | `0.8` / `1.0` / `1.0` / `0.8889` | `0.6667` / `0.7986` |
| `Qwen/Qwen3-Embedding-0.6B-Q` | `True` | `0.9333` / `1.0` / `1.0` / `0.95` | `0.9333` / `1.0` / `1.0` / `0.9556` | `0.9333` / `0.9528` |

## 4. Complete Deduplicated Claim Inventory — Accessible `legal-practice-academy-fullstack` Chapters 21–40

> **Repository access honesty**: `Consolidated-Version-1-Jan-Civil-Web` (**HTTP 404** via this Antigravity GitHub App token — user's own connector sees it!), `Consolidated-civil-law-website` (**HTTP 403**), `Consolidated-and-good-ai-studio` (**HTTP 403**), and `crimimal-law-updation-v5-antigravity` (**HTTP 403**). Chapters **80, 86, 87, 88, 89, 90, 93, 95** remain unreadable until the Antigravity GitHub App installation is granted access. Below is the **complete deduplicated inventory** across accessible Chapters 21–40 (**`1699`** unique substantive claims — **NOT** substituted for Ch. 80–95).

| Chapter | Title | Para | Table | List | Specimen | MCQ | PA/HI | **Total Unique** |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `Chapter-21` | Contractual Rights | `56` | `19` | `2` | `2` | `0` | `32` | **`79`** |
| `Chapter-22` | Sale of Goods, Partnership, Agency and Busines | `48` | `19` | `2` | `2` | `0` | `31` | **`71`** |
| `Chapter-23` | Ownership, Possession and Transfer of Property | `52` | `13` | `2` | `1` | `0` | `36` | **`68`** |
| `Chapter-24` | Sale Deed, Mortgage, Lease, Gift and Registrat | `51` | `9` | `2` | `0` | `0` | `28` | **`62`** |
| `Chapter-25` | Inheritance, Wills and Succession | `58` | `9` | `2` | `0` | `0` | `25` | **`69`** |
| `Chapter-26` | Matrimonial Rights, Maintenance and Guardiansh | `37` | `12` | `2` | `2` | `0` | `21` | **`53`** |
| `Chapter-27` | Punjab Revenue Law and Agricultural Land Right | `78` | `21` | `4` | `1` | `0` | `51` | **`104`** |
| `Chapter-28` | Tenancy, Rent and Village Common Lands | `69` | `25` | `3` | `2` | `0` | `39` | **`99`** |
| `Chapter-29` | Tort, Negligence, Nuisance and Civil Liability | `34` | `12` | `2` | `1` | `0` | `21` | **`49`** |
| `Chapter-30` | Consumer, Banking, Employment, Commercial and  | `62` | `13` | `2` | `1` | `0` | `21` | **`78`** |
| `Chapter-31` | Chapter 31: Recovery of Money and Contractual  | `94` | `31` | `1` | `3` | `0` | `50` | **`129`** |
| `Chapter-32` | Chapter 32: Declaration of Civil Rights ( ਸਿਵਲ | `85` | `26` | `3` | `1` | `0` | `31` | **`115`** |
| `Chapter-33` | Chapter 33: Permanent and Mandatory Injunction | `74` | `25` | `3` | `4` | `0` | `35` | **`106`** |
| `Chapter-34` | Chapter 34: Recovery of Possession and Mesne P | `94` | `26` | `1` | `1` | `0` | `38` | **`122`** |
| `Chapter-35` | Chapter 35: Specific Performance of Contract ( | `51` | `21` | `1` | `1` | `0` | `25` | **`74`** |
| `Chapter-36` | Chapter 36: Cancellation and Rectification of  | `69` | `18` | `2` | `1` | `0` | `30` | **`90`** |
| `Chapter-37` | Chapter 37: Partition and Separate Possession  | `57` | `12` | `2` | `1` | `0` | `23` | **`72`** |
| `Chapter-38` | Chapter 38: Accounts, Mortgage and Business Di | `68` | `13` | `2` | `2` | `0` | `28` | **`85`** |
| `Chapter-39` | Chapter 39: Compensation and Statutory Relief  | `24` | `22` | `1` | `0` | `0` | `10` | **`47`** |
| `Chapter-40` | Chapter 40: Alternative Remedies, Consequentia | `97` | `25` | `3` | `2` | `0` | `36` | **`127`** |

## 5. 100% Exhaustive Audit of `Chapter-33` (`106 / 106` Unique Claims, Zero Sampling)

- **Title**: `Chapter 33: Permanent and Mandatory Injunction ( ਪੱਕੀ ਰੋਕ ਅਤੇ ਲਾਜ਼ਮੀ ਅਦਾਲਤੀ ਹੁਕਮ )` (`content-source/phase04-content.js`, SHA-256 `b1a444c56480aeba...`)
- **By Status**: `{"abstained_insufficient_evidence": 82, "verified_local_corpus_pending_authenticity": 7, "discrepancy_detected": 15, "rejected_contradicted": 1, "quarantined_disagreement": 1}`
- **By Element Kind × Status**: `{"table_row": {"abstained_insufficient_evidence": 21, "verified_local_corpus_pending_authenticity": 3, "discrepancy_detected": 1}, "specimen": {"abstained_insufficient_evidence": 4}, "list_item": {"discrepancy_detected": 2, "abstained_insufficient_evidence": 1}, "paragraph": {"abstained_insufficient_evidence": 56, "discrepancy_detected": 12, "verified_local_corpus_pending_authenticity": 4, "rejected_contradicted": 1, "quarantined_disagreement": 1}}`

### 5a. Flagged Discrepancies / Outdated / Contradicted (`16` claims, showing up to 30)

| # | Element | Status | Task ID | Real Academy Claim | Pinpoint Primary Source | Issue / Proviso Alert |
| --- | --- | --- | --- | --- | --- | --- |
| `20` | `table_row` | `discrepancy_detected` | `ltsk_250bba5dcde0` | Court fee Fixed e-Court Fee (Verify live Punjab Fixed Court Fee per relief at SHCIL Counter). | The Code of Civil Procedure, 1908 (Act 5 | 143. Postage.—Postage, where charge (p.79) | Source chunk ldoc_6cfc666abc62_c1262 (p.79) or its same-section continuation contains a proviso/exception abse |
| `30` | `list_item` | `discrepancy_detected` | `ltsk_1a1e034e6bf7` | Circumstances in Which Injunction MUST Be Refused (Section 41 SRA) ☆ | The Specific Relief Act, 1963 (Act 47 of | 41. Injunction when refused.—An inj (p.15) | Source chunk ldoc_4ebc93db2f57_c0112 (p.15) or its same-section continuation contains a proviso/exception abse |
| `31` | `list_item` | `discrepancy_detected` | `ltsk_391f3a289c5c` | Limitation Analysis ( ਕਾਨੂੰਨੀ ਮਿਆਦ ) ☆ | The Limitation Act, 1963 (Act 36 of 1963 | 30. Provision for suits, etc., for  (p.10) | Source chunk ldoc_567fe21961e8_c0068 (p.10) or its same-section continuation contains a proviso/exception abse |
| `35` | `paragraph` | `discrepancy_detected` | `ltsk_4a07b123bbac` | Section 41 Specific Relief Act, 1963 ਅਧੀਨ ਉਹ ਸਾਰੇ ਹਾਲਾਤ ਪਛਾਣਨੇ ਜਿੱਥੇ ਅਦਾਲਤ Injunction ਦੇਣ ਤੋਂ ਸਖ਼ਤ ਇਨਕਾਰ ਕਰ ਦਿ | The Specific Relief Act, 1963 (Act 47 of | 41. Injunction when refused.—An inj (p.15) | Source chunk ldoc_4ebc93db2f57_c0112 (p.15) or its same-section continuation contains a proviso/exception abse |
| `38` | `paragraph` | `discrepancy_detected` | `ltsk_b83c2b98cc61` | Type of Injunction / Order | The Code of Civil Procedure, 1908 (Act 5 | 4. Order for injunction may be disc (p.212) | Source chunk ldoc_6cfc666abc62_c2259 (p.212) or its same-section continuation contains a proviso/exception abs |
| `39` | `paragraph` | `discrepancy_detected` | `ltsk_476b0b439a8e` | Practical Punjab Example | The Bharatiya Nyaya Sanhita, 2023 (Act 4 | 32. Act to which a person is compel (p.26) | Source chunk ldoc_bbc3c0753e4f_c0407 (p.26) or its same-section continuation contains a proviso/exception abse |
| `51` | `paragraph` | `discrepancy_detected` | `ltsk_2671e9fdcca9` | No Bar under Section 41 SRA (e.g., equally efficacious remedy available, or Plaintiff's own inequitable conduc | The Specific Relief Act, 1963 (Act 47 of | 41. Injunction when refused.—An inj (p.15) | Source chunk ldoc_4ebc93db2f57_c0112 (p.15) or its same-section continuation contains a proviso/exception abse |
| `54` | `paragraph` | `discrepancy_detected` | `ltsk_6beb4a833eb7` | Section 41 Specific Relief Act, 1963 ਅਧੀਨ ਅਦਾਲਤ Injunction ਨਹੀਂ ਦੇ ਸਕਦੀ ਜੇਕਰ : | The Specific Relief Act, 1963 (Act 47 of | 41. Injunction when refused.—An inj (p.15) | Source chunk ldoc_4ebc93db2f57_c0112 (p.15) or its same-section continuation contains a proviso/exception abse |
| `70` | `paragraph` | `rejected_contradicted` | `ltsk_ca8f37953acf` | 136 Proviso): NO Limitation Period (enforceable whenever violated!). | The Limitation Act, 1963 (Act 36 of 1963 | 136. For the execution of any decre (p.24) | Polarity/negation mismatch against authoritative source text.; Source chunk ldoc_567fe21961e8_c0222 (p.24) or  |
| `72` | `paragraph` | `discrepancy_detected` | `ltsk_15921e0aca58` | Urgent Filing: Plaint + Order XXXIX Rules 1 & 2 Application + Supporting Affidavit + Site Plan + Photos (with  | The Code of Civil Procedure, 1908 (Act 5 | 3. Matters to which affidavits shal (p.144) | Source chunk ldoc_6cfc666abc62_c1720 (p.144) or its same-section continuation contains a proviso/exception abs |
| `90` | `paragraph` | `discrepancy_detected` | `ltsk_5a36e0a7af89` | Common mistake: Omitting Order XXXIX Rule 3 Compliance Affidavit After Ex-Parte Stay: Stay ਅਗਲੀ ਤਾਰੀਖ਼ ' ਤੇ Va | The Code of Civil Procedure, 1908 (Act 5 | 3. Matters to which affidavits shal (p.144) | Source chunk ldoc_6cfc666abc62_c1720 (p.144) or its same-section continuation contains a proviso/exception abs |
| `91` | `paragraph` | `discrepancy_detected` | `ltsk_ebfa8917ca38` | Omitting Order XXXIX Rule 3 Compliance Affidavit After Ex-Parte Stay: Stay ਅਗਲੀ ਤਾਰੀਖ਼ ' ਤੇ Vacate ਹੋ ਜਾਂਦਾ ਹੈ | The Code of Civil Procedure, 1908 (Act 5 | 3. Matters to which affidavits shal (p.144) | Source chunk ldoc_6cfc666abc62_c1720 (p.144) or its same-section continuation contains a proviso/exception abs |
| `96` | `paragraph` | `discrepancy_detected` | `ltsk_cfa058e4f08a` | Section 41 SRA ਦੇ ਕੋਈ 4 ਆਧਾਰ ਦੱਸੋ ਜਿੱਥੇ Injunction ਰੱਦ ਹੁੰਦੀ ਹੈ । (Key: Equally efficacious remedy 41(h), Uncl | The Specific Relief Act, 1963 (Act 47 of | 41. Injunction when refused.—An inj (p.15) | Source chunk ldoc_4ebc93db2f57_c0112 (p.15) or its same-section continuation contains a proviso/exception abse |
| `97` | `paragraph` | `discrepancy_detected` | `ltsk_b13fbbede24d` | Injunction Order ਪ੍ਰਾਪਤ ਕਰਨਾ ਅਤੇ ਉਸ ਨੂੰ Enforce ( ਲਾਗੂ ) ਕਰਵਾਉਣਾ ਵਿੱਚ ਕੀ ਫ਼ਰਕ ਹੈ ? | The Limitation Act, 1963 (Act 36 of 1963 | 136. For the execution of any decre (p.24) | Source chunk ldoc_567fe21961e8_c0222 (p.24) or its same-section continuation contains a proviso/exception abse |
| `98` | `paragraph` | `discrepancy_detected` | `ltsk_c3808b52b1ee` | (Key: Order 39 Rule 2A for interim stay; Order 21 Rule 32(1) & (5) for final decree + Police help u/s 151.) | The Code of Civil Procedure, 1908 (Act 5 | 5. Stay by Appellate Court.—(I) An  (p.216) | Source chunk ldoc_6cfc666abc62_c2283 (p.216) or its same-section continuation contains a proviso/exception abs |
| `100` | `paragraph` | `discrepancy_detected` | `ltsk_ffe2bb3eb669` | 41(ha)); CPC (Order XXXIX Rules 1, 2, 2A, 3, 3A, 4; Sec. | The Code of Civil Procedure, 1908 (Act 5 |  (p.339) | Source chunk ldoc_6cfc666abc62_c2996 (p.339) or its same-section continuation contains a proviso/exception abs |

### 5b. Provisionally Supported Claims (`7` claims, pending authenticity/live-Gemini confirmation)

| # | Element | Task ID | Real Academy Claim | Pinpoint Primary Source | Source SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `2` | `table_row` | `ltsk_2755813a45e8` | 1. Permanent / Perpetual Injunction Trial ਤੋਂ ਬਾਅਦ Final Decree ਰਾਹੀਂ ਹਮੇਸ਼ਾ ਲਈ ਲਗਾਈ ਗਈ ਰੋਕ (Sec. 37(2) & | The Specific Relief Act, 1963 (Act 47 of | 37. Temporary and perpetual injunct (p.14) | `b249b74a8839b553...` |
| `5` | `table_row` | `ltsk_e30e2ff002c0` | 4. Mandatory Injunction ਕਿਸੇ ਨੂੰ ਕੋਈ ਖ਼ਾਸ ਕੰਮ ਕਰਨ ਦਾ ਲਾਜ਼ਮੀ ਹੁਕਮ ਦੇਣਾ (DO X — Sec. 39 SRA)। ਗੁਆਂਢੀ ਵੱਲੋਂ  | The Specific Relief Act, 1963 (Act 47 of | 39. Mandatory injunctions.—When, to (p.14) | `b249b74a8839b553...` |
| `24` | `table_row` | `ltsk_16946950b203` | Mandatory Injunction ਲਾਜ਼ਮੀ ਅਦਾਲਤੀ ਹੁਕਮ ਮੈਂਡੇਟਰੀ ਇੰਜੰਕਸ਼ਨ ਕੋਈ ਕੰਮ ਕਰਨ ( ਜਿਵੇਂ ਕੰਧ ਢਾਹੁਣ ) ਦਾ ਹੁਕਮ (Sec. 3 | The Specific Relief Act, 1963 (Act 47 of | 39. Mandatory injunctions.—When, to (p.14) | `b249b74a8839b553...` |
| `68` | `paragraph` | `ltsk_e291ac409551` | 113): 3 years from when right to sue accrues (for continuing trespass/obstruction, fresh cause of action  | The Limitation Act, 1963 (Act 36 of 1963 | 113. Any suit for which no period o (p.21) | `8c54246c5c981e89...` |
| `69` | `paragraph` | `ltsk_70f66672ab51` | 135): Strictly 3 years from the date of decree! | The Limitation Act, 1963 (Act 36 of 1963 | 135. For the enforcement of a decre (p.24) | `8c54246c5c981e89...` |
| `79` | `paragraph` | `ltsk_910f674826af` | PRAYER: Dismiss the application under Order XXXIX Rules 1 & 2 CPC with costs. | The Code of Civil Procedure, 1908 (Act 5 | 105. Hearing of application.—(1) Th (p.174) | `838c1f73f223dc8d...` |
| `81` | `paragraph` | `ltsk_fdea6b7a8c83` | STAY ORDER DATED 06.12.2026 | NAWANG JINGDOL VS. STATE OF HARYANA |  (p.1) | `54a3a0eec3000eb1...` |

### 5c. Bilingual Correction Proposals & Unified GitHub Diffs (`10` generated)

```diff
--- a/content-source/phase04-content.js
+++ b/content-source/phase04-content.js
@@ -1 +1 @@
-Court fee Fixed e-Court Fee (Verify live Punjab Fixed Court Fee per relief at SHCIL Counter).
+Court fee Fixed e-Court Fee (Verify live Punjab Fixed Court Fee per relief at SHCIL Counter). [REVIEW REQUIRED — attach verified statutory proviso / pinpoint authority (143. Postage.—Postage, where chargeable on a notic p.79) before publication.]
```
```diff
--- a/content-source/phase04-content.js
+++ b/content-source/phase04-content.js
@@ -1 +1 @@
-Circumstances in Which Injunction MUST Be Refused (Section 41 SRA) ☆
+Circumstances in Which Injunction MUST Be Refused (Section 41 SRA) ☆ [REVIEW REQUIRED — attach verified statutory proviso / pinpoint authority (41. Injunction when refused.—An injunction cannot  p.15) before publication.]
```
```diff
--- a/content-source/phase04-content.js
+++ b/content-source/phase04-content.js
@@ -1 +1 @@
-Limitation Analysis ( ਕਾਨੂੰਨੀ ਮਿਆਦ ) ☆
+Limitation Analysis ( ਕਾਨੂੰਨੀ ਮਿਆਦ ) ☆ [REVIEW REQUIRED — attach verified statutory proviso / pinpoint authority (30. Provision for suits, etc., for which the presc p.10) before publication.]
```
```diff
--- a/content-source/phase04-content.js
+++ b/content-source/phase04-content.js
@@ -1 +1 @@
-Section 41 Specific Relief Act, 1963 ਅਧੀਨ ਉਹ ਸਾਰੇ ਹਾਲਾਤ ਪਛਾਣਨੇ ਜਿੱਥੇ ਅਦਾਲਤ Injunction ਦੇਣ ਤੋਂ ਸਖ਼ਤ ਇਨਕਾਰ ਕਰ ਦਿੰਦੀ ਹੈ ।
+Section 41 Specific Relief Act, 1963 ਅਧੀਨ ਉਹ ਸਾਰੇ ਹਾਲਾਤ ਪਛਾਣਨੇ ਜਿੱਥੇ ਅਦਾਲਤ Injunction ਦੇਣ ਤੋਂ ਸਖ਼ਤ ਇਨਕਾਰ ਕਰ ਦਿੰਦੀ ਹੈ । [REVIEW REQUIRED — attach verified statutory proviso / pinpoint authority (41. Injunction when refused.—An injunction cannot  p.15) before publication.]
```
```diff
--- a/content-source/phase04-content.js
+++ b/content-source/phase04-content.js
@@ -1 +1 @@
-Type of Injunction / Order
+Type of Injunction / Order [REVIEW REQUIRED — attach verified statutory proviso / pinpoint authority (4. Order for injunction may be discharged, varied  p.212) before publication.]
```
```diff
--- a/content-source/phase04-content.js
+++ b/content-source/phase04-content.js
@@ -1 +1 @@
-Practical Punjab Example
+Practical Punjab Example [REVIEW REQUIRED — attach verified statutory proviso / pinpoint authority (32. Act to which a person is compelled by threats. p.26) before publication.]
```
```diff
--- a/content-source/phase04-content.js
+++ b/content-source/phase04-content.js
@@ -1 +1 @@
-No Bar under Section 41 SRA (e.g., equally efficacious remedy available, or Plaintiff's own inequitable conduct).
+No Bar under Section 41 SRA (e.g., equally efficacious remedy available, or Plaintiff's own inequitable conduct). [REVIEW REQUIRED — attach verified statutory proviso / pinpoint authority (41. Injunction when refused.—An injunction cannot  p.15) before publication.]
```
```diff
--- a/content-source/phase04-content.js
+++ b/content-source/phase04-content.js
@@ -1 +1 @@
-Section 41 Specific Relief Act, 1963 ਅਧੀਨ ਅਦਾਲਤ Injunction ਨਹੀਂ ਦੇ ਸਕਦੀ ਜੇਕਰ :
+Section 41 Specific Relief Act, 1963 ਅਧੀਨ ਅਦਾਲਤ Injunction ਨਹੀਂ ਦੇ ਸਕਦੀ ਜੇਕਰ : [REVIEW REQUIRED — attach verified statutory proviso / pinpoint authority (41. Injunction when refused.—An injunction cannot  p.15) before publication.]
```
```diff
--- a/content-source/phase04-content.js
+++ b/content-source/phase04-content.js
@@ -1 +1 @@
-136 Proviso): NO Limitation Period (enforceable whenever violated!).
+136 Proviso): NO Limitation Period (enforceable whenever violated!). [REVIEW REQUIRED — attach verified statutory proviso / pinpoint authority (136. For the execution of any decree p.24) before publication.]
```
```diff
--- a/content-source/phase04-content.js
+++ b/content-source/phase04-content.js
@@ -1 +1 @@
-Urgent Filing: Plaint + Order XXXIX Rules 1 & 2 Application + Supporting Affidavit + Site Plan + Photos (with Sec.
+Urgent Filing: Plaint + Order XXXIX Rules 1 & 2 Application + Supporting Affidavit + Site Plan + Photos (with Sec. [REVIEW REQUIRED — attach verified statutory proviso / pinpoint authority (3. Matters to which affidavits shall be confined.— p.144) before publication.]
```

## 6. Benchmark Safeguard Regression Check (`BENCH_210` & `HOLDOUT_60`, `deterministic_only`)

- **`BENCH_210`**: `{"total": 210, "expected_valid": 60, "expected_invalid": 150, "true_verified": 20, "false_verified": 0, "true_flagged_or_rejected": 110, "false_rejected": 18, "abstained_on_valid": 22, "abstained_on_invalid": 40, "false_verification_rate": 0.0, "precision": 1.0, "recall": 0.3333, "false_rejection_rate": 0.3, "abstention_rate": 0.2952}`
- **`HOLDOUT_60`**: `{"total": 60, "expected_valid": 15, "expected_invalid": 45, "true_verified": 5, "false_verified": 0, "true_flagged_or_rejected": 31, "false_rejected": 0, "abstained_on_valid": 10, "abstained_on_invalid": 14, "false_verification_rate": 0.0, "precision": 1.0, "recall": 0.3333, "false_rejection_rate": 0.0, "abstention_rate": 0.4}`

## 7. Cross-Engine Coordination Check (`LexAgent ↔ LexVerify ↔ Qwen`)

- **Canonical interop bundle (`lexagent.legal.evidence.v1`)**: `exported=25`, `round_trip_imported=0`, `duplicates_skipped=25`, `publication_allowed=False`
- **Live blind cross-engine dispatch (`LEXVERIFY_URL` / `QWEN_VERIFIER_URL` unset)**:

```json
{
  "schema_version": "lexagent.legal.evidence.v1",
  "blind_to_proposer": true,
  "connected_engines": 0,
  "engines": {
    "lexverify-indian-law": {
      "engine_connected": false,
      "status": "not_configured",
      "detail": "No endpoint URL configured for lexverify-indian-law (env unset / repository not shared)."
    },
    "qwen-legal-verifier": {
      "engine_connected": false,
      "status": "not_configured",
      "detail": "No endpoint URL configured for qwen-legal-verifier (env unset / repository not shared)."
    }
  },
  "publication_allowed": false
}
```

## 8. Remaining External Blockers (Honest, Unbypassed)

1. **Live Gemini execution inside VM**: `GEMINI_API_KEY` is stored in GitHub Actions repo secrets (`2026-12-27`), NOT in this VM; `chief-cloud-agent.yml` only dispatches on `main`. Provide key via credential prompt (or authorize merge/dispatch with provisioned Firestore `lex_budget_authority`) for genuine live Stage-1 Gemini verification.
2. **GitHub App installation scope**: Add `Consolidated-Version-1-Jan-Civil-Web`, `Consolidated-civil-law-website`, `Consolidated-and-good-ai-studio`, and `crimimal-law-updation-v5-antigravity` under **GitHub → Settings → Applications → Antigravity** so Chapters 80–95 and Criminal Law V5 can be audited directly.
3. **Live LexVerify & Qwen engines**: No repos or HTTPS endpoints shared yet (`connected_engines=0`, `status='not_configured'`).
4. **Revocation / CA / Portal checks**: `revocation_checked=False` on all 7 SCI PDFs (and 5/7 carry expired DSC certs on the self-declared signing date!); `EGAZETTE` TLS, `PHHC` connection refused, `PUNJAB_GOV`/`REVENUE_PUNJAB` timeouts, `SCR_SCI`/`ECOURTS` CAPTCHAs remain unbypassed.

## 9. Honest Audit Quality Notes (`Chapter-33`, `deterministic_only`)

- **SHA-256 duplicate caught**: `PHHC Model Rules on Video Conferencing (Nyaya Shruti, May 2026)` matched `46e7c771758262...` (identical to the earlier `Vol-V Ch-1-H` PDF) and was cleanly deduplicated (`0` duplicate chunks). Combined with `pb_rev_2025_bill.pdf` isolated in `unverified_discovery`, **`25`** unique enacted/judicial records entered `authoritative_source`.
- **Shorthand vs polarity finding (`#70`, `ltsk_ca8f37953acf`)**: `"136 Proviso): NO Limitation Period (enforceable whenever violated!)"` correctly matched **Limitation Act, 1963 Art. 136 Proviso (p. 24)**, which states perpetual-injunction execution *"shall not be subject to any period of limitation."* The deterministic polarity check flagged `"NO Limitation Period"` as `rejected_contradicted` — a clear real-world example of why **live Gemini semantic entailment** is needed alongside deterministic guards.
- **Heading & loose-retrieval noise (NOT fabricated as chapter errors)**: `#31` (`Limitation Analysis`), `#38` (`Type of Injunction / Order`), and `#39` (`Practical Punjab Example`) are short UI/table headings; `#20` (`Court fee Fixed e-Court Fee`) matched CPC s. 143 (`Postage`, p. 79); and `#81` (`STAY ORDER DATED 06.12.2026`) loosely matched `NAWANG JINGDOL` on generic `"stay order"`/`"2026"` tokens. Human/Gemini review is required before turning any flagged item into a PR against the Academy repo.
- **`MCQ: 0` explanation**: Chapters 21–40 in `legal-practice-academy-fullstack` store self-check items as prose Q&A prompts with `(Key: ...)` (e.g. `#96`–`#98`), rather than `Option A)` MCQs, so they were extracted under `paragraph` rather than `mcq`.
- **Packaging invariant**: `fastembed`, `onnxruntime`, `numpy`, and `tesseract-ocr` are **NOT** added to `requirements.txt`; Cloud Run and GitHub Actions CI remain lean with pure-Python fallbacks.

