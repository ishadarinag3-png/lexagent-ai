# Sprint 12 — PR Coordination & Canonical Colab Embedding Ownership Plan

Strict **₹0** · Zero live API calls · `publication_allowed=False` · Gate 0 **OPEN** · Level A **0**.

## 1. Inspected Pull Requests (2027-01-02)

| PR | Branch | HEAD | State / CI | Lane / Scope | File Overlap with PR #54 |
| --- | --- | --- | --- | --- | --- |
| **#51** | `feat/agentic-hybrid-graphrag-integration` | `c190d5432f9084d435fb2c5753088adbe6de5f41` | Draft, CI [`53251406289`](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53251406289) `success` | Base Sprint 01–10 stack | Base ancestor |
| **#52** | `feat/live-agent-cloud-readiness` | `aea7342e15869e618cbaeba8cc8d0dc923aadb5a` | Draft (ChatGPT/Codex lane; Phase 1 preflight green, live skipped) | Chief orchestration, `queue.py`, `model_router.py`, `cloud_worker.py`, WIF & `phase1-live-activation.yml` | **`lexagent/colab_embeddings.py` only** |
| **#54** | `feat/sprint11-rag-graph-reliability` | Sprint 11 `090f782` → Sprint 12 | Draft (Antigravity GPU-RAG lane) | Reliability v3/v4, Hybrid RAG, BGE-M3/E5-Large, selective 2-hop GraphRAG, Colab notebook & recovery, isolated Academy adapters | Canonical owner |
| **#55** | `feat/advanced-legal-intelligence-research` | `170266543d05961caaccfeec02b960c533b04e9a` | Draft, CI [`53321841768`](https://github.com/ishadarinag3-png/lexagent-ai/actions/runs/53321841768) `success` (Muse lane) | 43-repo research, `fusion.py` + opt-in `fusion_mode="rrf"` in `legal_rag.py` (`linear` default), `legal_graph_advanced.py`, `query_intelligence.py`, `benchmark_sprint13.py` (BM25/RRF only, `dense_model_run=false`) | **None (0 files)** |

## 2. Canonical Ownership & Compatibility Decision

- **`lexagent/colab_embeddings.py` — Canonical owner: PR #54.**
  - Prior to Sprint 12, PR #52 and PR #54 carried near-identical 451-line copies differing only in lines 1–4 docstring.
  - Sprint 12 upgrades PR #54's `lexagent/colab_embeddings.py` **in place** while keeping **100% backward-compatible signatures** for every symbol imported by PR #52 (`E5_LARGE_MODEL`, `BGE_M3_MODEL`, `COLAB_GPU_MODELS`, `ColabEmbeddingCheckpointManager`, `format_for_model`, `normalize_and_validate_vector`, `sha256_file`, `verify_checkpoint`, `restore_checkpoint`, `import_embeddings_from_checkpoint`, `build_colab_gpu_embed_fn`).
  - PR #52's `tests/test_colab_embeddings_checkpoint.py` is ported verbatim into PR #54 and passes unchanged against the upgraded module.
  - Checkpoint manifests remain backward-compatible across `schema_version: 1` (PR #52 / Sprint 11) and `schema_version: 2` (adds `sparse_chunks` and `multivector_chunks` verification).
  - **When reconciling PR #52 later:** drop PR #52's duplicate `lexagent/colab_embeddings.py`, `docs/COLAB-GPU-EMBEDDING-CHECKPOINT-GUIDE.md`, and `tests/test_colab_embeddings_checkpoint.py` in favor of PR #54's canonical files. Do **not** merge both copies blindly.
- **PR #55 RRF Parity & Semantic Compatibility:**
  - Zero textual overlap with PR #54.
  - PR #55's `lexagent/fusion.py` wraps `lexagent.hybrid_v2.hybrid_retrieval_v2.reciprocal_rank_fusion`. Sprint 12's `lexagent/advanced_retrieval.py` reuses that exact same `reciprocal_rank_fusion` function directly (no duplicate fusion implementation).
  - Default `legal_rag.search()` fusion mode remains untouched (`linear` in PR #55). Rebase PR #54 after PR #55 lands and run combined regression before considering any merge.
- **Protected Lanes Untouched by PR #54 (Sprint 12):**
  - `lexagent/chief.py`, `lexagent/queue.py`, `lexagent/model_router.py`, `lexagent/cloud_worker.py`, `lexagent/phase1_activation.py`, `.github/workflows/phase1-live-activation.yml`, `lexagent/security.py`, and all credentials/WIF configs were **not modified**.
  - Future Chief integration uses the isolated dry-run contract in `lexagent/academy_adapters.py::ChiefTaskContractAdapter` (`publication_allowed=False`).

## 3. Recommended Merge Sequence (Owner-Gated — Do NOT Merge Without Approval)

1. PR #51 (`c190d54`) first (base stack).
2. PR #55 (`1702665`) second (opt-in RRF, linear default, Muse research/benchmark).
3. PR #54 (Sprint 12 head) third — rebase, verify combined regression & Sprint 10/11/12 checks.
4. PR #52 (`aea7342`, Codex/ChatGPT lane) fourth — drop duplicate `colab_embeddings.py`, re-audit security/workflow changes, run fresh zero-gen preflight on final integrated SHA before any separately approved live call.
