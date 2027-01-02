# Master Order — Target Architecture & Sanitized Handoff (2027-01-02)

Muse lane: repository research, independent benchmarking, legal evidence,
non-overlapping draft improvements. ChatGPT: protected live activation,
security, overall integration. Antigravity: retrieval engineering, GraphRAG
optimization, Colab GPU. `publication_allowed=false`, Gate 0 OPEN,
Level A 0, live-LLM 0/21, strict ₹0.

## Current state verified
- PR #51 draft @ `c190d54` (Sprint 10 RC1, CI success, 798 tests).
- PR #52 Antigravity rebased draft @ `aea7342` on PR51 head (body stale).
- PR #53 merged to main (workflow registration only).
- PR #54 Sprint 11 draft @ `090f782` (reliability v3, E5-Large offline
  eval, selective 2-hop; FP13/FN1, graph delta 0). PR52/PR54 both add
  `lexagent/colab_embeddings.py` — conflict to resolve by owners.
- This branch `feat/advanced-legal-intelligence-research` from `c190d54`
  touches only `lexagent/fusion.py`, `lexagent/legal_rag.py` (opt-in
  flag), `tests/test_fusion_parity.py`, `docs/master-advanced/*` —
  no overlap with PR52/PR54 file lists.

## Target architecture (upgrade, not rebuild)
Preserve agents/Chief/APIs/control centre/security/DB/audit/gates.
Additive flagged modules only:
1. Retrieval: FTS5 BM25 + TF-IDF + dense (e5-small INT8 opt-in
   fail-closed; larger models Antigravity/Colab lane) fused by shared
   RRF (`lexagent/fusion.py`, parity with hybrid_v2 benchmarks;
   `fusion_mode="rrf"` opt-in until frozen ablation proves benefit).
2. Graph: SQLite typed edges, temporal windows, verified-treatment
   discipline; candidate deterministic PPR over verified edges
   (HippoRAG idea) only if it beats Hybrid held-out — graph delta has
   measured 0.0 Sprint06–11, so selective/off remains default.
3. Verification: 3-stage verifier, downgrade-only safeguards,
   abstention, draft corrections `pending_owner_review`.
4. Evaluation: frozen held-out sets, FP primary endpoint, no tuning
   on challenge; promptfoo dev-only candidate (ChatGPT security review).
5. Document intelligence: offline batch only (Docling ~8GiB cannot
   live in 1.6GiB runtime); Gate 0 blocks bulk ingestion regardless.

## Repository selection summary (43 verified, detail in lane docs)
Integrate 2 (fastembed keep/extend; promptfoo dev-only conditional) ·
Selectively adapt 11 · Benchmark 15 · Research reference 9 · Reject 6
(RAG-Anything, qdrant server, Qwen-Agent, AutoGen archived 2026-11-20,
Unstructured, Langfuse). Corrections: sentence-transformers →
huggingface/; ragas → vibrantlabsai/; beir-cell-culture → beir-cellar/.
Licence traps: Marker Surya OpenRAIL-M, MinerU extra terms, Phoenix
ELv2, Neo4j GPL, HippoRAG NV-Embed CC-BY-NC, Qwen3 repo licence
unverified. No blind installs; none installed this sprint.

## Handoff — exact next tasks
- Antigravity: resolve PR52/PR54 `colab_embeddings.py` conflict;
  BGE-M3/E5-Large/Qwen genuine benchmark on Colab if available;
  RRF ablation (linear vs RRF k30/60) on frozen sets, FP gate.
- ChatGPT: promptfoo telemetry/security review; live activation
  billing/credential binding (unchanged blockers); PR52 body/head sync.
- Muse: BSA-first proposition checking of 317 partial claims;
  owner taxonomy for ~98 non-propositional awaiting claims;
  Punjab fee-schedule written requests (drafts exist, unsent —
  Babbu approval required before dispatch).
- Babbu/counsel/Sim: Gate 0 counsel Q01–Q14, permission letters,
  blind/human review (0/162, 0/500), merge/deploy decisions.

## Completion (denominators in LEGAL-EVIDENCE-BENCHMARK.md)
Software ~70% dev candidate / ~20% production · retrieval ~25%
production (harness ~80%) · graph ~30% built, 0% proven benefit ·
verification supported 14/500 (2.8%), human 0/500 · Academy ~4% ·
agents live 0/21 · Gate 0 2/12, 0% closed. Binding constraints are
human/legal, not engineering. Unit tests passing ≠ professional
readiness.
