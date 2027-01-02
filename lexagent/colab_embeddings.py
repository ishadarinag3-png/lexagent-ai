"""Canonical Google Colab GPU / Drive resumable embedding & RAG checkpoint manager.

Ownership (Sprint 12): canonical source for both PR #54 (Sprint 11/12 GPU-RAG)
and PR #52 (backward-compatible API & tests ported verbatim).

Stdlib-only at import time (no forced torch/FlagEmbedding/GPU import) and
compatible with `lexagent.legal_rag.HybridLegalRAG`'s SQLite schema.

Supports:
  - Safe Google Drive auto-detection across `/content/drive` and `/content/gdrive`
    without mount conflicts or deleting owner files.
  - Existing repository, model-cache (with stub detection), and checkpoint discovery.
  - Separate tables for incompatible representations so vectors NEVER mix:
      * `legal_chunk_embeddings`       (dense float32, L2-normalized)
      * `legal_chunk_sparse_weights`   (BGE-M3 native lexical weights JSON)
      * `legal_chunk_multivectors`     (BGE-M3 ColBERT token matrices float32)
  - Strict model/dims compatibility guard & duplicate-ingestion prevention.
  - Online WAL-safe SQLite backups (`sqlite3.Connection.backup`), SHA-256
    integrity verification, and atomic JSON manifests (`publication_allowed=False`).
  - Safe embedding-only return import preserving `system_control`, `tasks`,
    `approvals`, and `execution_events`.
  - Lazy `BGEM3FlagModel` GPU/CPU factory (`build_colab_bge_m3_fn`) emitting
    unified dense + native sparse + multi-vector outputs + VRAM/RSS telemetry.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import resource
import sqlite3
import struct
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
COLAB_DRIVE_CANDIDATES: Tuple[Path, ...] = (Path("/content/drive"), Path("/content/gdrive"))
DEFAULT_DRIVE_SUBDIR = "lexagent_rag_checkpoints"
MIN_MODEL_WEIGHT_BYTES = 50 * 1024 * 1024  # 50 MB floor rejects stub/metadata-only caches

COLAB_GPU_MODELS: Dict[str, Dict[str, Any]] = {
    E5_LARGE_MODEL: {
        "dims": 1024,
        "query_prefix": "query: ",
        "passage_prefix": "passage: ",
        "max_chars": 2000,
        "recommended_batch_gpu": 64,
        "recommended_vram_gb": 4,
        "supports_sparse": False,
        "supports_multivector": False,
        "min_cache_mb": 500,
        "cache_patterns": ("multilingual-e5-large",),
    },
    BGE_M3_MODEL: {
        "dims": 1024,
        "query_prefix": "",
        "passage_prefix": "",
        "max_chars": 4000,
        "recommended_batch_gpu": 16,
        "recommended_vram_gb": 6,
        "supports_sparse": True,
        "supports_multivector": True,
        "min_cache_mb": 1000,
        "cache_patterns": ("bge-m3",),
    },
    E5_SMALL_MODEL: {
        "dims": 384,
        "query_prefix": "query: ",
        "passage_prefix": "passage: ",
        "max_chars": 2000,
        "recommended_batch_gpu": 128,
        "recommended_vram_gb": 2,
        "supports_sparse": False,
        "supports_multivector": False,
        "min_cache_mb": 80,
        "cache_patterns": ("multilingual-e5-small",),
    },
    NEURAL_LOCAL_MODEL: {
        "dims": 384,
        "query_prefix": "",
        "passage_prefix": "",
        "max_chars": 2000,
        "recommended_batch_gpu": 128,
        "recommended_vram_gb": 2,
        "supports_sparse": False,
        "supports_multivector": False,
        "min_cache_mb": 50,
        "cache_patterns": ("MiniLM-L12-v2",),
    },
}

EXTENDED_EMBED_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS legal_chunk_sparse_weights (
    chunk_id TEXT NOT NULL,
    doc_id TEXT NOT NULL,
    collection TEXT NOT NULL,
    model_name TEXT NOT NULL,
    weights_json TEXT NOT NULL,
    term_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    PRIMARY KEY (chunk_id, model_name)
);

CREATE TABLE IF NOT EXISTS legal_chunk_multivectors (
    chunk_id TEXT NOT NULL,
    doc_id TEXT NOT NULL,
    collection TEXT NOT NULL,
    model_name TEXT NOT NULL,
    dims INTEGER NOT NULL,
    token_count INTEGER NOT NULL,
    vec_blob BLOB NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (chunk_id, model_name)
);
"""


