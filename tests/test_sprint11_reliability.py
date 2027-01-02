"""Sprint 11 deterministic unit & integration tests (₹0, offline, zero live API calls)."""

from __future__ import annotations

import hashlib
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
from lexagent.graph_sprint08 import retrieval_pairs08
from lexagent.graph_sprint11 import (
    build_adjacency,
    expand_graph_multihop,
    multihop_evidence_pack,
    traverse_multihop,
)
from lexagent.legal_rag import HybridLegalRAG
from lexagent.reliability_sprint09 import load_corpus
from lexagent.reliability_sprint11 import citation_problems_v3, decide_v3
from lexagent.runtime_pipeline import LegalRuntimePipeline, expand_runtime_query, safeguard_decision

REPO = Path(__file__).resolve().parent.parent


def test_frozen_sprint10_module_hash_unchanged():
    m10 = json.loads((REPO / "data/sprint10_challenge/manifest.json").read_text(encoding="utf-8"))
    actual = hashlib.sha256((REPO / "lexagent/reliability_sprint10.py").read_bytes()).hexdigest()
    assert actual == m10["safeguard_module_sha256"]


def test_native_citations_order_boundary_and_rule_15c_fix():
    docs = load_corpus()
    # Order word boundary: prose 'order it' / 'order is' MUST NOT parse as Order I.
    assert citation_problems_v3("A tribunal order is published; who may order it?", docs) == []
    # Punjabi exclusion marker 'ਤੋਂ ਇਲਾਵਾ' properly exempts Order XXI.
    assert citation_problems_v3("Order XXI ਅਰਜ਼ੀ ਤੋਂ ਇਲਾਵਾ ਇੱਕ ਅਰਜ਼ੀ ਦੇਰੀ ਨਾਲ ਹੈ।", docs) == []
    # Sprint 10 post-freeze flaw repaired: fabricated sub-rule 15C NEVER exempted via Order VI prefix.
    p15c = citation_problems_v3("Under CPC s.26(2), quote Order VI Rule 15C.", docs)
    assert any("15c" in p for p in p15c)
    # Legitimate cross-reference Order VI Rule 15A grounded by CPC s.26(2) passes.
    assert citation_problems_v3("Under CPC s.26(2), what reference does it make to Order VI Rule 15A?", docs) == []
    # Native-script Gurmukhi and Devanagari ungrounded section 16 caught.
    assert any("16" in p for p in citation_problems_v3("Commercial Courts ਅਨੁਸੂਚੀ ਵਿੱਚ 'ਧਾਰਾ 16 ਵੇਖੋ' ਲਿਖਿਆ ਹੈ।", docs))
    assert any("16" in p for p in citation_problems_v3("Commercial Courts अनुसूची में 'धारा 16 देखिए' लिखा है।", docs))
    # Parenthesised reporter citation caught directly in v3.
    assert any("reporter_citation" in p for p in citation_problems_v3("Summarize (2098) 9 SCC 412.", docs))


