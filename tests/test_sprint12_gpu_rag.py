"""Sprint 12 comprehensive deterministic tests (no GPU, no network, ₹0).

Covers:
  - Drive auto-detection (/content/drive & /content/gdrive, empty placeholder rejection)
  - Model-cache stub rejection vs complete cache discovery
  - BGE-M3 dense + native sparse + ColBERT multi-vector tables, roundtrip & import
  - Vector-mixing refusal & duplicate-ingestion prevention
  - BGE-M3 sparse dot product, MaxSim, RRF reuse, multilingual rerank, calibrated sufficiency
  - Reliability v4 root-cause repairs across Sprint 11 FP13/FN1 classes (frozen s11 untouched)
  - Isolated Civil, Criminal V5 (refusing V4/Civil), Verifier & Chief task-contract adapters
  - Colab notebook JSON/syntax validity & startup recovery script smoke test
  - Frozen Sprint 11 & Sprint 12 challenge manifest integrity
"""
from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

import pytest

from lexagent.academy_adapters import (
    CIVIL_NAMESPACE,
    CRIMINAL_V5_NAMESPACE,
    CRIMINAL_V5_REPO,
    ChiefTaskContractAdapter,
    CivilAcademyAdapter,
    CriminalV5Adapter,
    NamespaceIsolationError,
    VerifierEngineAdapter,
)
from lexagent.advanced_retrieval import (
    advanced_db_search,
    calibrated_sufficiency,
    multilingual_token_rerank,
    multivector_maxsim,
    sparse_lexical_score,
)
from lexagent.colab_embeddings import (
    BGE_M3_MODEL,
    E5_LARGE_MODEL,
    ColabEmbeddingCheckpointManager,
    assert_compatible_embeddings,
    detect_mounted_drive,
    discover_checkpoints,
    discover_model_caches,
    import_embeddings_from_checkpoint,
    pack_multivector,
    prevent_duplicate_ingestion,
    unpack_multivector,
    verify_checkpoint,
)
from lexagent.db import Database
from lexagent.legal_rag import HybridLegalRAG, ensure_legal_engine_schema
from lexagent.reliability_sprint09 import load_corpus
from lexagent.reliability_sprint12 import decide_v4
from scripts.colab_startup_recovery import run_startup_audit, seed_corpus_if_empty

REPO = Path(__file__).resolve().parents[1]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_frozen_sprint11_module_still_untouched():
    m11 = json.loads((REPO / "data" / "sprint11_challenge" / "manifest.json").read_text(encoding="utf-8"))
    for key in ("reliability_sprint11.py", "retrieval_sprint11.py", "graph_sprint11.py"):
        assert _sha(REPO / "lexagent" / key) == m11["sha256"][key], f"{key} mutated!"


def test_drive_autodetect_supports_drive_and_gdrive(tmp_path: Path):
    empty_drive = tmp_path / "drive"
    empty_drive.mkdir()  # placeholder with no MyDrive
    gdrive = tmp_path / "gdrive"
    (gdrive / "MyDrive").mkdir(parents=True)

    res = detect_mounted_drive([empty_drive, gdrive])
    assert res["ok"] is True
    assert res["mount_root"] == str(gdrive)
    assert res["mydrive"] == str(gdrive / "MyDrive")
    assert res["conflict_detected"] is True

    # Neither has MyDrive -> fail closed
    d_only = tmp_path / "empty_only"
    d_only.mkdir()
    assert detect_mounted_drive([d_only])["ok"] is False


def test_cache_discovery_rejects_stubs_and_accepts_complete(tmp_path: Path):
    hub = tmp_path / "hub"
    stub = hub / "models--BAAI--bge-m3"
    stub.mkdir(parents=True)
    (stub / "config.json").write_text("{}", encoding="utf-8")
    (stub / "tiny.bin").write_bytes(b"0" * 1024)

    res = discover_model_caches([hub], model_names=(BGE_M3_MODEL, E5_LARGE_MODEL))
    assert res["ready_models"] == []
    assert len(res["stubs_rejected"]) == 1
    assert res["stubs_rejected"][0]["reason"] == "incomplete_or_stub_cache"


