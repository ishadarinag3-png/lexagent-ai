"""Deterministic tests for Colab GPU multilingual embedding checkpoint & recovery compatibility."""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from lexagent.colab_embeddings import (
    ColabEmbeddingCheckpointManager,
    E5_LARGE_MODEL,
    format_for_model,
    import_embeddings_from_checkpoint,
    normalize_and_validate_vector,
    restore_checkpoint,
    verify_checkpoint,
)
from lexagent.db import Database
from lexagent.legal_rag import HybridLegalRAG


def _seed_rag(db: Database, n_chunks: int = 4) -> HybridLegalRAG:
    rag = HybridLegalRAG(db)
    chunks = [
        {"chunk_type": "section", "section_ref": f"S.{i+1}", "paragraph_no": i + 1, "page_no": 1, "text": f"Limitation legal provision number {i+1} under CPC."}
        for i in range(n_chunks)
    ]
    rag.add_document_chunks(
        canonical_key="statute:test:colab",
        sha256="a" * 64,
        source_code="indiacode",
        title="Test Civil Act",
        doc_kind="statute",
        collection="authoritative_source",
        chunks=chunks,
    )
    return rag


def _fake_vec(seed: int, dims: int = 1024) -> list[float]:
    v = [0.0] * dims
    v[seed % dims] = 1.0
    v[(seed * 7 + 3) % dims] = 0.5
    return v


def test_format_and_vector_validation():
    assert format_for_model("  appeal limitation  ", E5_LARGE_MODEL, is_query=True) == "query: appeal limitation"
    assert format_for_model("  section 5 condonation ", E5_LARGE_MODEL, is_query=False) == "passage: section 5 condonation"
    norm = normalize_and_validate_vector([3.0, 4.0], 2)
    assert math.isclose(norm[0], 0.6, rel_tol=1e-6)
    assert math.isclose(norm[1], 0.8, rel_tol=1e-6)
    with pytest.raises(ValueError):
        normalize_and_validate_vector([1.0, 2.0], 4)
    with pytest.raises(ValueError):
        normalize_and_validate_vector([0.0, 0.0], 2)
    with pytest.raises(ValueError):
        normalize_and_validate_vector([float("nan"), 1.0], 2)


def test_resumable_batch_checkpoint_recovery_and_corrupt_rejection(tmp_path: Path):
    work_db_path = tmp_path / "colab_work.db"
    drive_db_path = tmp_path / "drive" / "lexagent_rag_e5l.sqlite"
    manifest_path = tmp_path / "drive" / "lexagent_rag_e5l.manifest.json"

    db = Database(work_db_path)
    _seed_rag(db, n_chunks=4)
    mgr = ColabEmbeddingCheckpointManager(db)

    # Batch 1: embed first 2 chunks, checkpoint to Drive path.
    batch1 = mgr.pending_chunks(collection="authoritative_source", model_name=E5_LARGE_MODEL, limit=2)
    assert len(batch1) == 2
    written1 = mgr.write_batch(
        [{**row, "vector": _fake_vec(i)} for i, row in enumerate(batch1)],
        model_name=E5_LARGE_MODEL,
        dims=1024,
    )
    assert written1 == 2
    m1 = mgr.save_checkpoint(
        drive_db_path,
        manifest_path,
        collection="authoritative_source",
        model_name=E5_LARGE_MODEL,
        dims=1024,
        device_label="colab-t4-test",
    )
    assert m1["embedded_chunks"] == 2
    assert m1["pending_chunks"] == 2
    assert m1["completed"] is False
    assert m1["publication_allowed"] is False

    # Simulate fresh Colab session recovering from Drive checkpoint.
    recovered_path = tmp_path / "fresh_session.db"
    res = restore_checkpoint(drive_db_path, manifest_path, recovered_path)
    assert res["ok"] is True
    db2 = Database(recovered_path)
    mgr2 = ColabEmbeddingCheckpointManager(db2)
    remaining = mgr2.pending_chunks(collection="authoritative_source", model_name=E5_LARGE_MODEL)
    assert len(remaining) == 2
    assert {r["chunk_id"] for r in remaining}.isdisjoint({r["chunk_id"] for r in batch1})

    # Batch 2 finishes remaining 2 chunks.
    written2 = mgr2.write_batch(
        [{**row, "vector": _fake_vec(i + 10)} for i, row in enumerate(remaining)],
        model_name=E5_LARGE_MODEL,
        dims=1024,
    )
    assert written2 == 2
    m2 = mgr2.save_checkpoint(
        drive_db_path,
        manifest_path,
        collection="authoritative_source",
        model_name=E5_LARGE_MODEL,
        dims=1024,
    )
    assert m2["embedded_chunks"] == 4
    assert m2["pending_chunks"] == 0
    assert m2["completed"] is True
    assert verify_checkpoint(drive_db_path, manifest_path)["ok"] is True

    # Tampering with backup DB MUST be refused before touching live target DB.
    target_live = tmp_path / "live_keep.db"
    target_live.write_bytes(b"ORIGINAL_KEEP")
    corrupted = tmp_path / "drive" / "corrupt.sqlite"
    corrupted.write_bytes(drive_db_path.read_bytes() + b"CORRUPT")
    bad = restore_checkpoint(corrupted, manifest_path, target_live)
    assert bad["ok"] is False
    assert bad["verification"]["reason"] == "sha256_mismatch"
    assert target_live.read_bytes() == b"ORIGINAL_KEEP"

    # publication_allowed=true manifest MUST be refused.
    tampered_manifest = tmp_path / "drive" / "bad_manifest.json"
    tampered_manifest.write_text(json.dumps({**m2, "publication_allowed": True}), encoding="utf-8")
    assert verify_checkpoint(drive_db_path, tampered_manifest)["ok"] is False