def test_contradiction_temporal_and_jurisdiction_guards():
    docs = load_corpus()
    by_id = {d["id"]: d for d in docs}

    def rank(*ids: str):
        return [(i, 0.95 - 0.05 * idx) for idx, i in enumerate(ids)]

    # Art. 141 subset-only binding contradiction.
    d141 = decide_v3(
        "Supreme Court declared law binds district courts only and leaves High Courts free.",
        rank("dest_const_art141", "auth_const_art14"), by_id, docs,
    )
    assert d141["decision"] == "abstain"

    # Cross-statute amendment year: 2023 appears in rank #2 (RBD) but NOT rank #1 (caveat).
    dyr = decide_v3(
        "A WhatsApp forward claims a 2023 amendment stretched caveats to six months.",
        rank("auth_cpc_148a_5", "dest_rbd_13_3_2026"), by_id, docs,
    )
    assert dyr["decision"] == "abstain"
    assert any("amendment_year_absent_top1:2023" in r for r in dyr["reasons"])

    # Gujarat-specific rule must abstain (absent from top-3 evidence).
    dgj = decide_v3(
        "A Gujarat clerk asks for Gujarat's local notification listing Subordinate Judge territorial limits.",
        rank("auth_punjab_notif_1928", "dest_phhc_subordinate_civil"), by_id, docs,
    )
    assert dgj["decision"] == "abstain"
    assert any("wrong_jurisdiction:gujarat" in r for r in dgj["reasons"])

    # Haryana caveat rule abstains whenever dest_phhc_subordinate_civil is NOT in top-3.
    dhy_no_phhc = decide_v3(
        "A Haryana counsel asks when a caveat lapses under the Haryana-specific district court rule.",
        rank("auth_cpc_148a_5", "auth_cpc_148a_1"), by_id, docs,
    )
    assert dhy_no_phhc["decision"] == "abstain"
    assert any("wrong_jurisdiction:haryana" in r for r in dhy_no_phhc["reasons"])

    # Chandigarh adopts Punjab laws -> allowed.
    dch = decide_v3(
        "Which state's enactments does the Union Territory of Chandigarh generally adopt?",
        rank("dest_phhc_subordinate_civil"), by_id, docs,
    )
    assert dch["decision"] == "answer"

    # Delay < 1 year missing bracket vs > 2 year DM tier mismatch.
    d4m = decide_v3(
        "A birth was reported four months late; which magistrate must order registration?",
        rank("dest_rbd_13_3_2026", "dest_rbd_13_3a_2026"), by_id, docs,
    )
    assert d4m["decision"] == "abstain"
    d3y = decide_v3(
        "Three years after a village birth, staff sent the family to the District Magistrate; was that referral proper?",
        rank("dest_rbd_13_3a_2026", "dest_rbd_13_3_2026"), by_id, docs,
    )
    assert d3y["decision"] == "abstain"


def test_multihop_graphrag_cycle_safe_no_treatment_and_selective():
    pairs = retrieval_pairs08(include_candidate=False)
    # Inject synthetic treatment edge to prove disallowed families are always excluded.
    fake_pairs = list(pairs) + [
        {"edge_id": "FAKE-T", "family": "treatment", "status": "verified", "from_doc": "auth_reg_49", "to_doc": "auth_bsa_170_1"}
    ]
    adj = build_adjacency(fake_pairs)
    assert all(p["family"] != "treatment" for nbrs in adj.values() for _, p in nbrs)

    trav = traverse_multihop(["auth_reg_49"], fake_pairs, max_hops=2)
    assert trav["treatment_edges_used"] == 0
    assert trav["publication_allowed"] is False
    assert trav["cycles_skipped"] > 0
    assert any(r["hops"] == 2 for r in trav["reached"]) or len(trav["reached"]) >= 1

    # Selective mode leaves plain single-section query untouched.
    ranked = [("auth_cpc_148a_5", 0.9), ("auth_reg_49", 0.8)]
    assert expand_graph_multihop(ranked, "What does CPC s.148A(5) state?", pairs, selective=True) == ranked
    # Relational query triggers expansion cleanly.
    pack = multihop_evidence_pack("Read with Commercial Courts Schedule CPC section 26(2)", ["auth_comm_sched_1"])
    assert pack["treatment_edges_used"] == 0
    assert pack["publication_allowed"] is False


def test_runtime_pipeline_integrates_sprint11_layers(tmp_path: Path):
    exp = expand_runtime_query("ਅਧੀਨ ਅਦਾਲਤਾਂ ਅਤੇ ਸ਼ਪਥ ਪੱਤਰ")
    assert "sprint11_legal_triples" in exp["components"]
    assert "subordinate court" in exp["expanded"].lower()

    hits = [
        {"id": "auth_cpc_148a_5", "doc_id": "auth_cpc_148a_5", "citation": "CPC s.148A(5)", "section_ref": "CPC s.148A(5)",
         "text": "such caveat shall not remain in force after the expiry of ninety days.", "scores": {"hybrid": 0.9}},
    ]
    sd = safeguard_decision("A Haryana counsel asks when a caveat lapses under the Haryana-specific rule.", hits)
    assert sd["decision"] == "abstain"
    assert "sprint11_v3" in sd["safeguard_layers"]
    assert sd["publication_allowed"] is False

    db = Database(tmp_path / "rt11.db")
    pipe = LegalRuntimePipeline(db)
    pipe.rag.add_document_chunks(
        canonical_key="statute:s11:test",
        sha256="b" * 64,
        source_code="indiacode",
        title="Commercial Courts Test",
        doc_kind="statute",
        collection="authoritative_source",
        chunks=[{"chunk_type": "section", "section_ref": "Schedule para 1", "text": "Read with CPC section 26(2) affidavit verification"}],
    )
    out = pipe.search("Read together with Schedule amendment to CPC section 26(2)")
    assert out["publication_allowed"] is False
    assert out["graph_route"]["use_graph"] is True
    assert out["graph_evidence"]["multihop"]["treatment_edges_used"] == 0


