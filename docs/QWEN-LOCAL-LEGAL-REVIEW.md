# Qwen local legal review — opt-in pilot

This sidecar extends the existing PR #47 legal engine; it does not register a new
autonomous Chief skill, change cloud routes, download a corpus, or modify any
website. It calls the existing Stage 2 blind audit and adds a Qwen opinion without
passing Stage 1 output. Existing SQLite/FTS5/BM25, exact citations, TF-IDF and
the authoritative source registry stay the source of truth. Candidate reranking
uses ephemeral local Qdrant plus Qwen embeddings, not a global dense corpus;
existing jurisdiction and effective-date filters run first. No verified result
is promoted by this sidecar, even if both stages agree. Manual review is required.
Ragas context-ID recall and DeepEval exact-decision accuracy need human labels;
neither establishes current law. Docling extraction is optional and does not
establish authenticity or enter the corpus.

## Install on Linux Mint

Use a **separate checkout of this reviewed draft branch**, not your running deployment.
Inspect available RAM/storage and Python 3.11+.

    bash scripts/install_qwen_legal_local.sh          # preflight only
    bash scripts/install_qwen_legal_local.sh --install # core Qwen-Agent / Qdrant
    bash scripts/install_qwen_legal_local.sh --full    # optional heavy components

The optional full install preinstalls CPU Torch from the official PyTorch index.
Heavy dependencies are not verified together on the target hardware; stop if
pip fails, rather than changing production dependencies. Models and Docling
artifacts are not downloaded automatically. Choose a small installed local Qwen
model (e.g. qwen3:1.7b if available on your machine); avoid cloud aliases and
ensure that the loopback service actually performs local inference. Pre-download
the official Qwen3-Embedding-0.6B model and Docling artifacts separately if desired.
Model memory and runtime depend on quantization, available RAM and CPU.
No service, deployment, scheduled job, remote model billing, or Tailscale
configuration is started by the installer.

## Review

Use the existing evidence engine to prepare an offline evidence DB with original
source bytes, document identity and retrieval dates. Keep databases for separate
projects separate. A read-only SQLite connection copies the existing database
into a disposable private workspace so the review does not edit the source.

    export LEXAGENT_FREE_TIER_ONLY=true
    .venv-qwen/bin/python -m lexagent.qwen_legal_review --db /path/to/evidence.db --claim 'Claim to check'

To opt in to model review, first confirm your existing local Ollama service is
bound to 127.0.0.1:11434, no cloud aliases, no external forwarding, and trusted
local model weights. Add `--model qwen3:1.7b` (replace with an actually installed
model name). Optionally add `--embedding-dir /path/to/Qwen3-Embedding-0.6B`.
The command refuses proxy environment variables. Use only authorized sources,
never bypass TLS, CAPTCHA or access controls. No source fetched solely from the
academy is authoritative. Treat model output and missing later-history coverage
as provisional. A successful quote match still cannot prove the legal ratio.

For iPhone use your existing Termius + private Tailscale SSH connection to the
EliteDesk and run those commands on that host. Do not enable Funnel, advertise
new ports, expose Ollama, or disable authentication. No new mobile web service
is created.

## Test scope

Targeted regression tests cover quote grounding, evidence isolation, invalid
source hosts, injection, invalid reranker IDs and fail-closed inference.
The existing verification engine's tests are reused. Real model weights,
live Qwen inference and heavy dependencies require further target-host tests.

Core verification in the isolated development environment (2027-01-01):
Qwen-Agent 0.0.34 imports with its RAG/MCP/executor extras plus soundfile and tqdm;
these tools are installed for library import compatibility only and are NOT
registered in the BasicAgent. An actual Qwen-Agent HTTP request against a
synthetic local protocol fixture returned valid JSON (not live Qwen inference).
Real Qdrant in-memory vector query also passed; vectors in this smoke test were
synthetic, not model embeddings. pip check, six sidecar tests and eleven
existing legal-engine tests passed. Full partial-checkout suite: 433 passed,
4 failures caused by missing local snapshot files or proxy dependency; 3 subtests
passed. Heavy package/model/runtime checks remain pending.