def ensure_extended_embeddings_schema(db: Database) -> None:
    """Create dense, native sparse, and multi-vector tables without altering prior rows."""
    ensure_embeddings_schema(db)
    for stmt in EXTENDED_EMBED_SCHEMA_SQL.strip().split(";"):
        s = stmt.strip()
        if s:
            db.execute(s)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(65536), b""):
            h.update(block)
    return h.hexdigest()


def current_peak_rss_mb() -> float:
    """Linux/POSIX peak RSS in MiB (resource.ru_maxrss is KiB on Linux)."""
    raw = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return round(float(raw) / 1024.0, 2)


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


def normalize_sparse_weights(raw_weights: Dict[Any, Any], *, max_terms: int = 256) -> Dict[str, float]:
    """Validate and prune native BGE-M3 lexical weights (positive finite weights only)."""
    cleaned: List[Tuple[str, float]] = []
    for k, v in (raw_weights or {}).items():
        tok = str(k).strip()
        if not tok:
            continue
        fv = float(v)
        if not math.isfinite(fv) or fv <= 0.0:
            continue
        cleaned.append((tok, round(fv, 6)))
    cleaned.sort(key=lambda kv: (-kv[1], kv[0]))
    return dict(cleaned[:max_terms])


def pack_multivector(matrix: Sequence[Sequence[float]], expected_dims: int, *, max_tokens: int = 128) -> Tuple[bytes, int]:
    """Validate, L2-normalize each token vector, and pack [token_count, expected_dims] float32."""
    if not matrix:
        raise ValueError("Multi-vector matrix is empty.")
    rows = matrix[:max_tokens]
    flat: List[float] = []
    for row in rows:
        flat.extend(normalize_and_validate_vector(row, expected_dims))
    return struct.pack(f"<{len(flat)}f", *flat), len(rows)


def unpack_multivector(blob: bytes, dims: int, token_count: int) -> List[Tuple[float, ...]]:
    """Unpack packed float32 [token_count, dims] matrix back into token vectors."""
    if dims <= 0 or token_count <= 0:
        return []
    expected_bytes = dims * token_count * 4
    if len(blob) != expected_bytes:
        raise ValueError(f"Corrupt multi-vector blob: expected {expected_bytes} bytes, got {len(blob)}.")
    vals = struct.unpack(f"<{dims * token_count}f", blob)
    return [vals[i * dims : (i + 1) * dims] for i in range(token_count)]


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


# ------------------------------------------------------------------ Colab Drive & Cache Discovery

def detect_mounted_drive(
    candidates: Sequence[Path] = COLAB_DRIVE_CANDIDATES,
    *,
    require_ismount: bool = False,
) -> Dict[str, Any]:
    """Detect an actually mounted Google Drive across `/content/drive` and `/content/gdrive`.

    Never deletes, unmounts, or overwrites owner files. Rejects empty placeholder
    directories created when a failed mount leaves `/content/drive` behind.
    """
    inspected: List[Dict[str, Any]] = []
    for root in candidates:
        p = Path(root)
        exists = p.exists()
        is_mount = os.path.ismount(str(p)) if exists else False
        mydrive = p / "MyDrive"
        mydrive_ok = mydrive.is_dir()
        writable = False
        if mydrive_ok:
            try:
                writable = os.access(str(mydrive), os.W_OK | os.X_OK)
            except OSError:
                writable = False
        entry = {
            "mount_root": str(p),
            "exists": exists,
            "is_mount": is_mount,
            "mydrive_dir": str(mydrive),
            "mydrive_exists": mydrive_ok,
            "writable": writable,
        }
        inspected.append(entry)
        mounted_enough = is_mount if require_ismount else (is_mount or mydrive_ok)
        if mounted_enough and mydrive_ok and writable:
            return {
                "ok": True,
                "mount_root": str(p),
                "mydrive": str(mydrive),
                "is_mount": is_mount,
                "conflict_detected": len([e for e in inspected if e["exists"]]) > 1,
                "inspected": inspected,
            }
    return {
        "ok": False,
        "mount_root": "",
        "mydrive": "",
        "reason": "no_mounted_writable_drive_found",
        "conflict_detected": sum(1 for e in inspected if e["exists"]) > 1,
        "inspected": inspected,
    }


