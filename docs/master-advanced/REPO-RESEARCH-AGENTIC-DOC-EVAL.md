# Lane B Repo Research — Agentic / Document / Evaluation (LexAgent Master Order)

**Date:** 2027-01-02 · **Lane:** Muse research only · **Budget:** ₹0 · **No installs, no code changes made.**
**Constraints applied:** ~1.6 GiB RAM available, CPU-only, Python/SQLite, offline-capable, existing LexAgent = 21 deterministic agents + Chief + verifier, frozen 162-query benchmarks/challenges, e5-small INT8 embeddings, SQLite graph, live LLM 0/21, Gate 0 (source-legality) OPEN.
**Lane ownership flags:** ⚠️ChatGPT = live activation/security/orchestration owner; ⚠️Antigravity = retrieval/Colab owner. Anything touching those is flagged, not decided here.

## Method & honesty notes
- Existence/stars/archived/`updated_at` verified 2027-01-02 via GitHub MCP `search_repositories` (account given in task). **`updated_at` is repo-metadata activity, NOT last push/release** — treat as approximate maintenance signal only; exact last release unverified unless stated.
- Licence SPDX verified by reading each repo's actual `LICENSE`/`LICENSE.md`/`LICENSE.txt` file via GitHub MCP `get_file_contents` on 2027-01-02, except where noted "no licence file found".
- Dependency/RAM figures are from project docs/search results cited; **none were installed or measured** (₹0/research-only). Figures marked *(unverified)* were not confirmed from a primary source in this pass.
- Code licence ≠ model-weights licence ≠ dataset licence. All three checked where relevant; weights/dataset terms are the usual trap.

## Headline findings
1. **2 renames:** `explodinggradients/ragas` → **vibrantlabsai/ragas**; `beir-cell-culture/beir` does not exist — canonical is **beir-cellar/beir**. Old Ragas URL redirects.
2. **1 archived:** **microsoft/autogen archived 2026-11-20**, no bug/security fixes, successor = Microsoft Agent Framework. Reject.
3. **Licence traps:** Marker code Apache-2.0 but **Surya weights modified OpenRAIL-M** ($5M revenue/funding + competitor clause); MinerU **Apache-2.0 + extra terms** (100M MAU / $20M monthly revenue commercial licence + online-service attribution, auto-termination); Phoenix **Elastic License 2.0** (source-available, no hosted service for third parties); Langfuse **MIT core + proprietary `ee/`**; CRAG & LegalBench repo have **no root licence file** (default all-rights-reserved for code; LegalBench data is per-task CC variants incl. NC/SA).
4. **Footprint reality:** Almost every document/VLM/observability stack exceeds 1.6 GiB in-process (Docling ~8 GiB working RAM, ColPali ~6 GB weights + ~264 KB/page index, Langfuse 16 GiB VM). They are **offline batch / external-process candidates only**, never in-process imports alongside e5-small.
5. **No live LLM (0/21) blocks** DSPy optimisation, Self-RAG/CRAG generation loops, Ragas/DeepEval LLM-judge metrics, Qwen-Agent, Haystack/LlamaIndex agent modes. Only their deterministic/non-LLM parts are usable now.
6. **Gate 0 OPEN** blocks bulk ingestion regardless of parser choice; parser choice does not cure source-legality.

## Classification counts (25)
| Class | Count | Repos |
|---|---|---|
| Integrate (conditional, dev-only) | 1 | promptfoo |
| Selectively adapt | 6 | langgraph, llama_index, docling, PaddleOCR, tika, phoenix |
| Benchmark only | 8 | MinerU, marker, ragas, deepeval, legalbench, legalbenchrag, mteb, beir |
| Research reference | 6 | haystack, dspy, self-rag, CRAG, colpali, LRAGE |
| Reject | 4 | Qwen-Agent, autogen, unstructured, langfuse |

