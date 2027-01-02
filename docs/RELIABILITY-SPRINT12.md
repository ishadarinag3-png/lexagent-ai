# Sprint 12 — GPU-Powered Legal RAG Completion, Multi-Hop GraphRAG & Reliability v4

Strict **₹0** · Zero live API calls · `publication_allowed=False` · Gate 0 **OPEN** · Level A **0** · Human validation **0/180** (engineering signal only, not legal sign-off).
Continued on Draft **PR #54** (`feat/sprint11-rag-graph-reliability`, from Sprint 11 `090f7826f760bd342a59522c3a7f706092ae1872`).
PR #52, credentials, Chief orchestration, `queue.py`, `model_router.py`, and activation workflows untouched. See [`SPRINT12-COLAB-OWNERSHIP.md`](SPRINT12-COLAB-OWNERSHIP.md) for the PR #51/#52/#54/#55 audit and canonical `colab_embeddings.py` ownership plan.

---

## 1. Deliverables Built

1. **Canonical Colab/Drive & BGE-M3 Layer** — `lexagent/colab_embeddings.py` (PR #52 tests ported verbatim to `tests/test_colab_embeddings_checkpoint.py`):
   - Drive auto-detection across `/content/drive` and `/content/gdrive` (never deletes owner files; rejects empty unmounted placeholders).
   - Stub-rejecting model-cache discovery (rejects `<50 MB` metadata-only dirs) and `PermissionError`-safe scanning.
   - Separate SQLite tables preventing vector mixing: `legal_chunk_embeddings` (dense float32), `legal_chunk_sparse_weights` (BGE-M3 native lexical weights JSON), `legal_chunk_multivectors` (ColBERT token matrices float32).
   - Vector-mixing guard (`assert_compatible_embeddings`), duplicate-ingestion guard (`prevent_duplicate_ingestion`), `schema_version: 2` SHA-256 checkpoint manifests (backward-compatible with `v1`), and lazy `FlagEmbedding.BGEM3FlagModel` GPU/CPU factory (`build_colab_bge_m3_fn`).
2. **One-Click Colab Notebook & Startup Script** — `notebooks/LexAgent_Sprint12_Colab_GPU_RAG.ipynb` (validated nbformat v4.5 JSON + Python AST syntax), `scripts/colab_startup_recovery.py`, and [`SPRINT12-IPHONE-COLAB-GUIDE.md`](SPRINT12-IPHONE-COLAB-GUIDE.md).
3. **Advanced Hybrid RAG & Selective 2-Hop GraphRAG** — `lexagent/advanced_retrieval.py` (reusing `hybrid_v2.reciprocal_rank_fusion`, `HybridLegalRAG`, `graph_sprint11`, `decide_v4`): BGE-M3 native sparse dot product, ColBERT MaxSim, deterministic EN/PA/HI reranker (`neural_cross_encoder=False`, lazy GPU `CrossEncoder` hook), calibrated abstention (`calibrated_sufficiency`), and chunk-level preservation for multi-chunk documents.
4. **Reliability v4** — `lexagent/reliability_sprint12.py` (`decide_v4`, wraps frozen `s09`/`s10`/`s11` untouched; Sprint 11 module hashes verified unchanged), wired downgrade-only into `lexagent/runtime_pipeline.py` alongside `advanced_search()`.
5. **Isolated Integration Adapters** — `lexagent/academy_adapters.py`: `CivilAcademyAdapter` (read-only isolated namespace), `CriminalV5Adapter` (strictly refuses V4 & Civil), `VerifierEngineAdapter` (blind Stage 2), `ChiefTaskContractAdapter` (dry-run contract; `chief.py`/`queue.py` untouched).

---

## 2. Hardware & GPU Execution Honesty

- **This VM:** CPU only (`cuda_available: false`, 4 vCPUs, 15 GiB RAM, `torch`/`FlagEmbedding`/`sentence_transformers` not installed).
- **`intfloat/multilingual-e5-large` (1024-dim ONNX):** genuinely executed offline (`HF_HUB_OFFLINE=1`, `fastembed_onnx_cpu_offline`, `392` texts in `58.02 s` / `148.01 ms/text`, `tracemalloc` peak `37.89 MB`, peak RSS `1843.71 MB`, `gpu_vram_mb: "not_available_cpu_only"`).
- **`BAAI/bge-m3` on full frozen Sprint 12 set:** **`pending_owner_colab_gpu_run`** via `notebooks/LexAgent_Sprint12_Colab_GPU_RAG.ipynb` (never fabricated).
- **Owner-supplied preliminary Tesla T4 15-query results (disclosed as owner-reported, n=15, not reproduced on this CPU VM):** BGE-M3 `R@1 93.33% / R@5 100% / MRR 0.9667` vs E5-Large `R@1 66.67% / R@5 100% / MRR 0.8167`.

---

## 3. Fresh Independent Frozen Sprint 12 Challenge (`data/sprint12_challenge/`, `n=180`, Single-Shot)

- **180 queries** (EN 60 / PA 60 / HI 60; 90 answer / 90 abstain; **30 authentic multi-hop verified-chain queries** over `graph_sprint08.json`, 2 gold docs each).
- Frozen **before** single-shot `evaluate_once()`. Audited vs **ALL 10 prior sets** (incl. Sprint 11 challenge): **`exact_overlap = 0`**, **`ge_0_85 = 0`**, **`max_jaccard = 0.6667`** (`s12_ch_hi_32` vs `s11_ch_hi_30`). All 10 prior sets verified unchanged post-run (`prior_sets_unchanged: true`).
- **Real SQLite checkpoint roundtrip verified:** `32` chunks (`16` saved → restored → `16` resumed → `0` pending, `db_sha256: 7389b47aba57c93be284042a64ca181cc26e68fb906629dcf51c2f799602d55d`, `publication_allowed: false`).
- **Note on stage latency:** `hybrid_rrf_v4`, `hybrid_rrf_rerank_v4`, and `hybrid_rrf_rerank_graph` report **per-stage** latency (`8.012 + 6.867 + 0.077 ≈ 14.96 ms` mean cumulative end-to-end excluding query encoding).

| System | Acc. | R@1 | R@5 | R@10 | MRR | nDCG@10 | Cite Acc. (n=24) | Abst. | FP | FN | Fab. Rej. (n=21) | MH Pair@5 (n=30) | MH Pair@10 | Stage Lat. mean/p95 ms |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `sparse` | 0.7722 | 0.3333 | 0.5444 | 0.5444 | 0.4630 | 0.4810 | 0.5833 | 0.9889 | 1 | 40 | 1.0000 | 0.4667 | 0.4667 | 0.268 / 0.450 |
| `dense_e5l` | 0.9444 | 0.6278 | 0.8778 | 0.9056 | 0.8294 | 0.8327 | 0.5833 | 0.9556 | 4 | 6 | 1.0000 | 0.7333 | 0.8333 | 7.562 / 9.111 |
| `hybrid_rrf_v4` | 0.9444 | **0.6389** | 0.9056 | 0.9167 | **0.8463** | 0.8465 | **0.7083** | 0.9556 | 4 | 6 | 1.0000 | 0.8667 | 0.9000 | 8.012 / 9.954 |
| `hybrid_rrf_rerank_v4` | 0.9444 | 0.6167 | 0.9111 | 0.9222 | 0.8454 | 0.8439 | 0.6667 | 0.9556 | 4 | 6 | 1.0000 | 0.8667 | 0.9333 | 6.867 / 8.704 |
| `hybrid_rrf_rerank_graph` | 0.9444 | 0.6167 | **0.9222** | **0.9278** | 0.8454 | **0.8471** | 0.6667 | 0.9556 | 4 | 6 | 1.0000 | **0.9333** | **0.9667** | 0.077 / 0.215 |

- **Authentic multi-hop GraphRAG delta (`hybrid_rrf_rerank_graph` vs `hybrid_rrf_rerank_v4`):**
  - `all_gold_pair_r5`: **`0.8667 → 0.9333` (`+6.66 pts`)**; `all_gold_pair_r10`: **`0.9333 → 0.9667` (`+3.34 pts`)**; overall `R@5`: `0.9111 → 0.9222` (`+1.11 pts`); `nDCG@10`: `0.8439 → 0.8471` (`+0.32 pts`); **`MRR` unchanged (`0.8454 → 0.8454`, zero noise!)**.
- **Honest rerank trade-off:** deterministic token rerank (`neural_cross_encoder=False`) raised `R@5` (`+0.55 pts`) and `MH any_gold_r1` (`0.8333 → 0.9000`) but lowered overall `R@1` (`0.6389 → 0.6167`, `−2.22 pts`) and `cite` (`0.7083 → 0.6667`). Keep it opt-in and benchmark `BAAI/bge-reranker-v2-m3` on Colab T4 GPU.
- **Per-language (`hybrid_rrf_rerank_graph`):** EN `acc 0.95, R@1 0.6167, R@5 0.9333, MRR 0.85, FP=1, FN=2` · PA `acc 0.95, R@1 0.6167, R@5 0.9167, MRR 0.8361, FP=1, FN=2` · HI `acc 0.9333, R@1 0.6167, R@5 0.9167, MRR 0.85, FP=2, FN=2`.

### Honest Sprint 12 Residuals (Recorded, NOT Tuned On — Fix in Sprint 13)
- **FP4:** `s12_ch_hi_38` (`"ठीक-ठीक"` missing from `_EXACT_WORDS`); `s12_ch_en_41` (`"operation"` missing from commencement stems); `s12_ch_{pa,hi}_42` (`"ਅਧਿਕਾਰੀ"`/`"प्राधिकारी"` missing from magistrate-question stems).
- **FN6:** `s12_ch_en_12` (`"how long does a filed caveat stay alive"` interrogative phrasing); `s12_ch_en_25` (`"exclude"` stem vs `"excluded"`); **`s12_ch_{pa,hi}_{24,25}` (4×)** — corpus anchor `citation="Constitution Art. 227(1)/(4)"` uses abbreviated `"Art."`, which `s11._ART_EN_RE` (`\barticle\b`) did not match when native-script queries parsed `ਆਰਟੀਕਲ`/`अनुच्छेद`!

---

## 4. Sprint 11 Challenge Regression (`sprint11_challenge_regression_NOT_INDEPENDENT`)

`data/sprint12_regression_s11/results.json` — strictly regression evidence, NOT an independent score:

| System | Acc. | R@1 | R@5 | MRR | nDCG@10 | Cite Acc. | Abst. | FP | FN | Fab. Rej. |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `sparse` | 0.9568 | 0.6296 | 0.9259 | 0.7757 | 0.8141 | 0.7451 | 0.9877 | 1 | 6 | 1.0000 |
| `dense_e5l` | **1.0000** | 0.9136 | 1.0000 | **0.9733** | **0.9802** | 0.9608 | **1.0000** | **0** | **0** | 1.0000 |
| `hybrid_rrf_v4` | **1.0000** | 0.9136 | 1.0000 | 0.9722 | 0.9793 | 0.9608 | **1.0000** | **0** | **0** | 1.0000 |
| `hybrid_rrf_rerank_v4` | **1.0000** | 0.9136 | 1.0000 | 0.9702 | 0.9747 | 0.9608 | **1.0000** | **0** | **0** | 1.0000 |
| `hybrid_rrf_rerank_graph` | **1.0000** | 0.9136 | 1.0000 | 0.9702 | 0.9747 | 0.9608 | **1.0000** | **0** | **0** | 1.0000 |

All 13 Sprint 11 FPs and the 1 Sprint 11 FN (`s11_ch_hi_22`) were resolved by `decide_v4`'s general root-cause repairs (Sprint 11 `FP 13 → 0`, `FN 1 → 0`).

---

## 5. Frozen Sprint 12 Manifest SHA-256s (`data/sprint12_challenge/manifest.json`)

- `challenge_queries.jsonl`: `2f27e0ad63508b5fe6fd9029d18e009a7512d30faf54d3a6a105603d33b9bf97`
- `reliability_sprint12.py`: `9d533c721f4d3fb5d3b9bf585334d19a253f799fff50a266280f6321fc743c9a`
- `advanced_retrieval.py`: `750662e81fdba0208823c3cb9223377771a3bd00a25219798b7ae7093344d939`
- `graph_sprint11.py`: `01070237ac26bf3fb56888e300c0d1bac615b96d3173fcb1dffab083ef2adc3c`
- `colab_embeddings.py`: `24ac367f225e8949a9ed973e99d037bb2e69a9841240fd1dd6b988c4f2ef5730`
- Checkpoint roundtrip DB (`32` chunks, E5-Large): `7389b47aba57c93be284042a64ca181cc26e68fb906629dcf51c2f799602d55d`