def _dir_size_and_largest_file(path: Path) -> Tuple[int, int]:
    """Walk directory defensively returning (total_bytes, largest_file_bytes)."""
    total = 0
    largest = 0
    if not path.is_dir():
        return 0, 0
    for root, _dirs, files in os.walk(str(path)):
        for fn in files:
            fp = Path(root) / fn
            try:
                if fp.is_symlink():
                    # Resolve HuggingFace blob symlinks without failing on dangling links.
                    st = fp.stat()
                else:
                    st = fp.stat()
                sz = int(st.st_size)
                total += sz
                if sz > largest:
                    largest = sz
            except OSError:
                continue
    return total, largest


def discover_model_caches(
    search_roots: Sequence[Path],
    *,
    model_names: Sequence[str] = (BGE_M3_MODEL, E5_LARGE_MODEL),
) -> Dict[str, Any]:
    """Locate complete cached model directories and flag stub/metadata-only directories."""
    found: Dict[str, List[Dict[str, Any]]] = {m: [] for m in model_names}
    stubs_rejected: List[Dict[str, Any]] = []
    seen_dirs: set[str] = set()

    for root in search_roots:
        rp = Path(root)
        try:
            if not rp.is_dir():
                continue
            children = sorted(rp.iterdir())
        except OSError:
            continue
        for child in children:
            try:
                if not child.is_dir():
                    continue
                resolved = str(child.resolve())
            except OSError:
                continue
            cname = child.name.lower()
            if resolved in seen_dirs:
                continue
            for model_name in model_names:
                spec = COLAB_GPU_MODELS.get(model_name, {})
                patterns = spec.get("cache_patterns", (model_name.split("/")[-1],))
                if not any(pat.lower() in cname for pat in patterns):
                    continue
                seen_dirs.add(resolved)
                total_b, largest_b = _dir_size_and_largest_file(child)
                min_b = max(MIN_MODEL_WEIGHT_BYTES, int(spec.get("min_cache_mb", 50)) * 1024 * 1024)
                has_config = any(child.rglob("config.json"))
                complete = total_b >= min_b and largest_b >= MIN_MODEL_WEIGHT_BYTES and has_config
                rec = {
                    "model_name": model_name,
                    "cache_root": str(rp),
                    "model_dir": str(child),
                    "total_mb": round(total_b / (1024 * 1024), 2),
                    "largest_file_mb": round(largest_b / (1024 * 1024), 2),
                    "has_config": has_config,
                    "complete": complete,
                }
                if complete:
                    found[model_name].append(rec)
                else:
                    stubs_rejected.append({**rec, "reason": "incomplete_or_stub_cache"})
    return {
        "models": found,
        "stubs_rejected": stubs_rejected,
        "ready_models": sorted(m for m, items in found.items() if items),
    }


def discover_local_repos(search_roots: Sequence[Path], *, repo_dirname: str = "lexagent-ai") -> List[Dict[str, Any]]:
    """Find intact LexAgent repository clones without deleting or modifying any file."""
    hits: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for root in search_roots:
        rp = Path(root)
        candidates = (rp, rp / repo_dirname)
        for cand in candidates:
            if not cand.is_dir():
                continue
            marker = cand / "lexagent" / "colab_embeddings.py"
            if marker.is_file():
                key = str(cand.resolve())
                if key not in seen:
                    seen.add(key)
                    hits.append({
                        "repo_path": str(cand),
                        "has_git": (cand / ".git").exists(),
                        "has_sprint12_corpus": (cand / "data" / "sprint12_challenge" / "manifest.json").is_file(),
                    })
    return hits