**Top candidates:** (1) promptfoo deterministic assertions/red-team configs in CI; (2) Docling as offline batch parser (separate process/machine, MIT); (3) PaddleOCR mobile/ONNX for English+Hindi OCR (Gurmukhi unverified — likely gap); (4) LegalBench-RAG span-retrieval metrics + BEIR/MTEB methodology to harden the frozen 162-query benchmark; (5) LangGraph checkpoint/interrupt *patterns* (not framework swap) — ⚠️ChatGPT lane.

---

## A. Agent frameworks

### 1. langchain-ai/langgraph — SELECTIVELY ADAPT ⚠️ChatGPT lane
- URL https://github.com/langchain-ai/langgraph — exists, not archived, 47,139★, updated 2027-01-02.
- Licence: **MIT** (LICENSE read). Note: standalone Agent Server/`langgraph-api` is Elastic License 2.0 per search results — do not adopt that part.
- Footprint: core library light (Python, langchain-core); SQLite checkpointer exists (`langgraph-checkpoint-sqlite`), fits SQLite stack. No model needed for deterministic graphs.
- Security/privacy: library sends nothing by default; LangSmith tracing only if `LANGSMITH_TRACING=true`; CLI analytics opt-out `LANGGRAPH_CLI_NO_ANALYTICS=1` (docs.langchain.com/langsmith/telemetry-and-local-data). Risk: stray env key silently enables tracing — pin both flags false.
- Fit: LexAgent already has Chief + 21 deterministic agents + verifier; a framework swap duplicates orchestration (ChatGPT-owned) and risks frozen-benchmark behaviour change. Adapt only: checkpoint/resume, interrupt-for-human-approval, strict msgpack deserialisation patterns.

### 2. deepset-ai/haystack — RESEARCH REFERENCE ⚠️Antigravity lane
- https://github.com/deepset-ai/haystack — 27,366★, updated 2027-01-02, **Apache-2.0**.
- Modular pipelines/retrievers; agent modes need live LLM. Heavier dependency tree *(exact size unverified)*.
- Fit: duplicates existing hybrid retrieval (Antigravity-owned). Useful as pipeline-component design reference only; integrating creates a second retrieval stack to maintain at ₹0.

### 3. run-llama/llama_index — SELECTIVELY ADAPT (readers/chunking ideas only) ⚠️Antigravity lane
- https://github.com/run-llama/llama_index — 53,438★, updated 2027-01-02, **MIT** core (many integration packages separate licences — check per package).
- Very large monorepo/dependency surface; default examples assume OpenAI keys/cloud. Telemetry defaults *(unverified in this pass)* — must audit before any import.
- Fit: borrow document-reader/node-parser *concepts* for judgment PDFs; do not import the framework into the 1.6 GiB runtime or replace e5-small/SQLite retrieval.

### 4. stanfordnlp/dspy — RESEARCH REFERENCE ⚠️ChatGPT lane
- https://github.com/stanfordnlp/dspy — 40,306★, updated 2027-01-02, **MIT**.
- Prompt/program optimisation requires many live LM calls — blocked by 0/21 live, ₹0, and frozen benchmarks (optimising against them = contamination).
- Fit: revisit only after ChatGPT live-activation + billing safeguards; never tune on frozen 162.

### 5. AkariAsai/self-rag — RESEARCH REFERENCE
- https://github.com/AkariAsai/self-rag — 2,452★, updated 2026-12-31, **MIT** code; model weights are fine-tuned Llama-2 derivatives *(weights licence unverified — Llama-2 terms would apply)*.
- Research code, GPU-scale models, generation+critique tokens need live LM. Concept (retrieve/critique/abstain) already embodied in LexAgent verifier/abstention. No code reuse.

### 6. HuskyInSalt/CRAG — RESEARCH REFERENCE (code reuse: REJECT)
- https://github.com/HuskyInSalt/CRAG — 480★, updated 2026-12-24, **no licence file found** → no permission to copy/adapt code.
- Corrective-RAG concept (retrieval evaluator → web search fallback) conflicts with offline/₹0 and Gate 0 (web fallback = unlicensed sources). Concept note only: confidence-gated abstention, which LexAgent already does.

