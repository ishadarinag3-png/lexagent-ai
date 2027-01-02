"""Google Colab GPU multilingual embedding & RAG checkpoint compatibility layer.

Stdlib-only helper (no forced torch/GPU import) compatible with the exact
`legal_chunks` and `legal_chunk_embeddings` SQLite schema used by
`lexagent.legal_rag.HybridLegalRAG`.

Supports:
  - Resumable chunk selection after Colab disconnects (`pending_chunks`).
  - Exact model prefixing (`query: ` / `passage: ` for E5 models) and strict
    L2-normalization + NaN/Inf/dims validation.
  - Online WAL-safe SQLite checkpoints (`sqlite3.Connection.backup`), SHA-256
    integrity verification, and atomic JSON manifests (`publication_allowed=False`).
  - Safe checkpoint restore (never overwrites a live DB with a corrupt backup).
  - Read-only embedding import back into a LexAgent DB without touching
    `system_control`, `tasks`, `approvals`, or `execution_events`.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lexagent.db import Database, utc_now_iso
from lexagent.legal_embeddings import (
    E5_LARGE_MODEL,
    E5_SMALL_MODEL,
    NEURAL_LOCAL_MODEL,
    ensure_embeddings_schema,
    pack_vector,
)

BGE_M3_MODEL = "BAAI/bge-m3"

COLAB_GPU_MODELS: Dict[str, Dict[str, Any]] = {
    E5_LARGE_MODEL: {
        "dims": 1024,
        "query_prefix": "query: ",
        "passage_prefix": "passage: ",
        "max_chars": 2000,
        "recommended_batch_gpu": 64,
        "recommended_vram_gb": 4,
    },
    BGE_M3_MODEL: {
        "dims": 1024,
        "query_prefix": "",
        "passage_prefix": "",
        "max_chars": 2000,
        "recommended_batch_gpu": 32,
        "recommended_vram_gb": 6,
    },
    E5_SMALL_MODEL: {
        "dims": 384,
        "query_prefix": "query: ",
        "passage_prefix": "passage: ",
        "max_chars": 2000,
        "recommended_batch_gpu": 128,
        "recommended_vram_gb": 2,
    },
    NEURAL_LOCAL_MODEL: {
        "dims": 384,
        "query_prefix": "",
        "passage_prefix": "",
        "max_chars": 2000,
        "recommended_batch_gpu": 128,
        "recommended_vram_gb": 2,
    },
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def format_for_model(text: str, model_name: str, *, is_query: bool = False) -> str:
    spec = COLAB_GPU_MODELS.get(model_name)
    max_chars = int(spec["max_chars"]) if spec else 2000
    clean = " ".join((text or "").split()).strip()[:max_chars]
    if not clean:
        return ""
    if spec is None:
        return clean
    prefix = spec["query_prefix"] if is_query else spec["passage_prefix"]
    return f"{prefix}{clean}"


def normalize_and_validate_vector(vec: Sequence[float], expected_dims: int) -> List[float]:
    if len(vec) != expected_dims or expected_dims <= 0:
        raise ValueError(f"Expected {expected_dims} dimensions, got {len(vec)}.")
    out: List[float] = []
    sq_sum = 0.0
    for val in vec:
        fv = float(val)
        if not math.isfinite(fv):
            raise ValueError("Embedding vector contains NaN or Inf.")
        out.append(fv)
        sq_sum += fv * fv
    mag = math.sqrt(sq_sum)
    if mag == 0.0:
        raise ValueError("Embedding vector has zero L2 norm.")
    return [x / mag for x in out]


def _atomic_write_json(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".ckpt_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
    finally:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)


def _sqlite_integrity_ok(db_path: Path) -> Tuple[bool, str]:
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute("PRAGMA integrity_check").fetchone()
        val = str(row[0]) if row else "missing"
        return val == "ok", val
    finally:
        conn.close()


class ColabEmbeddingCheckpointManager:
    """Manages resumable GPU embedding writes and Drive-safe SQLite checkpoints."""

    def __init__(self, db: Database) -> None:
        self.db = db
        ensure_embeddings_schema(db)

    def count_status(self, *, collection: str, model_name: str) -> Dict[str, int]:
        total_row = self.db.query_one(
            "SELECT COUNT(*) AS c FROM legal_chunks WHERE collection = ?",
            (collection,),
        ) or {"c": 0}
        emb_row = self.db.query_one(
            "SELECT COUNT(*) AS c FROM legal_chunk_embeddings WHERE collection = ? AND model_name = ?",
            (collection, model_name),
        ) or {"c": 0}
        total = int(total_row["c"])
        embedded = int(emb_row["c"])
        return {
            "total_chunks": total,
            "embedded_chunks": embedded,
            "pending_chunks": max(0, total - embedded),
        }

    def pending_chunks(
        self,
        *,
        collection: str = "authoritative_source",
        model_name: str,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """Return chunks not yet embedded for `model_name`, enabling exact resume."""
        sql = (
            "SELECT c.id AS chunk_id, c.doc_id, c.collection, c.section_ref, c.text "
            "FROM legal_chunks c "
            "LEFT JOIN legal_chunk_embeddings e "
            "  ON e.chunk_id = c.id AND e.model_name = ? "
            "WHERE c.collection = ? AND e.chunk_id IS NULL "
            "ORDER BY c.doc_id ASC, c.id ASC"
        )
        params: List[Any] = [model_name, collection]
        if limit is not None:
            sql += " LIMIT ?"
            params.append(max(1, int(limit)))
        return self.db.query_all(sql, tuple(params))

    def write_batch(
        self,
        records: Sequence[Dict[str, Any]],
        *,
        model_name: str,
        dims: int,
        neural_transformer: bool = True,
    ) -> int:
        """Atomically persist one batch of validated L2-normalized vectors."""
        if not records:
            return 0
        now = utc_now_iso()
        packed_rows: List[Tuple[Any, ...]] = []
        for rec in records:
            norm_vec = normalize_and_validate_vector(rec["vector"], dims)
            packed_rows.append(
                (
                    str(rec["chunk_id"]),
                    str(rec["doc_id"]),
                    str(rec["collection"]),
                    model_name,
                    int(dims),
                    1 if neural_transformer else 0,
                    pack_vector(norm_vec),
                    now,
                )
            )
        with self.db.transaction() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO legal_chunk_embeddings "
                "(chunk_id, doc_id, collection, model_name, dims, neural_transformer, vec_blob, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                packed_rows,
            )
        return len(packed_rows)

    def save_checkpoint(
        self,
        backup_db_path: Path,
        manifest_path: Path,
        *,
        collection: str = "authoritative_source",
        model_name: str,
        dims: int,
        device_label: str = "colab-gpu",
        extra_meta: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Create a WAL-safe online SQLite backup + SHA-256 manifest (atomic swap)."""
        backup_db_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_db_str = tempfile.mkstemp(prefix=".lex_ckpt_", suffix=".sqlite", dir=str(backup_db_path.parent))
        os.close(fd)
        tmp_db = Path(tmp_db_str)
        try:
            src_conn = sqlite3.connect(str(self.db.path))
            dst_conn = sqlite3.connect(str(tmp_db))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()
                src_conn.close()
            ok, check_msg = _sqlite_integrity_ok(tmp_db)
            if not ok:
                raise RuntimeError(f"Checkpoint SQLite integrity check failed: {check_msg}")
            digest = sha256_file(tmp_db)
            size_bytes = tmp_db.stat().st_size
            os.replace(tmp_db, backup_db_path)
        finally:
            if tmp_db.exists():
                tmp_db.unlink()

        counts = self.count_status(collection=collection, model_name=model_name)
        manifest: Dict[str, Any] = {
            "schema_version": 1,
            "checkpoint_id": f"ckpt_{digest[:12]}",
            "collection": collection,
            "model_name": model_name,
            "dims": int(dims),
            "device_label": device_label,
            "backup_filename": backup_db_path.name,
            "backup_size_bytes": size_bytes,
            "db_sha256": digest,
            "sqlite_integrity": "ok",
            **counts,
            "completed": counts["pending_chunks"] == 0 and counts["total_chunks"] > 0,
            "publication_allowed": False,
            "created_at": utc_now_iso(),
        }
        if extra_meta:
            manifest["extra_meta"] = dict(extra_meta)
        _atomic_write_json(manifest_path, manifest)
        return manifest