def discover_checkpoints(search_roots: Sequence[Path]) -> List[Dict[str, Any]]:
    """Discover `.manifest.json` + matching `.sqlite` backups and verify integrity."""
    out: List[Dict[str, Any]] = []
    seen: set[str] = set()
    for root in search_roots:
        rp = Path(root)
        if not rp.is_dir():
            continue
        for manifest in sorted(rp.glob("*.manifest.json")):
            key = str(manifest.resolve())
            if key in seen:
                continue
            seen.add(key)
            try:
                meta = json.loads(manifest.read_text(encoding="utf-8"))
                db_name = str(meta.get("backup_filename") or "")
            except Exception:
                out.append({"manifest": str(manifest), "ok": False, "reason": "invalid_manifest_json"})
                continue
            db_path = manifest.parent / db_name if db_name else manifest.with_name(manifest.name.replace(".manifest.json", ".sqlite"))
            ver = verify_checkpoint(db_path, manifest)
            out.append({"manifest": str(manifest), "backup_db": str(db_path), **ver})
    return out


# ------------------------------------------------------------------ Schema Compatibility Guard

def assert_compatible_embeddings(
    db: Database,
    *,
    collection: str,
    model_name: str,
    dims: int,
) -> Dict[str, Any]:
    """Refuse incompatible vector mixing (same model_name with mismatched dims)."""
    ensure_extended_embeddings_schema(db)
    mismatch = db.query_all(
        "SELECT DISTINCT dims, COUNT(*) AS n FROM legal_chunk_embeddings "
        "WHERE collection = ? AND model_name = ? AND dims != ? GROUP BY dims",
        (collection, model_name, int(dims)),
    )
    if mismatch:
        raise ValueError(
            f"Incompatible vector dims stored for model '{model_name}' in '{collection}': "
            f"expected {dims}, found {mismatch}. Refusing to mix vectors."
        )
    other_models = db.query_all(
        "SELECT model_name, dims, COUNT(*) AS n FROM legal_chunk_embeddings "
        "WHERE collection = ? AND model_name != ? GROUP BY model_name, dims",
        (collection, model_name),
    )
    return {
        "ok": True,
        "collection": collection,
        "model_name": model_name,
        "dims": int(dims),
        "coexisting_models": other_models,
    }


def prevent_duplicate_ingestion(db: Database, *, collection: str, sha256: str) -> bool:
    """Return True if a document with `sha256` already exists in `collection`."""
    row = db.query_one(
        "SELECT id FROM legal_documents WHERE collection = ? AND sha256 = ? LIMIT 1",
        (collection, sha256),
    )
    return row is not None


# ------------------------------------------------------------------ Checkpoint Manager