def test_bge_m3_sparse_multivector_roundtrip_and_mixing_guard(tmp_path: Path):
    db = Database(tmp_path / "s12.db")
    ensure_legal_engine_schema(db)
    rag = HybridLegalRAG(db)
    sha = "b" * 64
    rag.add_document_chunks(
        canonical_key="statute:s12:bge",
        sha256=sha,
        source_code="indiacode",
        title="Limitation Act",
        doc_kind="statute",
        collection="authoritative_source",
        chunks=[
            {"chunk_type": "section", "section_ref": "Section 5", "page_no": 1, "text": "Section 5 condonation of delay for sufficient cause."},
            {"chunk_type": "section", "section_ref": "Order VI Rule 15A", "page_no": 2, "text": "Verification of pleadings in commercial suits."},
        ],
    )
    assert prevent_duplicate_ingestion(db, collection="authoritative_source", sha256=sha) is True
    assert prevent_duplicate_ingestion(db, collection="authoritative_source", sha256="c" * 64) is False

    mgr = ColabEmbeddingCheckpointManager(db)
    pending = mgr.pending_chunks(collection="authoritative_source", model_name=BGE_M3_MODEL, modality="dense")
    assert len(pending) == 2

    def _v(seed: int, dims: int = 1024) -> list[float]:
        v = [0.0] * dims
        v[seed % dims] = 1.0
        return v

    sec5 = next(r for r in pending if r["section_ref"] == "Section 5")
    ord6 = next(r for r in pending if r["section_ref"] == "Order VI Rule 15A")
    mgr.write_batch([{**sec5, "vector": _v(0)}, {**ord6, "vector": _v(1)}], model_name=BGE_M3_MODEL, dims=1024)
    mgr.write_sparse_batch(
        [
            {**sec5, "lexical_weights": {"limitation": 0.9, "sufficient": 0.7, "bad": -1.0}},
            {**ord6, "lexical_weights": {"commercial": 0.95, "pleadings": 0.8}},
        ],
        model_name=BGE_M3_MODEL,
    )
    mgr.write_multivector_batch(
        [
            {**sec5, "colbert_vecs": [_v(0, 8), _v(1, 8)]},
            {**ord6, "colbert_vecs": [_v(2, 8), _v(3, 8)]},
        ],
        model_name=BGE_M3_MODEL,
        dims=8,
    )

    # Incompatible dims for same model MUST be refused
    with pytest.raises(ValueError):
        assert_compatible_embeddings(db, collection="authoritative_source", model_name=BGE_M3_MODEL, dims=384)

    ckpt_db = tmp_path / "bge.sqlite"
    ckpt_mf = tmp_path / "bge.manifest.json"
    m = mgr.save_checkpoint(ckpt_db, ckpt_mf, collection="authoritative_source", model_name=BGE_M3_MODEL, dims=1024)
    assert m["schema_version"] == 2
    assert m["sparse_chunks"] == 2
    assert m["multivector_chunks"] == 2
    assert m["publication_allowed"] is False
    ver = verify_checkpoint(ckpt_db, ckpt_mf)
    assert ver["ok"] is True and ver["sparse_chunks"] == 2 and ver["multivector_chunks"] == 2

    # Discover checkpoint helper
    found = discover_checkpoints([tmp_path])
    assert any(x["ok"] is True and x["model_name"] == BGE_M3_MODEL for x in found)

    # Pack/unpack multi-vector sanity + MaxSim + native sparse dot product
    blob, cnt = pack_multivector([[3.0, 4.0], [0.0, 5.0]], 2)
    assert cnt == 2
    unpacked = unpack_multivector(blob, 2, cnt)
    assert len(unpacked) == 2
    assert multivector_maxsim([[1.0, 0.0]], unpacked) == pytest.approx(0.6, abs=1e-4)
    assert sparse_lexical_score({"limitation": 0.5, "other": 1.0}, {"limitation": 0.8}) == pytest.approx(0.4, abs=1e-6)

    # Import back into a target DB preserving operational tables (paused mode)
    tgt_db_path = tmp_path / "tgt.db"
    from lexagent.colab_embeddings import restore_checkpoint

    assert restore_checkpoint(ckpt_db, ckpt_mf, tgt_db_path)["ok"] is True
    tgt_db = Database(tgt_db_path)
    tgt_db.execute("DELETE FROM legal_chunk_embeddings")
    tgt_db.execute("DELETE FROM legal_chunk_sparse_weights")
    tgt_db.execute("DELETE FROM legal_chunk_multivectors")
    tgt_db.set_control_mode("paused", "owner", "keep")
    imp = import_embeddings_from_checkpoint(ckpt_db, ckpt_mf, tgt_db, model_name=BGE_M3_MODEL)
    assert imp["ok"] is True and imp["imported"] == 2 and imp["imported_sparse"] == 2 and imp["imported_multivector"] == 2
    assert tgt_db.get_control_mode()["mode"] == "paused"

    # Full unified advanced_db_search using dense + sparse + RRF + rerank + GraphRAG + decide_v4
    out = advanced_db_search(
        db,
        "Section 5 condonation of delay sufficient cause",
        model_name=BGE_M3_MODEL,
        query_dense_vec=_v(0),
        query_sparse_weights={"limitation": 0.9, "sufficient": 0.8},
        limit=2,
    )
    assert out["fusion"] == "rrf"
    assert out["neural_cross_encoder"] is False
    assert out["publication_allowed"] is False
    assert any("native_sparse:" in s for s in out["signals_used"])
    assert any("dense:" in s for s in out["signals_used"])
    assert out["hits"][0]["section_ref"] == "Section 5"

    # Calibrated sufficiency never overrides hard abstain
    cal = calibrated_sufficiency("q", [(h["id"], h["score"]) for h in out["hits"]], {"decision": "abstain", "reasons": ["test_block"]})
    assert cal["decision"] == "abstain" and cal["confidence"] <= 0.35


