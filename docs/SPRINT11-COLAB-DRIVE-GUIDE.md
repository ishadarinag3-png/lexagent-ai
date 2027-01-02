# Sprint 11 — Google Colab GPU Benchmark & Resumable Drive Checkpoints

Strict ₹0 · `publication_allowed=false` · Never put confidential client data in Colab or Google Drive.

## 1. Local Hardware Reality Check (This Dev VM)
- `nvidia-smi`: **absent** (`no_gpu` — Colab GPU unavailable inside this container).
- RAM: 15 GiB total / 14 GiB available, 4 vCPUs, `fastembed 0.10.1`, `onnxruntime 1.32.0`.
- Cached locally in `/tmp/fastembed_cache`: **`Qdrant/multilingual-e5-large-onnx` (2.1 GB — genuine offline CPU benchmark executed!)**.
- `BAAI/bge-m3`: **NOT cached locally** and no external download performed (`status: not_run`).

## 2. Running E5-Large vs BGE-M3 on Free Google Colab T4/L4 GPU

```python
from google.colab import drive
drive.mount("/content/drive")

# 1. Benchmark E5-Large vs BGE-M3 with resumable Drive JSON checkpoints
!python scripts/colab_benchmark_embeddings.py \
  --queries data/sprint11_challenge/challenge_queries.jsonl \
  --checkpoint-dir /content/drive/MyDrive/lexagent_sprint11_bench \
  --batch-size 64 \
  --allow-download
```

## 3. Resumable Corpus Embedding & Safe Return-Import

[`lexagent/colab_embeddings.py`](../lexagent/colab_embeddings.py) provides:
- `ColabEmbeddingCheckpointManager.pending_chunks()` — resumes from exact remaining chunks after any Colab disconnect.
- `save_checkpoint()` — online WAL-safe `sqlite3.Connection.backup`, `PRAGMA integrity_check == 'ok'`, SHA-256 digest, atomic manifest swap (`publication_allowed=False`).
- `verify_checkpoint()` & `restore_checkpoint()` — refuses tampered/truncated backups or manifests before touching the working DB.
- `import_embeddings_from_checkpoint()` — imports **only** verified `legal_chunk_embeddings` rows for matching `legal_chunks.id` values without altering `system_control`, `tasks`, `approvals`, or `execution_events`.