class ColabEmbeddingCheckpointManager:
    """Manages resumable GPU embedding writes (dense, sparse, multi-vector) & Drive checkpoints."""

    def __init__(self, db: Database) -> None:
        self.db = db
        ensure_extended_embeddings_schema(db)

    def count_status(self, *, collection: str, model_name: str) -> Dict[str, int]:
        total_row = self.db.query_one(
            "SELECT COUNT(*) AS c FROM legal_chunks WHERE collection = ?",
            (collection,),
        ) or {"c": 0}
        emb_row = self.db.query_one(
            "SELECT COUNT(*) AS c FROM legal_chunk_embeddings WHERE collection = ? AND model_name = ?",
            (collection, model_name),
        ) or {"c": 0}
        sp_row = self.db.query_one(
            "SELECT COUNT(*) AS c FROM legal_chunk_sparse_weights WHERE collection = ? AND model_name = ?",
            (collection, model_name),
        ) or {"c": 0}
        mv_row = self.db.query_one(
            "SELECT COUNT(*) AS c FROM legal_chunk_multivectors WHERE collection = ? AND model_name = ?",
            (collection, model_name),
        ) or {"c": 0}
        total = int(total_row["c"])
        embedded = int(emb_row["c"])
        return {
            "total_chunks": total,
            "embedded_chunks": embedded,
            "pending_chunks": max(0, total - embedded),
            "sparse_chunks": int(sp_row["c"]),
            "multivector_chunks": int(mv_row["c"]),
        }

    def pending_chunks(
        self,
        *,
        collection: str = "authoritative_source",
        model_name: str,
        limit: Optional[int] = None,
        modality: str = "dense",
    ) -> List[Dict[str, Any]]:
        """Return chunks not yet embedded for `(model_name, modality)`, enabling exact resume."""
        table_map = {
            "dense": "legal_chunk_embeddings",
            "sparse": "legal_chunk_sparse_weights",
            "multivector": "legal_chunk_multivectors",
        }
        table = table_map.get(modality)
        if not table:
            raise ValueError(f"Unknown modality '{modality}'. Expected dense, sparse, or multivector.")
        sql = (
            "SELECT c.id AS chunk_id, c.doc_id, c.collection, c.section_ref, c.text "
            "FROM legal_chunks c "
            f"LEFT JOIN {table} e "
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
        """Atomically persist one batch of validated L2-normalized dense vectors."""
        if not records:
            return 0
        cols = {str(r["collection"]) for r in records}
        for col in cols:
            assert_compatible_embeddings(self.db, collection=col, model_name=model_name, dims=dims)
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

    def write_sparse_batch(
        self,
        records: Sequence[Dict[str, Any]],
        *,
        model_name: str = BGE_M3_MODEL,
        max_terms: int = 256,
    ) -> int:
        """Atomically persist BGE-M3 native lexical weight dictionaries."""
        if not records:
            return 0
        now = utc_now_iso()
        rows: List[Tuple[Any, ...]] = []
        for rec in records:
            weights = normalize_sparse_weights(rec.get("lexical_weights") or {}, max_terms=max_terms)
            rows.append(
                (
                    str(rec["chunk_id"]),
                    str(rec["doc_id"]),
                    str(rec["collection"]),
                    model_name,
                    json.dumps(weights, ensure_ascii=False, separators=(",", ":")),
                    len(weights),
                    now,
                )
            )
        with self.db.transaction() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO legal_chunk_sparse_weights "
                "(chunk_id, doc_id, collection, model_name, weights_json, term_count, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        return len(rows)

    def write_multivector_batch(
        self,
        records: Sequence[Dict[str, Any]],
        *,
        model_name: str = BGE_M3_MODEL,
        dims: int = 1024,
        max_tokens: int = 128,
    ) -> int:
        """Atomically persist ColBERT-style late-interaction multi-vector matrices."""
        if not records:
            return 0
        now = utc_now_iso()
        rows: List[Tuple[Any, ...]] = []
        for rec in records:
            blob, tok_count = pack_multivector(rec["colbert_vecs"], dims, max_tokens=max_tokens)
            rows.append(
                (
                    str(rec["chunk_id"]),
                    str(rec["doc_id"]),
                    str(rec["collection"]),
                    model_name,
                    int(dims),
                    int(tok_count),
                    blob,
                    now,
                )
            )
        with self.db.transaction() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO legal_chunk_multivectors "
                "(chunk_id, doc_id, collection, model_name, dims, token_count, vec_blob, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                rows,
            )
        return len(rows)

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
            "schema_version": 2,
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
    """Fail-closed validation of v1/v2 persisted Drive/local checkpoints before resume/import."""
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
        col = manifest.get("collection", "")
        model = manifest.get("model_name", "")
        row = conn.execute(
            "SELECT COUNT(*) FROM legal_chunk_embeddings WHERE collection = ? AND model_name = ?",
            (col, model),
        ).fetchone()
        actual_count = int(row[0]) if row else 0
        sparse_actual = 0
        mv_actual = 0
        if "sparse_chunks" in manifest:
            s_row = conn.execute(
                "SELECT COUNT(*) FROM legal_chunk_sparse_weights WHERE collection = ? AND model_name = ?",
                (col, model),
            ).fetchone()
            sparse_actual = int(s_row[0]) if s_row else 0
            if sparse_actual != int(manifest["sparse_chunks"]):
                return {"ok": False, "reason": "sparse_count_mismatch", "expected": manifest["sparse_chunks"], "actual": sparse_actual}
        if "multivector_chunks" in manifest:
            m_row = conn.execute(
                "SELECT COUNT(*) FROM legal_chunk_multivectors WHERE collection = ? AND model_name = ?",
                (col, model),
            ).fetchone()
            mv_actual = int(m_row[0]) if m_row else 0
            if mv_actual != int(manifest["multivector_chunks"]):
                return {"ok": False, "reason": "multivector_count_mismatch", "expected": manifest["multivector_chunks"], "actual": mv_actual}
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
        "sparse_chunks": sparse_actual,
        "multivector_chunks": mv_actual,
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
    include_sparse: bool = True,
    include_multivector: bool = True,
) -> Dict[str, Any]:
    """Merge verified embeddings only (never modifies tasks, control, approvals, or audit tables)."""
    verified = verify_checkpoint(source_db_path, manifest_path)
    if not verified["ok"]:
        return {"ok": False, "status": "import_refused", "verification": verified, "imported": 0, "skipped_orphan": 0}
    if verified.get("model_name") != model_name or verified.get("collection") != collection:
        return {"ok": False, "status": "model_or_collection_mismatch", "verification": verified, "imported": 0, "skipped_orphan": 0}

    ensure_extended_embeddings_schema(target_db)
    dims = int(verified.get("dims") or 0)
    if dims > 0:
        assert_compatible_embeddings(target_db, collection=collection, model_name=model_name, dims=dims)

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
        existing_tables = {r[0] for r in src.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        sp_rows = (
            src.execute(
                "SELECT chunk_id, doc_id, collection, model_name, weights_json, term_count, created_at "
                "FROM legal_chunk_sparse_weights WHERE collection = ? AND model_name = ?",
                (collection, model_name),
            ).fetchall()
            if include_sparse and "legal_chunk_sparse_weights" in existing_tables
            else []
        )
        mv_rows = (
            src.execute(
                "SELECT chunk_id, doc_id, collection, model_name, dims, token_count, vec_blob, created_at "
                "FROM legal_chunk_multivectors WHERE collection = ? AND model_name = ?",
                (collection, model_name),
            ).fetchall()
            if include_multivector and "legal_chunk_multivectors" in existing_tables
            else []
        )
    finally:
        src.close()

    to_insert: List[Tuple[Any, ...]] = []
    skipped = 0
    for r in rows:
        if r["chunk_id"] not in valid_chunk_ids:
            skipped += 1
            continue
        to_insert.append(
            (r["chunk_id"], r["doc_id"], r["collection"], r["model_name"], int(r["dims"]), int(r["neural_transformer"]), r["vec_blob"], r["created_at"])
        )
    sp_insert = [
        (r["chunk_id"], r["doc_id"], r["collection"], r["model_name"], r["weights_json"], int(r["term_count"]), r["created_at"])
        for r in sp_rows
        if r["chunk_id"] in valid_chunk_ids
    ]
    mv_insert = [
        (r["chunk_id"], r["doc_id"], r["collection"], r["model_name"], int(r["dims"]), int(r["token_count"]), r["vec_blob"], r["created_at"])
        for r in mv_rows
        if r["chunk_id"] in valid_chunk_ids
    ]

    with target_db.transaction() as conn:
        if to_insert:
            conn.executemany(
                "INSERT OR REPLACE INTO legal_chunk_embeddings "
                "(chunk_id, doc_id, collection, model_name, dims, neural_transformer, vec_blob, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                to_insert,
            )
        if sp_insert:
            conn.executemany(
                "INSERT OR REPLACE INTO legal_chunk_sparse_weights "
                "(chunk_id, doc_id, collection, model_name, weights_json, term_count, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                sp_insert,
            )
        if mv_insert:
            conn.executemany(
                "INSERT OR REPLACE INTO legal_chunk_multivectors "
                "(chunk_id, doc_id, collection, model_name, dims, token_count, vec_blob, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                mv_insert,
            )
    return {
        "ok": True,
        "status": "imported",
        "model_name": model_name,
        "collection": collection,
        "imported": len(to_insert),
        "imported_sparse": len(sp_insert),
        "imported_multivector": len(mv_insert),
        "skipped_orphan": skipped,
        "checkpoint_id": verified["checkpoint_id"],
        "publication_allowed": False,
    }


# ------------------------------------------------------------------ Lazy GPU Factories

def build_colab_gpu_embed_fn(
    model_name: str = E5_LARGE_MODEL,
    *,
    device: Optional[str] = None,
    batch_size: Optional[int] = None,
) -> Tuple[Callable[[Sequence[str]], List[List[float]]], Dict[str, Any]]:
    """Lazy Colab GPU dense encoder factory using `sentence-transformers`."""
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

    gpu_vram_mb = (
        round(torch.cuda.max_memory_allocated() / (1024 * 1024), 2)
        if chosen_device == "cuda" and torch.cuda.is_available()
        else None
    )
    return encode_passages, {
        "model_name": model_name,
        "dims": int(spec["dims"]),
        "device": chosen_device,
        "batch_size": chosen_batch,
        "gpu_vram_peak_mb": gpu_vram_mb,
        "peak_rss_mb": current_peak_rss_mb(),
    }


def build_colab_bge_m3_fn(
    *,
    device: Optional[str] = None,
    batch_size: Optional[int] = None,
    max_length: int = 1024,
    return_dense: bool = True,
    return_sparse: bool = True,
    return_colbert_vecs: bool = True,
    use_fp16: Optional[bool] = None,
) -> Tuple[Callable[[Sequence[str]], Dict[str, Any]], Dict[str, Any]]:
    """Lazy `BAAI/bge-m3` unified encoder factory (dense + native sparse + ColBERT multi-vector).

    Never imported on CPU CI; requires `FlagEmbedding` + `torch` inside Colab or a local GPU host.
    """
    import torch
    from FlagEmbedding import BGEM3FlagModel  # type: ignore[import-not-found]

    spec = COLAB_GPU_MODELS[BGE_M3_MODEL]
    chosen_device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    chosen_fp16 = bool(chosen_device == "cuda") if use_fp16 is None else bool(use_fp16)
    chosen_batch = int(batch_size or (spec["recommended_batch_gpu"] if chosen_device == "cuda" else 4))
    if chosen_device == "cuda" and torch.cuda.is_available():
        torch.cuda.reset_peak_memory_stats()
    model = BGEM3FlagModel(BGE_M3_MODEL, use_fp16=chosen_fp16, device=chosen_device)

    def encode_texts(texts: Sequence[str]) -> Dict[str, Any]:
        cleaned = [format_for_model(t, BGE_M3_MODEL, is_query=False) or " " for t in texts]
        out = model.encode(
            cleaned,
            batch_size=chosen_batch,
            max_length=max_length,
            return_dense=return_dense,
            return_sparse=return_sparse,
            return_colbert_vecs=return_colbert_vecs,
        )
        dense_list = [
            normalize_and_validate_vector(v.tolist(), int(spec["dims"]))
            for v in (out.get("dense_vecs") if return_dense else [])
        ]
        sparse_list = [
            normalize_sparse_weights(w)
            for w in (out.get("lexical_weights") if return_sparse else [])
        ]
        colbert_list = [
            [[float(x) for x in row] for row in mat]
            for mat in (out.get("colbert_vecs") if return_colbert_vecs else [])
        ]
        return {
            "dense_vecs": dense_list,
            "lexical_weights": sparse_list,
            "colbert_vecs": colbert_list,
            "gpu_vram_peak_mb": (
                round(torch.cuda.max_memory_allocated() / (1024 * 1024), 2)
                if chosen_device == "cuda" and torch.cuda.is_available()
                else None
            ),
            "peak_rss_mb": current_peak_rss_mb(),
        }

    return encode_texts, {
        "model_name": BGE_M3_MODEL,
        "dims": int(spec["dims"]),
        "device": chosen_device,
        "use_fp16": chosen_fp16,
        "batch_size": chosen_batch,
        "supports_dense": return_dense,
        "supports_sparse": return_sparse,
        "supports_multivector": return_colbert_vecs,
    }
