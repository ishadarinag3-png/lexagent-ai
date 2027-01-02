"""Sprint09 Lane A: runtime pipeline integration (eval -> production path).

Synthetic labelled fixtures only; Rs.0, deterministic proposer, no live
LLM, publication_allowed=False, Gate 0 OPEN.
"""
from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.config import load_settings
from lexagent.db import Database
from lexagent.legal_rag import HybridLegalRAG
from lexagent.runtime_pipeline import (
    LegalRuntimePipeline,
    citation_rerank_hits,
    expand_runtime_query,
    graph_route_decision,
)


def _seed(rag, key, sha, title, cite, sec, text, *, treat="unknown_incomplete", kind="statute"):
    return rag.add_document_chunks(
        canonical_key=key, sha256=sha, source_code="INDIACODE", title=title,
        doc_kind=kind, collection="authoritative_source", citation=cite,
        hierarchy_rank=100, authenticity_confirmed=True, treatment_status=treat,
        chunks=[{"chunk_type": "section", "section_ref": sec, "page_no": 1, "text": text}],
    )


def _mk(tmp_path: Path):
    db = Database(tmp_path / "s09.db")
    rag = HybridLegalRAG(db)
    _seed(rag, "bnss482", "a" * 64, "Bharatiya Nagarik Suraksha Sanhita", "BNSS s.482",
          "Section 482",
          "Section 482 Direction for grant of bail to person apprehending arrest. "
          "Anticipatory bail may be granted by the High Court or Court of Session where a "
          "person may be arrested on accusation of a non-bailable offence, considering "
          "gravity of accusation and antecedents.")
    _seed(rag, "cpc148a", "b" * 64, "Code of Civil Procedure", "CPC s.148A",
          "Section 148A",
          "Section 148A Right to lodge a caveat. Where an application is expected to be "
          "made in a suit, any person claiming a right to appear before the Court may "
          "lodge a caveat. A caveat shall not remain in force after expiry of ninety days.")
    _seed(rag, "ni138", "c" * 64, "Negotiable Instruments Act", "NI Act s.138",
          "Section 138",
          "Section 138 Dishonour of cheque for insufficiency of funds. The payee makes a "
          "demand for payment by giving a notice in writing within 30 days of receipt of "
          "information regarding dishonour of the cheque.")
    return db, rag, LegalRuntimePipeline(db, rag=rag)


def test_dictionary_transliteration_expansion_in_runtime_search(tmp_path):
    _, _, pipe = _mk(tmp_path)
    exp = expand_runtime_query("ਅਗਾਊਂ ਜ਼ਮਾਨਤ")
    assert exp["applied"] and "anticipatory bail" in exp["expanded"]
    res = pipe.search("ਅਗਾਊਂ ਜ਼ਮਾਨਤ", limit=5)
    assert res["hits"] and res["hits"][0]["citation"] == "BNSS s.482"
    assert res["expansion"]["applied"] is True
    assert res["publication_allowed"] is False


def test_citation_rerank_pins_exact_and_demotes_overruled():
    hits = [
        {"id": "h1", "citation": "2024 INSC 100", "section_ref": "", "scores": {}},
        {"id": "h2", "citation": "2025 INSC 200", "section_ref": "", "scores": {}},
        {"id": "h3", "citation": "CPC s.148A", "section_ref": "", "scores": {}},
    ]
    out = citation_rerank_hits([dict(h, scores={}) for h in hits],
                               "What did 2025 INSC 200 hold?", ["2024 INSC 100"])
    assert out[0]["id"] == "h2"
    assert out[0]["scores"]["citation_rerank"] == "pinned_exact_citation"
    assert out[-1]["id"] == "h1"
    assert out[-1]["scores"]["citation_rerank"] == "demoted_superseded_or_overruled"


def test_citation_rerank_applied_in_search(tmp_path):
    db, rag, pipe = _mk(tmp_path)
    _seed(rag, "oldcase", "d" * 64, "Old Bail Case", "2024 INSC 100", "Para 1",
          "Anticipatory bail principles for a person apprehending arrest were stated.",
          treat="overruled", kind="judgment")
    rag.record_citation_edge("2025 INSC 200", "2024 INSC 100", "overrules")
    res = pipe.search("anticipatory bail apprehending arrest principles", limit=5)
    old = [h for h in res["hits"] if h["citation"] == "2024 INSC 100"]
    assert old and old[0]["scores"]["citation_rerank"] == "demoted_superseded_or_overruled"


def test_selective_graph_routing():
    assert graph_route_decision("Section 138 notice within 30 days.")["use_graph"] is False
    r = graph_route_decision("Was 2024 INSC 100 overruled after the amendment?")
    assert r["use_graph"] and {"amendment", "treatment"} <= set(r["reasons"])
    assert "temporal" in graph_route_decision("Section 302 IPC governs murder.")["reasons"]
    assert "conflict" in graph_route_decision("Conflicting views of two benches on bail.")["reasons"]
    assert "multi_hop" in graph_route_decision(
        "Read Section 482 together with Section 483 for bail.")["reasons"]


def test_graph_consulted_only_when_routed_in_verify(tmp_path):
    _, _, pipe = _mk(tmp_path)
    plain = pipe.verify_claim(
        "Section 138 of the Negotiable Instruments Act provides that the payee makes a "
        "demand for payment by giving a notice in writing within 30 days of receipt of "
        "information regarding dishonour of the cheque.")
    assert plain["status"] == "verified_primary_source"
    assert plain["stage2"]["graph_evidence"]["consulted"] is False
    assert plain["draft_correction"] is None
    routed = pipe.verify_claim("Section 302 IPC governs punishment for murder in India today.")
    assert routed["stage2"]["graph_evidence"]["consulted"] is True
    assert routed["status"] == "outdated_law_flagged"