def verify_checkpoint(backup_db_path: Path, manifest_path: Path) -> Dict[str, Any]:
    """Fail-closed validation of a persisted Drive/local checkpoint before resume/import."""
    if not backup_db_path.is_file() or not manifest_path.is_file():
        return {"ok": False, "reason": "missing_checkpoint_or_manifest"}
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception:
        return {"ok": False, "reason": "invalid_manifest_json"}
    if manifest.get("publication_allowed") is not False:
        return {"ok": False, "reason": "publication_allowed_must_be_false"}
    actual_sha = sha256_file(backup_db_path)
    if actual_sha != manifest.get("db_sha256"):
        return {"ok": False, "reason": "sha256_mismatch", "expected": manifest.get("db_sha256"), "actual": actual_sha}
    ok, check_msg = _sqlite_integrity_ok(backup_db_path)
    if not ok:
        return {"ok": False, "reason": "sqlite_integrity_failed", "detail": check_msg}
    conn = sqlite3.connect(str(backup_db_path))
    try:
        row = conn.execute(
            "SELECT COUNT(*) FROM legal_chunk_embeddings WHERE collection = ? AND model_name = ?",
            (manifest.get("collection", ""), manifest.get("model_name", "")),
        ).fetchone()
        actual_count = int(row[0]) if row else 0
    except Exception as exc:
        return {"ok": False, "reason": "embeddings_table_missing_or_unreadable", "detail": type(exc).__name__}
    finally:
        conn.close()
    if actual_count != int(manifest.get("embedded_chunks", -1)):
        return {
            "ok": False,
            "reason": "embedded_count_mismatch",
            "expected": manifest.get("embedded_chunks"),
            "actual": actual_count,
        }
    return {
        "ok": True,
        "checkpoint_id": manifest.get("checkpoint_id"),
        "model_name": manifest.get("model_name"),
        "dims": manifest.get("dims"),
        "collection": manifest.get("collection"),
        "embedded_chunks": actual_count,
        "pending_chunks": manifest.get("pending_chunks"),
        "db_sha256": actual_sha,
    }


