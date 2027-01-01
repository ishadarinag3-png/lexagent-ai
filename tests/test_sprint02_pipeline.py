"""Sprint 02: GraphRAG wired into the actual verification pipeline.

All fixtures synthetic and labelled; publication_allowed stays False.
Neural embedder tests assert fail-closed behaviour only — genuine neural
inference evidence (MiniLM-L12-v2, 2027-01-01) is in the Sprint 02 report,
not re-downloaded in CI.
"""
from __future__ import annotations

from pathlib import Path

from lexagent.db import Database
from lexagent.legal_embeddings import (
    NEURAL_LOCAL_MODEL,
    SubwordDenseEmbedder,
    fastembed_available,
    get_best_local_embedder,
)
from lexagent.legal_graph import LegalGraph
from lexagent.legal_rag import HybridLegalRAG, ensure_legal_engine_schema
from lexagent.legal_verifier import IndependentLegalVerifier


def _mk(tmp_path: Path):
    db = Database(tmp_path / "sprint02.db")
    ensure_legal_engine_schema(db)
    return db, HybridLegalRAG(db)


def test_graph_evidence_in_pipeline_flags_verified_overruled(tmp_path):
    db, rag = _mk(tmp_path)
    graph = LegalGraph(db, rag)
    graph.add_edge(
        "2099 INSC 9002", "2099 INSC 9001", "overrules",
        classification="verified",
        evidence_text="Synthetic fixture: 2099 INSC 9001 is overruled.",
        provenance="synthetic_fixture", from_type="judgment", to_type="judgment",
    )
    verifier = IndependentLegalVerifier(rag, db, graph=graph)
    res = verifier.verify_claim(
        "Synthetic claim relying on 2099 INSC 9001 for bail principles."
    )
    ge = res["stage2"]["graph_evidence"]
    assert ge["enabled"] is True and ge["publication_allowed"] is False
    treatments = {t["ref"]: t["status"] for t in ge["treatments"]}
    assert treatments["2099 INSC 9001"] == "overruled"
    assert any(
        c.get("source") == "legal_graph_verified_edges"
        for c in res["stage2"]["contrary_authority"]
    )
    assert res["status"] != "verified_primary_source"


def test_empty_graph_abstains_never_good_law(tmp_path):
    db, rag = _mk(tmp_path)
    verifier = IndependentLegalVerifier(rag, db)
    res = verifier.verify_claim("Section 148A CPC caveat claim with no corpus.")
    ge = res["stage2"]["graph_evidence"]
    assert ge["enabled"] is True
    assert all(t["status"] == "unknown_incomplete" for t in ge["treatments"])
    assert res["status"].startswith("abstained")


def test_graph_can_be_disabled_explicitly(tmp_path):
    db, rag = _mk(tmp_path)
    verifier = IndependentLegalVerifier(rag, db, use_graph=False)
    res = verifier.verify_claim("Article 21 of the Constitution protects liberty.")
    assert res["stage2"]["graph_evidence"]["enabled"] is False


def test_neural_embedder_fail_closed_when_absent():
    assert NEURAL_LOCAL_MODEL.endswith("paraphrase-multilingual-MiniLM-L12-v2")
    emb = get_best_local_embedder(prefer_neural=True)
    if not fastembed_available():
        assert isinstance(emb, SubwordDenseEmbedder)
        assert emb.neural_transformer is False
    else:  # pragma: no cover - only where optional extra installed
        assert emb.neural_transformer is True