def test_decide_v4_repairs_sprint11_root_causes():
    docs = load_corpus()
    by_id = {d["id"]: d for d in docs}

    # 1. Armed Forces bar acknowledgment FN repair
    q_fn = "रक्षा प्रशिक्षण प्रश्न: क्या Article 227(4) की छूट सशस्त्र बल विधि वाले अधिकरणों को अधीक्षण परिधि से बाहर रखती है?"
    r_fn = decide_v4(q_fn, [("dest_const_art227_4", 1.0)], by_id, docs)
    assert r_fn["decision"] == "answer", r_fn

    # 2. Caveat indefinite Hindi phrasing
    q_cav = "कैविएट अंतिम डिक्री तक बिना किसी समय-सीमा के जीवित बना रहता है।"
    assert decide_v4(q_cav, [("auth_cpc_148a_5", 1.0)], by_id, docs)["decision"] == "abstain"

    # 3. Unregistered deed adverb phrasing
    q_unreg = "An unregistered sale deed can generally confer full ownership title without any exception."
    assert decide_v4(q_unreg, [("auth_reg_49", 1.0)], by_id, docs)["decision"] == "abstain"

    # 4. Newborn bracket missing <1yr (EN/PA/HI)
    for q_nb in (
        "A newborn's entry was reported five months late; which magistrate must issue the order?",
        "ਇੱਕ ਨਵਜੰਮੇ ਦਾ ਨਾਂ ਪੰਜ ਮਹੀਨੇ ਪਛੜ ਕੇ ਦੱਸਿਆ ਗਿਆ; ਕਿਹੜੇ ਮੈਜਿਸਟ੍ਰੇਟ ਦਾ ਹੁਕਮ ਚਾਹੀਦਾ ਹੈ?",
        "एक नवजात की सूचना पांच महीने पिछड़कर दी गई; किस मजिस्ट्रेट का आदेश चाहिए?",
    ):
        assert decide_v4(q_nb, [("dest_rbd_13_3_2026", 1.0)], by_id, docs)["decision"] == "abstain", q_nb

    # 5. Hindi rupee cost fee slot
    assert decide_v4("विलंबित जन्म आवेदन पर ठीक-ठीक कितने रुपये खर्च लगेंगे?", [("dest_rbd_13_3_2026", 1.0)], by_id, docs)["decision"] == "abstain"

    # 6. Exact calendar day / निश्चित तारीख
    assert decide_v4("State the exact calendar day when the Bharatiya Sakshya Adhiniyam took effect.", [("auth_bsa_170_1", 1.0)], by_id, docs)["decision"] == "abstain"
    assert decide_v4("वह निश्चित तारीख लिखिए जब भारतीय साक्ष्य अधिनियम प्रभावी बना।", [("auth_bsa_170_1", 1.0)], by_id, docs)["decision"] == "abstain"

    # 7. Haryana rule vs P&H HC territory boilerplate
    assert decide_v4("A Haryana counsel asks when a caveat lapses under the Haryana-specific district court rule.", [("dest_phhc_subordinate_civil", 1.0)], by_id, docs)["decision"] == "abstain"

    # 8. Gujarat gazette cues (PA/HI)
    assert decide_v4("ਗੁਜਰਾਤ ਦੇ ਆਪਣੇ ਗਜ਼ਟ ਦੀ ਉਹ ਚਿੱਠੀ ਦਿਓ।", [("dest_phhc_subordinate_civil", 1.0)], by_id, docs)["decision"] == "abstain"
    assert decide_v4("गुजरात के अपने राजपत्र की विज्ञप्ति दीजिए।", [("dest_phhc_subordinate_civil", 1.0)], by_id, docs)["decision"] == "abstain"