def restore_checkpoint(backup_db_path: Path, manifest_path: Path, target_db_path: Path) -> Dict[str, Any]:
    """Verify checkpoint integrity first, then atomically restore to `target_db_path`."""
    verified = verify_checkpoint(backup_db_path, manifest_path)
    if not verified["ok"]:
        return {"ok": False, "status": "restore_refused", "verification": verified}
    target_db_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_str = tempfile.mkstemp(prefix=".lex_restore_", suffix=".sqlite", dir=str(target_db_path.parent))
    os.close(fd)
    tmp_db = Path(tmp_str)
    try:
        src = sqlite3.connect(str(backup_db_path))
        dst = sqlite3.connect(str(tmp_db))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        ok, detail = _sqlite_integrity_ok(tmp_db)
        if not ok:
            return {"ok": False, "status": "restore_integrity_failed", "detail": detail}
        os.replace(tmp_db, target_db_path)
        return {"ok": True, "status": "restored", "target_db": str(target_db_path), "verification": verified}
    finally:
        if tmp_db.exists():
            tmp_db.unlink()


def import_embeddings_from_checkpoint(
    source_db_path: Path,
    manifest_path: Path,
    target_db: Database,
    *,
    model_name: str,
    collection: str = "authoritative_source",
) -> Dict[str, Any]:
    """Merge verified embeddings only (never modifies tasks, control, approvals, or audit tables)."""
    verified = verify_checkpoint(source_db_path, manifest_path)
    if not verified["ok"]:
        return {"ok": False, "status": "import_refused", "verification": verified, "imported": 0, "skipped_orphan": 0}
    if verified.get("model_name") != model_name or verified.get("collection") != collection:
        return {"ok": False, "status": "model_or_collection_mismatch", "verification": verified, "imported": 0, "skipped_orphan": 0}

    ensure_embeddings_schema(target_db)
    valid_chunk_ids = {
        r["id"]
        for r in target_db.query_all("SELECT id FROM legal_chunks WHERE collection = ?", (collection,))
    }
    src = sqlite3.connect(str(source_db_path))
    src.row_factory = sqlite3.Row
    try:
        rows = src.execute(
            "SELECT chunk_id, doc_id, collection, model_name, dims, neural_transformer, vec_blob, created_at "
            "FROM legal_chunk_embeddings WHERE collection = ? AND model_name = ?",
            (collection, model_name),
        ).fetchall()
    finally:
        src.close()

    to_insert: List[Tuple[Any, ...]] = []
    skipped = 0
    for r in rows:
        if r["chunk_id"] not in valid_chunk_ids:
            skipped += 1
            continue
        to_insert.append(
            (
                r["chunk_id"],
                r["doc_id"],
                r["collection"],
                r["model_name"],
                int(r["dims"]),
                int(r["neural_transformer"]),
                r["vec_blob"],
                r["created_at"],
            )
        )
    if to_insert:
        with target_db.transaction() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO legal_chunk_embeddings "
                "(chunk_id, doc_id, collection, model_name, dims, neural_transformer, vec_blob, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                to_insert,
            )
    return {
        "ok": True,
        "status": "imported",
        "model_name": model_name,
        "collection": collection,
        "imported": len(to_insert),
        "skipped_orphan": skipped,
        "checkpoint_id": verified["checkpoint_id"],
        "publication_allowed": False,
    }


def build_colab_gpu_embed_fn(
    model_name: str = E5_LARGE_MODEL,
    *,
    device: Optional[str] = None,
    batch_size: Optional[int] = None,
) -> Tuple[Callable[[Sequence[str]], List[List[float]]], Dict[str, Any]]:
    """Lazy Colab GPU encoder factory using `sentence-transformers` (only imported when called)."""
    if model_name not in COLAB_GPU_MODELS:
        raise ValueError(f"Unsupported Colab model '{model_name}'. Choose from {sorted(COLAB_GPU_MODELS)}.")
    import torch
    from sentence_transformers import SentenceTransformer

    spec = COLAB_GPU_MODELS[model_name]
    chosen_device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    chosen_batch = int(batch_size or (spec["recommended_batch_gpu"] if chosen_device == "cuda" else 8))
    model = SentenceTransformer(model_name, device=chosen_device)

    def encode_passages(texts: Sequence[str]) -> List[List[float]]:
        formatted = [format_for_model(t, model_name, is_query=False) or " " for t in texts]
        vectors = model.encode(
            formatted,
            batch_size=chosen_batch,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return [normalize_and_validate_vector(v.tolist(), int(spec["dims"])) for v in vectors]

    return encode_passages, {
        "model_name": model_name,
        "dims": int(spec["dims"]),
        "device": chosen_device,
        "batch_size": chosen_batch,
    }
