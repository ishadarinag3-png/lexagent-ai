#!/usr/bin/env bash
# Explicitly run from the reviewed LexAgent branch. No sudo, network services, or schedules.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
[[ -f lexagent/qwen_legal_review.py ]] || { echo "Run from reviewed LexAgent checkout" >&2; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3,11), "Python 3.11+ required"'
printf 'RAM / storage preflight:\n'; free -h; df -h .
if [[ "${1:-}" != "--install" && "${1:-}" != "--full" ]]; then
    echo "Preflight only. Run --install for core or --full for CPU embeddings, Docling and evaluation."
    exit 0
fi
if [[ -e .venv-qwen && ! -x .venv-qwen/bin/python ]]; then echo "Invalid existing venv"; exit 1; fi
python3 -m venv .venv-qwen
p=.venv-qwen/bin/python
# Separate from production; installation needs PyPI access and disk/RAM.
"$p" -m pip install -r requirements-qwen-local.txt
"$p" -m pip check
"$p" -c 'import qwen_agent, qdrant_client; print("Core imports OK")'
if [[ "${1:-}" == "--full" ]]; then
    # Keep CUDA wheels off this CPU-only machine; review available disk space first.
    "$p" -m pip install --index-url https://download.pytorch.org/whl/cpu torch torchvision
    "$p" -m pip install -r requirements-qwen-heavy.txt
    "$p" -m pip check
    "$p" -c 'import sentence_transformers, docling, ragas, deepeval; print("Heavy imports OK")'
fi
"$p" -m unittest discover -s tests -p test_qwen_legal_review.py -v
echo "Dependencies installed; no model weights downloaded or service started."
echo "Use an already installed local Qwen model and predownloaded embedding/Docling artifacts."
echo "iPhone: use Termius over your existing private Tailscale connection; run commands on PC."
echo "No Tailscale Serve/Funnel, public ports, or automatic tasks configured."
