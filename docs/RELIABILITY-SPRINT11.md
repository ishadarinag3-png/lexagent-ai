# Sprint 11 — Reliability v3, Multilingual Hybrid RAG (E5-Large), Selective 2-Hop GraphRAG & Drive Checkpoints

Strict **₹0** · Offline (`HF_HUB_OFFLINE=1`, zero live API calls) · `publication_allowed=false` · Gate 0 **OPEN** · Level A **0** · Human validation **0/162** (engineering signal, not legal sign-off).
Base: CI-green **PR #51** (`feat/agentic-hybrid-graphrag-integration` @ `c190d5432f9084d435fb2c5753088adbe6de5f41`, CI [`53251406289`](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53251406289)).
Isolated branch: **`feat/sprint11-rag-graph-reliability`** (PR #52, credentials, and activation workflows untouched).

---

## 1. Engineering Changes

1. **`lexagent/reliability_sprint11.py` (`decide_v3`, wraps frozen Sprint 09 & Sprint 10 modules without editing them; SHA-256 of `reliability_sprint10.py` verified unchanged):**
   - Strict Roman-numeral boundary on `Order` refs (`"order it"` / `"order is"` no longer parse as `Order I`).
   - Native-script citation parsing for Punjabi Gurmukhi (`ਧਾਰਾ`/`ਦਫ਼ਾ`/`ਆਰਟੀਕਲ`/`ਆਰਡਰ`) and Hindi Devanagari (`धारा`/`दफा`/`अनुच्छेद`/`आदेश`) with Indic digit normalization.
   - Full-tuple cross-reference grounding (repairs Sprint 10 post-freeze **`Order VI Rule 15C`** flaw: prefix `"vi"` alone never exempts a fabricated sub-rule).
   - Parenthesised reporter citations (`(2098) 9 SCC 412`) caught directly inside `v3`.
   - Expanded EN/PA/HI exclusion markers (`ਤੋਂ ਇਲਾਵਾ`, `के अतिरिक्त`, `को छोड़कर`, etc.).
   - Structural premise + polarity contradiction checks (Art. 141 universal-vs-subset binding, Art. 227(4) Armed Forces tribunal bar, caveat indefinite validity vs 90-day expiry, Art. 14 equal-protection denial permission, RBD `>2 yr` DM tier mismatch).
   - Temporal & authority-bracket checks (broader delay stems, top-1 amendment-year check eliminating cross-statute year bleed, exact calendar date EN/PA/HI, 1928 historical-as-current).
   - 15-State/UT jurisdiction-mismatch guard stripping `"Punjab and Haryana High Court"` court-title noise.
2. **`lexagent/retrieval_sprint11.py`:** Adds 39 general EN/PA/HI civil/constitutional/procedural legal triples (`expand_sprint11_terms`, `expand_query_v3`) complementing Sprint 05 dictionary & Sprint 04 transliteration (retrieval aid only, never evidence of law).
3. **`lexagent/graph_sprint11.py`:** Cycle-safe bounded 2-hop verified-only GraphRAG BFS (`max_hops=2`, `treatment` edges strictly excluded, zero treatment inferred from citation, selective activation leaving plain single-section queries untouched, `multihop_evidence_pack()` with blocked-destination alerts).
4. **`lexagent/runtime_pipeline.py`:** Wired `expand_query_v3` into `expand_runtime_query()`, `sprint11_v3` (`decide_v3`) as a downgrade-only layer alongside `sprint07` and `sprint10_v2` (preserving all Sprint 10 runtime parity assertions), and `multihop_evidence_pack()` into `_graph_evidence()` / `search()`.
5. **`lexagent/colab_embeddings.py` + `scripts/colab_benchmark_embeddings.py` + `docs/SPRINT11-COLAB-DRIVE-GUIDE.md`:** Stdlib-only WAL-safe Drive-resumable SQLite checkpoints (`pending_chunks`, `PRAGMA integrity_check`, SHA-256 manifest, corrupt-backup refusal, embedding-only return import preserving operational tables, `publication_allowed=False`) and resumable E5-Large vs BGE-M3 benchmark runner.

---

## 2. Hardware & Embedding Model Availability (Honest Disclosure)

- **GPU / Colab:** `nvidia-smi` absent (`no_gpu`). **Colab GPU unavailable in this VM.**
- **CPU / RAM:** 4 vCPUs, 15 GiB RAM (14 GiB available), `fastembed 0.10.1`, `onnxruntime 1.32.0`.
- **`intfloat/multilingual-e5-large` (1024-dim ONNX):** Cached locally in `/tmp/fastembed_cache` (2.1 GB); **genuine offline CPU evaluation executed** (`HF_HUB_OFFLINE=1`, 356 texts encoded in `106.27 s` / `298.52 ms/text` on S11 challenge, `103.88 s` on S10 regression; L2-normalized because raw ONNX output norm = `28.91`).
- **`BAAI/bge-m3`:** **NOT cached locally; no external download performed (`status: not_run_no_colab_gpu_and_not_cached_locally`).** Use `scripts/colab_benchmark_embeddings.py --allow-download` on a free Google Colab T4/L4 GPU with Drive checkpoints to compare BGE-M3 side-by-side.

---

## 3. Fresh Independent Frozen Sprint 11 Challenge (`data/sprint11_challenge/`)

- **162 queries** (EN 54 / PA 54 / HI 54, 81 answer / 81 abstain, 54 new propositions × 54 families).
- Frozen **before** single-shot `evaluate_once()`. Verified against **ALL 9 prior sets** (incl. Sprint 10 dev & challenge): **`exact_overlap = 0`**, **`overall_max_jaccard = 0.6897`** (`< 0.70`, zero near-twins). Prior-set SHA-256 hashes verified unchanged before/after.
- Same `decide_v3` layer across all 4 systems; **zero tuning performed after seeing results.**

| System | Decision Acc. | R@1 | R@5 | R@10 | MRR | nDCG@10 | Cite Acc. | Correct Abst. | FP | FN | Fab. Cite Rej. | Latency mean/p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `sparse` | 0.9321 | 0.6296 | 0.9259 | 0.9259 | 0.7757 | 0.8141 | 0.7451 | 0.9506 | 4 | 7 | 1.0000 | 0.30 / 0.49 |
| `dense_e5l` | 0.9198 | **0.9136** | 1.0000 | 1.0000 | **0.9733** | **0.9802** | 0.9608 | **0.8519** | **12** | 1 | 1.0000 | 7.45 / 9.56 |
| `hybrid_v3` | 0.9136 | 0.9012 | 1.0000 | 1.0000 | 0.9691 | 0.9772 | **1.0000** | 0.8395 | 13 | 1 | 1.0000 | 15.11 / 19.65 |
| `hybrid_graph_v3` | 0.9136 | 0.9012 | 1.0000 | 1.0000 | 0.9691 | 0.9772 | **1.0000** | 0.8395 | 13 | 1 | 1.0000 | 15.17 / 19.71 |

**Per-language (`hybrid_v3`):** EN `R@1 0.9259` (`FP=4, FN=0`) · PA **`R@1 0.8889`** (`FP=3, FN=0`) · HI `R@1 0.8889` (`FP=6, FN=1`).
**Selective 2-hop GraphRAG delta vs `hybrid_v3`:** `0.0000` MRR / nDCG (eliminated Sprint 10's `−0.0006` degradation).

### Honest Error Analysis (Recorded, NOT Tuned On)
- **FP13 (`hybrid_v3`):** `newborn`/`ਨਵਜੰਮੇ`/`नवजात` (3× `s11_ch_*_42`) lacked literal `birth`/`ਜਨਮ`/`जन्म` cue; `s11_ch_*_52` Haryana rule (3× — `dest_phhc_subordinate_civil` body text contains `"States of Punjab and Haryana"` / `"Punjab, Haryana and Chandigarh"`, bypassing the `"Punjab and Haryana High Court"` title strip whenever that doc lands in top-3); `s11_ch_{pa,hi}_53` Gujarat gazette (`ਗਜ਼ਟ`/`राजपत्र` absent from `_JURIS_CUE_STEMS`); `s11_ch_en_47` (`"calendar day"` vs `"calendar date"`) & `s11_ch_hi_47` (`"निश्चित तारीख ... प्रभावी बना"`); `s11_ch_hi_30` (`"बिना किसी समय-सीमा के जीवित"`); `s11_ch_hi_45` (`"कितने रुपये खर्च"` vs `"शुल्क"`); `s11_ch_en_35` (`"can generally confer"` phrasing).
- **FN1 (`hybrid_v3`):** `s11_ch_hi_22` (Art. 227(4) question asking whether the carve-out shields tribunals from oversight triggered `armed_forces_superintendence_bar` because `"छूट ... परिधि से बाहर"` lacked an exception stem in `_BAR_ACK_STEMS`).

---

## 4. Sprint 10 Challenge Regression (`regression_NOT_INDEPENDENT`, `data/sprint11_regression_s10/results.json`)

For honest apples-to-apples comparison against Sprint 10's published `Hybrid` (`R@1 0.8765`, `MRR 0.9234`, `decision_acc 0.7963`, `FP=30`, `FN=3`, PA `R@1 0.7407`):

| System | Decision Acc. | R@1 | R@5 | MRR | nDCG@10 | Cite Acc. | Correct Abst. | FP | FN | Fab. Cite Rej. |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `sparse` | 0.8580 | 0.5185 | 0.7531 | 0.6235 | 0.6568 | 0.7333 | 0.9630 | 3 | 20 | 1.0000 |
| `dense_e5l` | **0.9877** | 0.9259 | 1.0000 | 0.9630 | 0.9727 | 0.9000 | **0.9753** | **2** | **0** | 1.0000 |
| `hybrid_v3` | 0.9815 | **0.9877** | 1.0000 | **0.9938** | **0.9954** | **1.0000** | 0.9630 | 3 | **0** | 1.0000 |
| `hybrid_graph_v3` | 0.9815 | **0.9877** | 1.0000 | **0.9938** | **0.9954** | **1.0000** | 0.9630 | 3 | **0** | 1.0000 |

Per-language (`hybrid_v3` regression): EN `R@1 1.0000` (`FP=1, FN=0`), **PA `R@1 1.0000` (`+25.93 pts` vs S10 `0.7407`, `FP=1, FN=0`)**, HI `R@1 0.9630` (`+7.41 pts`, `FP=1, FN=0`). Residual S10 FPs: `s10_ch_{en,pa,hi}_52` (3× Haryana caveat).

---

## 5. Caveats & Reproduce

- 32-doc finite corpus inflates R@5/R@10; source separation is partial (proposition + family + wording separation audited).
- Sprint 11 challenge is now **frozen and retired from tuning**; any fixes for §3 belong in Sprint 12 against a *new* frozen challenge.
- `publication_allowed=false`, Gate 0 **OPEN**, Level A **0**, zero live API calls, zero website/schedule/PR #52 changes.

```bash
# Deterministic tests (offline, ₹0)
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  PYTHONPATH=. .venv/bin/pytest -q tests/test_sprint11_reliability.py tests/test_sprint10_runtime_parity.py
```