def test_fp_safeguard_search_sufficiency_and_verify_downgrade(tmp_path):
    _, _, pipe = _mk(tmp_path)
    res = pipe.search("exact court fee amount payable for caveat in Punjab", limit=5)
    assert res["sufficiency"]["decision"] == "abstain"
    assert any("fee_amount" in r for r in res["sufficiency"]["reasons"])
    # Unsupported numeric premise: evidence says 30 days, claim asserts 180.
    bad = pipe.verify_claim(
        "Section 138 of the Negotiable Instruments Act provides that the payee makes a "
        "demand for payment by giving a notice in writing within 180 days of receipt of "
        "information regarding dishonour of the cheque.")
    assert bad["status"] != "verified_primary_source"
    assert bad["stage2"]["fp_safeguards"]["decision"] == "abstain"


def test_e5_dense_fail_closed_broken_embedder(tmp_path):
    class BrokenE5:
        model_name = "intfloat/multilingual-e5-small"
        dims = 384
        neural_transformer = True

        def embed(self, text):
            raise RuntimeError("model unavailable offline")

    db = Database(tmp_path / "broken.db")
    rag = HybridLegalRAG(db, embedder=BrokenE5())
    _seed(rag, "ni138", "c" * 64, "Negotiable Instruments Act", "NI Act s.138",
          "Section 138",
          "Section 138 Dishonour of cheque. The payee gives notice in writing within "
          "30 days of receipt of information regarding dishonour of the cheque.")
    hits = rag.search("cheque dishonour notice 30 days", limit=5)
    assert hits and hits[0]["citation"] == "NI Act s.138"  # sparse still serves
    assert hits[0]["embedding_status"] == "dense_unavailable_fail_closed"
    assert hits[0]["scores"]["dense_vector"] == 0.0
    # Invalid embedder contract falls back to labelled subword, never neural.
    rag2 = HybridLegalRAG(db, embedder=object())
    assert rag2.embedder.neural_transformer is False
    assert rag2.embedder_status == "invalid_embedder_fallback_subword"


def test_process_text_extraction_to_review_queue_and_audit(tmp_path):
    db, _, pipe = _mk(tmp_path)
    out = pipe.process_text(
        "Section 302 IPC governs punishment for murder. "
        "Section 438 CrPC anticipatory bail applies to a person apprehending arrest.",
        repo="synthetic", file_path="ch.md", chapter_id="ch1")
    assert out["claims_extracted"] >= 2
    assert out["corrections_drafted"] >= 1
    assert out["publication_allowed"] is False
    queue = db.query_all(
        "SELECT * FROM legal_corrections WHERE review_outcome='pending_owner_review'")
    assert queue
    audits = db.query_all("SELECT * FROM legal_runtime_audit WHERE kind='verify'")
    assert len(audits) == out["claims_extracted"]
    assert all(a["publication_allowed"] == 0 for a in audits)


def test_fastapi_e2e_search_verify_correction_audit(tmp_path, monkeypatch):
    monkeypatch.setenv("LEXAGENT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LEXAGENT_OWNER_TOKEN", "sprint09-owner-token-1234567890")
    monkeypatch.setenv("LEXAGENT_ALLOW_PREVIEW", "false")
    monkeypatch.setenv("LEXAGENT_FREE_TIER_ONLY", "true")
    monkeypatch.delenv("LEXAGENT_STATE_FIRESTORE_PROJECT_ID", raising=False)
    app = create_app(load_settings(tmp_path / "data"))
    client = TestClient(app)
    hdr = {"Authorization": "Bearer sprint09-owner-token-1234567890"}
    rag = HybridLegalRAG(app.state.rt["db"])
    _seed(rag, "bnss482", "a" * 64, "Bharatiya Nagarik Suraksha Sanhita", "BNSS s.482",
          "Section 482",
          "Section 482 Direction for grant of bail to person apprehending arrest. "
          "Anticipatory bail may be granted by the High Court or Court of Session.")

    sr = client.post("/api/legal-engine/search", headers=hdr,
                     json={"query": "ਅਗਾਊਂ ਜ਼ਮਾਨਤ", "limit": 5})
    assert sr.status_code == 200
    body = sr.json()
    assert body["hits"][0]["citation"] == "BNSS s.482"
    assert body["sufficiency"]["decision"] in {"answer", "abstain"}
    assert body["graph_route"]["use_graph"] is False
    assert body["publication_allowed"] is False and body["audit_id"]

    vr = client.post("/api/legal-engine/claims/verify", headers=hdr,
                     json={"claim_text": "Section 302 IPC governs punishment for murder in India today."})
    assert vr.status_code == 200
    v = vr.json()
    assert v["status"] == "outdated_law_flagged"
    assert v["inference_type"] == "deterministic_only"  # no live LLM default
    assert v["draft_correction"]["review_outcome"] == "pending_owner_review"
    assert v["handoff_message_ids"] and v["audit_id"]
    assert v["publication_allowed"] is False

    cr = client.get("/api/legal-engine/corrections", headers=hdr)
    assert cr.status_code == 200
    assert any(c["id"] == v["draft_correction"]["id"] for c in cr.json()["corrections"])
    rows = app.state.rt["db"].query_all(
        "SELECT kind, decision FROM legal_runtime_audit ORDER BY created_at")
    assert {r["kind"] for r in rows} == {"search", "verify"}
    st = client.get("/api/legal-engine/ai-status", headers=hdr).json()
    assert st["verify_live_llm_default"] is False
    assert st["runtime_pipeline"] == "sprint09_deterministic_default"