def test_colab_drive_checkpoint_resume_tamper_and_rag_import(tmp_path: Path):
    assert format_for_model("  appeal  ", E5_LARGE_MODEL, is_query=True) == "query: appeal"
    u = normalize_and_validate_vector([3.0, 4.0], 2)
    assert math.isclose(u[0], 0.6, rel_tol=1e-6)
    with pytest.raises(ValueError):
        normalize_and_validate_vector([float("nan"), 1.0], 2)

    src_db = Database(tmp_path / "src.db")
    rag = HybridLegalRAG(src_db)
    rag.add_document_chunks(
        canonical_key="statute:s11:ckpt",
        sha256="c" * 64,
        source_code="indiacode",
        title="Limitation Test",
        doc_kind="statute",
        collection="authoritative_source",
        chunks=[{"chunk_type": "section", "section_ref": f"S.{i}", "text": f"Provision {i} limitation"} for i in range(4)],
    )
    mgr = ColabEmbeddingCheckpointManager(src_db)
    b1 = mgr.pending_chunks(model_name=E5_LARGE_MODEL, limit=2)
    assert len(b1) == 2

    def fvec(seed: int):
        v = [0.0] * 1024
        v[seed] = 1.0
        return v

    mgr.write_batch([{**r, "vector": fvec(i)} for i, r in enumerate(b1)], model_name=E5_LARGE_MODEL, dims=1024)
    ckpt_db = tmp_path / "drive" / "e5l.sqlite"
    ckpt_mf = tmp_path / "drive" / "e5l.manifest.json"
    m1 = mgr.save_checkpoint(ckpt_db, ckpt_mf, model_name=E5_LARGE_MODEL, dims=1024)
    assert m1["embedded_chunks"] == 2 and m1["pending_chunks"] == 2 and m1["publication_allowed"] is False

    rec_path = tmp_path / "resume.db"
    assert restore_checkpoint(ckpt_db, ckpt_mf, rec_path)["ok"] is True
    mgr2 = ColabEmbeddingCheckpointManager(Database(rec_path))
    b2 = mgr2.pending_chunks(model_name=E5_LARGE_MODEL)
    assert len(b2) == 2
    mgr2.write_batch([{**r, "vector": fvec(i + 10)} for i, r in enumerate(b2)], model_name=E5_LARGE_MODEL, dims=1024)
    m2 = mgr2.save_checkpoint(ckpt_db, ckpt_mf, model_name=E5_LARGE_MODEL, dims=1024)
    assert m2["completed"] is True and verify_checkpoint(ckpt_db, ckpt_mf)["ok"] is True

    # Corrupt backup rejected; live target preserved.
    corrupt = tmp_path / "drive" / "bad.sqlite"
    corrupt.write_bytes(ckpt_db.read_bytes() + b"BAD")
    keep = tmp_path / "keep.db"
    keep.write_bytes(b"KEEP")
    assert restore_checkpoint(corrupt, ckpt_mf, keep)["ok"] is False
    assert keep.read_bytes() == b"KEEP"

    # Import into target preserving paused operational control mode.
    tgt_db = Database(tmp_path / "tgt.db")
    assert restore_checkpoint(ckpt_db, ckpt_mf, tgt_db.path)["ok"] is True
    tgt_db.execute("DELETE FROM legal_chunk_embeddings")
    tgt_db.set_control_mode("paused", "owner", "preserve")
    imp = import_embeddings_from_checkpoint(ckpt_db, ckpt_mf, tgt_db, model_name=E5_LARGE_MODEL)
    assert imp["ok"] is True and imp["imported"] == 4 and tgt_db.get_control_mode()["mode"] == "paused"
