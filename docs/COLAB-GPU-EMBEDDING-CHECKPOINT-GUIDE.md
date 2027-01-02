# Google Colab GPU Multilingual Embedding & RAG Checkpoint Guide

Zero-cost compatibility layer: [`lexagent/colab_embeddings.py`](../lexagent/colab_embeddings.py) (stdlib-only; matches `legal_chunks` & `legal_chunk_embeddings` schema read by `lexagent.legal_rag.HybridLegalRAG`).

- **Supported GPU models**: `intfloat/multilingual-e5-large` (1024-dim, `query: ` / `passage: `), `BAAI/bge-m3` (1024-dim), `intfloat/multilingual-e5-small` (384-dim), `paraphrase-multilingual-MiniLM-L12-v2` (384-dim).
- **Safety**: `publication_allowed=False` enforced in checkpoint manifests and verified on every restore/import. Never put confidential client data in Colab or Google Drive.

## 1. Resume / Encode Loop (Colab T4 / L4 GPU)

```python
from pathlib import Path
from google.colab import drive
drive.mount("/content/drive")

from lexagent.db import Database
from lexagent.colab_embeddings import (
    E5_LARGE_MODEL,
    ColabEmbeddingCheckpointManager,
    build_colab_gpu_embed_fn,
    restore_checkpoint,
)

drive_dir = Path("/content/drive/MyDrive/lexagent_rag_checkpoints")
ckpt_db = drive_dir / "lexagent_rag_e5l.sqlite"
ckpt_manifest = drive_dir / "lexagent_rag_e5l.manifest.json"
local_db = Path("/content/lexagent_work.db")

# Recover automatically after a Colab disconnect (refuses corrupt backups).
if ckpt_db.exists() and ckpt_manifest.exists():
    res = restore_checkpoint(ckpt_db, ckpt_manifest, local_db)
    assert res["ok"], res

db = Database(local_db)
mgr = ColabEmbeddingCheckpointManager(db)
encode_passages, meta = build_colab_gpu_embed_fn(E5_LARGE_MODEL)  # auto CUDA + batch 64

while True:
    batch = mgr.pending_chunks(collection="authoritative_source", model_name=E5_LARGE_MODEL, limit=256)
    if not batch:
        break
    vecs = encode_passages([row["text"] for row in batch])
    mgr.write_batch(
        [{**row, "vector": v} for row, v in zip(batch, vecs)],
        model_name=E5_LARGE_MODEL,
        dims=meta["dims"],
    )
    status = mgr.save_checkpoint(
        ckpt_db,
        ckpt_manifest,
        collection="authoritative_source",
        model_name=E5_LARGE_MODEL,
        dims=meta["dims"],
        device_label=f"colab-{meta['device']}",
    )
    print(f"Checkpoint {status['checkpoint_id']}: {status['embedded_chunks']}/{status['total_chunks']}")
```

## 2. Safe Return-Import into LexAgent

Imports **only** verified `legal_chunk_embeddings` rows for matching `legal_chunks.id` values (never overwrites `system_control`, `tasks`, `approvals`, or `execution_events`):

```python
from lexagent.db import Database
from lexagent.colab_embeddings import E5_LARGE_MODEL, import_embeddings_from_checkpoint

target_db = Database("data/lexagent.db")
report = import_embeddings_from_checkpoint(ckpt_db, ckpt_manifest, target_db, model_name=E5_LARGE_MODEL)
print(report)  # {"ok": True, "imported": ..., "skipped_orphan": ..., "publication_allowed": False}
```

## 3. Recovery Guarantees

- **Disconnect mid-batch**: SQLite write is single-transaction; only committed batches enter `legal_chunk_embeddings`. Restarting calls `pending_chunks()` and resumes from the exact next chunk.
- **Disconnect mid-Drive-sync**: `save_checkpoint()` writes a temp file + `PRAGMA integrity_check` + SHA-256 + atomic `os.replace`. `verify_checkpoint()` refuses truncated/corrupted backups or tampered manifests before `restore_checkpoint()` touches the working DB.