def test_import_embeddings_preserves_operational_tables_and_rag_reads_blobs(tmp_path: Path):
    src_db = Database(tmp_path / "src.db")
    _seed_rag(src_db, n_chunks=3)
    src_mgr = ColabEmbeddingCheckpointManager(src_db)
    pending = src_mgr.pending_chunks(collection="authoritative_source", model_name=E5_LARGE_MODEL)
    src_mgr.write_batch(
        [{**row, "vector": _fake_vec(i + 5)} for i, row in enumerate(pending)],
        model_name=E5_LARGE_MODEL,
        dims=1024,
    )
    ckpt_db = tmp_path / "ckpt.sqlite"
    ckpt_manifest = tmp_path / "ckpt.manifest.json"
    src_mgr.save_checkpoint(ckpt_db, ckpt_manifest, model_name=E5_LARGE_MODEL, dims=1024)

    # Copy exact 3-chunk seeded DB to target.db BEFORE embedding (so chunk IDs match verbatim),
    # then set operational state (paused) to prove import never touches operational tables.
    base_ckpt = tmp_path / "base.sqlite"
    base_manifest = tmp_path / "base.manifest.json"
    src_mgr.save_checkpoint(base_ckpt, base_manifest, model_name=E5_LARGE_MODEL, dims=1024)
    tgt_db_path = tmp_path / "target.db"
    assert restore_checkpoint(base_ckpt, base_manifest, tgt_db_path)["ok"] is True
    tgt_db = Database(tgt_db_path)
    tgt_db.execute("DELETE FROM legal_chunk_embeddings")
    tgt_db.set_control_mode("paused", "owner", "Keep operational state untouched")

    # Add an extra orphan chunk in source AFTER snapshot to verify orphan skip.
    src_db.execute(
        "INSERT INTO legal_chunks (id, doc_id, collection, chunk_type, text) VALUES (?, ?, 'authoritative_source', 'section', 'orphan')",
        ("orphan_chunk_99", pending[0]["doc_id"]),
    )
    src_mgr.write_batch(
        [{"chunk_id": "orphan_chunk_99", "doc_id": pending[0]["doc_id"], "collection": "authoritative_source", "vector": _fake_vec(99)}],
        model_name=E5_LARGE_MODEL,
        dims=1024,
    )
    src_mgr.save_checkpoint(ckpt_db, ckpt_manifest, model_name=E5_LARGE_MODEL, dims=1024)

    out = import_embeddings_from_checkpoint(ckpt_db, ckpt_manifest, tgt_db, model_name=E5_LARGE_MODEL)
    assert out["ok"] is True
    assert out["publication_allowed"] is False
    assert out["imported"] == 3
    assert out["skipped_orphan"] == 1
    assert tgt_db.get_control_mode()["mode"] == "paused"

    # Verify HybridLegalRAG can search using imported E5-large BLOB vectors cleanly.
    class _FixedQueryEmbedder:
        model_name = E5_LARGE_MODEL
        dims = 1024
        neural_transformer = True

        def embed(self, _text: str):
            return normalize_and_validate_vector(_fake_vec(5), 1024)

    tgt_rag = HybridLegalRAG(tgt_db, embedder=_FixedQueryEmbedder())
    hits = tgt_rag.search("limitation", collection="authoritative_source", limit=2)
    assert isinstance(hits, list) and len(hits) >= 1
    assert hits[0]["embedding_backend"] == E5_LARGE_MODEL
    assert hits[0]["neural_transformer"] is True
    assert hits[0]["scores"]["dense_vector"] > 0.99