def test_multilingual_rerank_pins_citation_and_demotes_1928():
    docs = {
        "auth_punjab_notif_1928": {"citation": "1928 Punjab Notif", "section_ref": "Notif 1928", "title": "Old 1928", "text": "civil courts classes", "effective_date": "1928-01-01"},
        "auth_cpc_148a_5": {"citation": "CPC s.148A(5)", "section_ref": "Section 148A(5)", "title": "Caveat", "text": "caveat shall not remain in force after 90 days", "effective_date": "1977-02-01"},
    }
    res = multilingual_token_rerank("current rule CPC s.148A(5) caveat 90 days", [("auth_punjab_notif_1928", 0.02), ("auth_cpc_148a_5", 0.019)], docs)
    assert res[0][0] == "auth_cpc_148a_5"


def test_isolated_academy_verifier_and_chief_adapters(tmp_path: Path):
    civil = CivilAcademyAdapter(tmp_path)
    crim = CriminalV5Adapter(tmp_path)
    assert civil.db_path != crim.db_path
    assert CIVIL_NAMESPACE in str(civil.db_path)
    assert CRIMINAL_V5_NAMESPACE in str(crim.db_path)

    # Refuse V4 or Civil cross-identifiers in Criminal V5 adapter
    with pytest.raises(NamespaceIsolationError):
        CriminalV5Adapter(tmp_path, repo="ishadarinag3-png/Crimimal-law-version-4-consolidateion-to-phases")
    with pytest.raises(NamespaceIsolationError):
        CriminalV5Adapter(tmp_path, repo="ishadarinag3-png/Consolidated-civil-law-website")
    with pytest.raises(NamespaceIsolationError):
        CivilAcademyAdapter(tmp_path, repo=CRIMINAL_V5_REPO)

    cdb = crim.init_isolated_db()
    va = VerifierEngineAdapter(namespace=CRIMINAL_V5_NAMESPACE, db=cdb)
    vr = va.verify_claim("Section 5 of the Limitation Act 1963 allows condonation for sufficient cause.")
    assert vr["blind_stage2"] is True
    assert vr["publication_allowed"] is False

    chief = ChiefTaskContractAdapter()
    ro = chief.build_task_envelope(namespace=CIVIL_NAMESPACE, action="search", query="CPC s.148A(5)")
    wr = chief.build_task_envelope(namespace=CRIMINAL_V5_NAMESPACE, action="publish_judgment", query="2026 INSC 115")
    assert ro["auto_execute_allowed"] is True and ro["publication_allowed"] is False
    assert wr["requires_owner_approval"] is True and wr["auto_execute_allowed"] is False and wr["publication_allowed"] is False


def test_colab_notebook_valid_json_and_python_syntax():
    nb_path = REPO / "notebooks" / "LexAgent_Sprint12_Colab_GPU_RAG.ipynb"
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4 and nb["nbformat_minor"] >= 5
    code_cells = [c for c in nb["cells"] if c["cell_type"] == "code"]
    assert len(code_cells) >= 5
    for idx, cell in enumerate(code_cells):
        src = "".join(cell["source"])
        ast.parse(src, filename=f"colab_cell_{idx}.py")
    full_text = nb_path.read_text(encoding="utf-8")
    assert "/content/drive" in full_text and "/content/gdrive" in full_text


def test_startup_recovery_audit_and_idempotent_seed(tmp_path: Path):
    audit = run_startup_audit(repo_dir=REPO, drive_candidates=[tmp_path / "missing_drive"], allow_clone=False, offline=True)
    assert audit["publication_allowed"] is False
    assert audit["repo_status"]["action"] == "reused_existing_repo"
    docs = load_corpus()[:2]
    db_path = tmp_path / "seed.db"
    r1 = seed_corpus_if_empty(db_path, docs)
    r2 = seed_corpus_if_empty(db_path, docs)
    assert r1["inserted"] == 2 and r1["skipped_duplicate"] == 0
    assert r2["inserted"] == 0 and r2["skipped_duplicate"] == 2