### 7. QwenLM/Qwen-Agent — REJECT ⚠️ChatGPT security lane
- https://github.com/QwenLM/Qwen-Agent — 17,360★, updated 2027-01-02, **Apache-2.0** code; Qwen model terms separate.
- Function calling/MCP/**Code Interpreter** (arbitrary code execution surface), Chrome extension, assumes Qwen API/local large models. Directly conflicts with PII guard, no-live-LLM, and ChatGPT-owned security. No adoption; MCP ideas via ChatGPT lane only.

### 8. microsoft/autogen — REJECT (archived)
- https://github.com/microsoft/autogen — 62,035★, **archived=True** (2026-11-20 per README/search), root LICENSE is CC-BY-4.0 (docs); code was MIT *(subpackage licence unverified)*.
- README: no bug/security fixes/support, advise against production, migrate to Microsoft Agent Framework. Archived dependency in a legal product = unacceptable. Historical reference only.

## B. Document parsing / OCR

### 9. docling-project/docling — SELECTIVELY ADAPT (offline batch only) ★top
- https://github.com/docling-project/docling — 72,727★, updated 2027-01-02, **MIT** code; bundled models Apache-2.0/CDLA-Permissive per search results *(per-model verify before commercial use)*.
- Footprint: CPU-capable, offline after model prefetch (`--artifacts-path`), no remote service unless explicitly enabled. But working RAM ~8 GiB reported (documented min ~2 GiB) + PyTorch — **does not fit 1.6 GiB in-process** alongside e5-small.
- Fit: best-licensed parser for judgment PDFs/tables/layout with provenance-friendly structured JSON. Run as separate batch process/machine (or Antigravity Colab ⚠️), feed SQLite; never import into runtime. Gate 0 still governs what may be ingested.

### 10. PaddlePaddle/PaddleOCR — SELECTIVELY ADAPT (mobile/ONNX tier) ★top
- https://github.com/PaddlePaddle/PaddleOCR — 95,315★, updated 2027-01-02, **Apache-2.0**.
- Classic PP-OCR mobile models are small (recognition ~7.5–16 MB, Devanagari/Hindi pack exists); PaddleOCR-VL 0.9B VLM tier is heavy (6+ GB) — reject that tier for this budget. PaddlePaddle runtime itself is heavy; ONNX conversions exist *(licence/provenance of third-party ONNX unverified)*.
- **Gurmukhi/Punjabi OCR support unverified and not seen in language lists** — critical gap for Punjab material; Hindi/English only until proven. Benchmark on real scanned orders before any commitment.

### 11. opendatalab/MinerU — BENCHMARK ONLY
- https://github.com/opendatalab/MinerU — 91,189★, updated 2027-01-02.
- Licence: **MinerU Open Source License = Apache-2.0 + additional terms** (LICENSE.md read): separate commercial licence above 100M MAU or USD 20M monthly revenue; **online services must prominently state MinerU use**; breach = automatic termination. Older 2.5 weights AGPL-3.0, newer Pro weights Apache-2.0 per search — pin exact version/weights.
- Footprint: VLM tiers GPU-oriented; basic CPU tier reported ~2 GiB RAM *(unverified)* — still above budget in-process. Telemetry on by default, disableable *(per search)*.
- Fit: accuracy benchmark comparator vs Docling on a small lawful sample; attribution clause + custom licence make it second choice for a commercial LegalTech product. Counsel review before any production use.

### 12. datalab-to/marker — BENCHMARK ONLY
- https://github.com/datalab-to/marker — 41,401★, updated 2027-01-02.
- Licence: code **Apache-2.0** (was GPL-3.0 in 1.x — pin ≥2.0), but **Surya model weights modified OpenRAIL-M**: free research/personal and commercial under $5M revenue AND $5M funding; **competitor clause with no size exemption**; share-alike on output and remote-restriction clauses reported. Every mode loads weights — no weight-free path.
- Fit: a legal-document parsing feature could be argued to compete with Datalab — legal risk disproportionate at ₹0. Benchmark accuracy only; do not ship weights.

### 13. illuin-tech/colpali — RESEARCH REFERENCE ⚠️Antigravity/Colab lane
- https://github.com/illuin-tech/colpali — 2,872★, updated 2027-01-01, **MIT** code; weights: ColPali=PaliGemma/Gemma licence, ColQwen2=Apache-2.0 base, ColQwen2.5=Qwen Research (non-commercial) per model cards.
- Footprint: 2–3B VLMs (~4.4–7.5 GB weights bf16), GPU-oriented, multi-vector index ~197–264 KB/page (≈2.6 GB/10k pages) — incompatible with 1.6 GiB/SQLite/e5-small design.
- Fit: visual-retrieval research reference for scanned judgments; any experiment belongs in Antigravity Colab lane, results distilled as findings, not runtime dependency.

### 14. Unstructured-IO/unstructured — REJECT
- https://github.com/Unstructured-IO/unstructured — 16,072★, updated 2027-01-02, **Apache-2.0** core.
- Heavy extras (Tesseract/Poppler/LibreOffice/layout models), **telemetry on by default** (opt-out `DO_NOT_TRACK`/`SCARF_NO_ANALYTICS`), paid platform upsell with better models, reported AGPL/LGPL transitive deps (e.g. ultralytics) *(unverified — issue #3894 cited in search)*, ML-heuristic output instability across versions hurts deterministic provenance.
- Fit: Docling dominates it on licence clarity + structure. Reject.

### 15. apache/tika — SELECTIVELY ADAPT (fallback only)
- https://github.com/apache/tika — 4,207★, updated 2027-01-01, **Apache-2.0**, Java.
- 1000+ format detection/extraction, mature, offline. Cost: JVM sidecar RAM/process outside Python/SQLite stack *(exact footprint unverified)*; text extraction quality/layout weaker than Docling; parser CVEs historically frequent — sandbox untrusted files ⚠️ChatGPT security.
- Fit: optional format-detection/malformed-file fallback in batch ingestion only, if Docling/PaddleOCR leave gaps.

## C. Evaluation / benchmarks

### 16. explodinggradients/ragas → vibrantlabsai/ragas — BENCHMARK ONLY
- https://github.com/vibrantlabsai/ragas — 16,744★, updated 2027-01-02, **Apache-2.0**. Old URL redirects.
- Most headline metrics (faithfulness, answer relevancy) need an LLM judge — blocked (0/21, ₹0, judge = unverified legal opinion). Non-LLM/traditional metrics and dataset schema usable offline. Telemetry: analytics opt-out reported in search *(verify env name before use)*.
- Fit: metric definitions to cross-check LexAgent verifier scoring; never let an LLM judge override deterministic verifier/frozen benchmarks.

### 17. confident-ai/deepeval — BENCHMARK ONLY
- https://github.com/confident-ai/deepeval — 20,585★, updated 2027-01-02, **Apache-2.0**.
- pytest-style; deterministic metrics usable, LLM metrics default to OpenAI judge (key in env = data egress risk). **PostHog telemetry on by default** incl. public IP; opt-out `DEEPEVAL_TELEMETRY_OPT_OUT=1`. Confident AI cloud only after login/key — never log in.
- Fit: borrow deterministic assertion patterns; promptfoo preferred for CI (below). Running both = duplicate eval stacks.

### 18. HazyResearch/legalbench — BENCHMARK ONLY (per-task licence gate)
- https://github.com/HazyResearch/legalbench — 668★, updated 2026-12-28, **no root licence file found**; dataset 162 tasks, per-task licences mostly CC BY 4.0 but some **CC BY-NC / CC BY-SA / CC BY-NC-SA / MIT**.
- US-law reasoning tasks; needs live LLM to score a model — LexAgent has none, and US tasks don't validate Indian/Punjab law. Value: task-design taxonomy (issue-spotting, rule application, citation prediction) for building Indian equivalents.
- Rule: use only CC BY/MIT tasks, attribution, never vendor NC/SA data into commercial product; counsel/Gate-0 style register per task.

### 19. zeroentropy-ai/legalbenchrag — BENCHMARK ONLY ★
- https://github.com/zeroentropy-ai/legalbenchrag — 223★, updated 2026-12-30, **MIT** code; underlying corpus/dataset licence *(unverified — check before downloading)*.
- Legal retrieval benchmark with span-level relevance — directly relevant methodology for LexAgent retrieval + verifier (did we retrieve the exact supporting span?).
- Fit: adapt span-precision/recall scoring to frozen 162-query set (new metric, not tuning target); ⚠️Antigravity retrieval lane coordination.

### 20. hoorangyee/LRAGE — RESEARCH REFERENCE
- https://github.com/hoorangyee/LRAGE — 81★, updated **2026-08-24** (stalest in set), **MIT**.
- Small legal-RAG eval framework; low adoption, maintenance risk. Read for legal-specific metric ideas; do not depend on it.

### 21. embeddings-benchmark/mteb — BENCHMARK ONLY ⚠️Antigravity lane
- https://github.com/embeddings-benchmark/mteb — 3,573★, updated 2027-01-02, **Apache-2.0** code; each dataset own licence.
- Full MTEB = huge downloads/compute. Use only a small Indic/retrieval subset to sanity-check e5-small INT8 vs alternatives offline; results inform, never replace, frozen LexAgent benchmarks. Punjabi coverage per-task *(unverified)*.

### 22. beir-cell-culture/beir → beir-cellar/beir — BENCHMARK ONLY
- https://github.com/beir-cellar/beir — 2,353★, updated 2027-01-02, **Apache-2.0** code; datasets individually licensed (some NC/research-only).
- Heterogeneous IR evaluation methodology (nDCG/recall across corpora). Value is methodology + metric code patterns for the 162-query set; downloading BEIR corpora into product = licence/Gate-0 violation risk. ⚠️Antigravity lane.

## D. Observability / testing

### 23. Arize-ai/phoenix — SELECTIVELY ADAPT (internal dev only) ⚠️ChatGPT security
- https://github.com/Arize-ai/phoenix — 12,910★, updated 2027-01-02, **Elastic License 2.0** (source-available, not OSI; may not offer as hosted/managed service to third parties). Client/OpenInference packages Apache-2.0.
- Single process, **SQLite default**, OTel/OpenInference, offline-capable; UI analytics opt-out `PHOENIX_TELEMETRY_ENABLED=false`. RAM footprint *(unverified)* — run as separate dev process, not in 1.6 GiB runtime.
- Fit: best observability fit for SQLite stack *if* Babbu/counsel accept ELv2 internal-only use; traces contain prompts/PII — PII guard + retention rules first (ChatGPT lane). Never expose to customers.

### 24. langfuse/langfuse — REJECT (footprint)
- https://github.com/langfuse/langfuse — 39,314★, updated 2027-01-02, **MIT core + proprietary `ee/`** (LICENSE read; ClickHouse Inc. copyright).
- Self-host = web+worker+Postgres+ClickHouse+Redis+S3; compose guide asks **4 cores / 16 GiB RAM / 100 GiB disk** — 10× budget. Cloud = data egress + cost. Reject now; revisit only with funded infra.

### 25. promptfoo/promptfoo — INTEGRATE (conditional, dev/CI only) ★top
- https://github.com/promptfoo/promptfoo — 29,203★, updated 2027-01-02, **MIT** (LICENSE read), TypeScript/Node (separate from Python runtime — CI only, zero runtime RAM).
- Deterministic assertions (contains/regex/JSON/schema/latency/cost) + red-team plugin configs work offline against local targets; LLM-rubric/remote generation must stay disabled. Telemetry on by default; offline env: `PROMPTFOO_DISABLE_TELEMETRY=1 PROMPTFOO_DISABLE_UPDATE=1 PROMPTFOO_DISABLE_REMOTE_GENERATION=true PROMPTFOO_DISABLE_SHARING=1 PROMPTFOO_SELF_HOSTED=1` (note: one-time opt-out ack ping reported — egress-block in CI for strict offline).
- Fit: wraps existing deterministic agents/verifier as black-box targets, hardens PII/abstention regression tests without live LLM or frozen-benchmark contamination. ⚠️ChatGPT security review of red-team configs.

---

## Cross-cutting blockers / decisions owed
1. **Gate 0 OPEN** — no parser/benchmark adoption authorises bulk ingestion or dataset vendoring; per-source/per-task licence register first (counsel).
2. **RAM ceiling** — Docling/MinerU/Marker/ColPali/Phoenix must be batch/external processes; in-process imports would evict e5-small INT8. Any integration PR must show peak RSS on the 1.6 GiB envelope.
3. **No live LLM** — DSPy, Self-RAG, CRAG, Qwen-Agent, LLM-judge metrics (Ragas/DeepEval/LegalBench scoring) stay blocked until ChatGPT lane activation + billing safeguards + Babbu approval.
4. **Gurmukhi OCR gap** — PaddleOCR Hindi/English plausible; Punjabi unverified. Punjab scanned orders need a dedicated OCR bake-off (incl. Tesseract pan *(not in scope, unverified)*) before promises.
5. **Licence decisions for Babbu/counsel:** ELv2 internal use (Phoenix), MinerU attribution clause, Marker competitor clause, LegalBench NC/SA tasks exclusion, ColPali Gemma/Qwen-Research weights exclusion.
6. **Lane overlaps:** orchestration/security/live = ChatGPT (langgraph, dspy, Qwen-Agent, phoenix, tika sandboxing, promptfoo red-team); retrieval/Colab = Antigravity (haystack, llama_index, colpali, mteb, beir, legalbenchrag). Muse lane recommendation only — no cross-lane changes.
7. **Unverified in this pass:** exact last releases, dependency sizes, Haystack/LlamaIndex/Ragas telemetry defaults, LegalBench-RAG corpus licence, Docling per-model licences, PaddleOCR Gurmukhi, Phoenix RAM. Verify at pin-time before any install.

## Sources (accessed 2027-01-02)
- GitHub repos (existence/stars/archived/licence files): https://github.com/langchain-ai/langgraph · https://github.com/deepset-ai/haystack · https://github.com/run-llama/llama_index · https://github.com/stanfordnlp/dspy · https://github.com/AkariAsai/self-rag · https://github.com/HuskyInSalt/CRAG · https://github.com/QwenLM/Qwen-Agent · https://github.com/microsoft/autogen · https://github.com/docling-project/docling · https://github.com/PaddlePaddle/PaddleOCR · https://github.com/opendatalab/MinerU · https://github.com/datalab-to/marker · https://github.com/illuin-tech/colpali · https://github.com/Unstructured-IO/unstructured · https://github.com/apache/tika · https://github.com/vibrantlabsai/ragas · https://github.com/confident-ai/deepeval · https://github.com/HazyResearch/legalbench · https://github.com/zeroentropy-ai/legalbenchrag · https://github.com/hoorangyee/LRAGE · https://github.com/embeddings-benchmark/mteb · https://github.com/beir-cellar/beir · https://github.com/Arize-ai/phoenix · https://github.com/langfuse/langfuse · https://github.com/promptfoo/promptfoo
- MinerU licence: https://github.com/opendatalab/MinerU/blob/master/LICENSE.md
- Marker weights: https://docs.datalab.to/docs/on-prem/overview
- LangGraph telemetry: https://docs.langchain.com/langsmith/telemetry-and-local-data
- DeepEval privacy: https://deepeval.com/docs/data-privacy
- Promptfoo offline/telemetry: https://www.promptfoo.dev/docs/faq/ · https://www.promptfoo.dev/docs/configuration/telemetry/
- Phoenix licence/telemetry: https://arize.com/docs/phoenix
