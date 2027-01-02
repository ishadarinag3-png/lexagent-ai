"""Sprint08 Lane C tests: destination docs, graph integrity, delta.

Stdlib-only: importing lexagent.graph_sprint08 must not load the
embedding stack (dense import is lazy inside the measurement path).
No test tunes on eval.
"""
import hashlib
import json
from pathlib import Path

from lexagent.graph_sprint08 import (
    diagnose, load_corpus_vnext, load_destination_docs, load_graph08,
    retrieval_pairs08, validate_integrity,
)
from lexagent.graph_sprint07 import expand_graph

REPO = Path(__file__).resolve().parent.parent
DATA08 = REPO / "data" / "graph_sprint08"


def test_counts_before_after():
    counts = load_graph08()["counts"]
    assert counts["before_sprint07"]["total_edges"] == 40
    assert counts["before_sprint07"]["verified"] == 21
    assert counts["new_sprint08"] == {"total": 2, "verified": 2,
                                      "candidate": 0}
    after = counts["after"]
    assert after["total_edges"] == 42
    assert after["verified"] == 23
    assert after["candidate"] == 19
    assert after["treatment_verified"] == 0
    assert after["verified_pairs"] == 13  # Sprint07: 6
    assert after["verified_edges_with_pair"] == 12  # of 23 verified
    assert after["verified_endpoint_docs"] == 15  # of 32 v-next docs
    assert after["corpus_docs_vnext"] == 32
    assert after["destination_docs_added"] == 10


def test_destination_docs_provenance_and_hashes():
    docs = load_destination_docs()
    assert len(docs) == 10
    assert len({d["id"] for d in docs}) == 10
    for doc in docs:
        assert doc["publication_allowed"] is False
        assert doc["level_a_claim"] is False
        assert doc["gate0_status"] == "OPEN"
        assert doc["url"].startswith("https://")
        assert doc["retrieval_date"] == "2027-01-02"
        assert hashlib.sha256(
            doc["text"].encode("utf-8")).hexdigest() == doc["text_sha256"]
        assert doc["needed_by_edges"]
        assert doc["terms_position"]
    # Byte hash claimed only for the fetched Constitution PDF.
    byte_hashed = [d for d in docs if d["source_byte_sha256"]]
    assert {d["id"] for d in byte_hashed} == {
        "dest_const_art141", "dest_const_art227_1",
        "dest_const_art227_4"}
    # e-Gazette docs: byte fetch blocked, no byte hash invented.
    for doc in docs:
        if doc["source_id"] == "S08-EGAZETTE-RBD12-2026":
            assert doc["source_byte_sha256"] is None
            assert "exit 52" in doc["capture_method"]


def test_cpc_destination_exact_register_substring_no_indiacode_fetch():
    register = json.loads(
        (REPO / "data/gate0/source_register.json").read_text(
            encoding="utf-8"))
    reg10 = [d for d in register["documents"]
             if d["source_id"] == "G0-DOC-010"][0]
    assert hashlib.sha256(
        reg10["excerpt"].encode("utf-8")).hexdigest() == reg10["sha256"]
    for doc in load_destination_docs():
        if doc["source_id"] == "G0-DOC-010":
            assert doc["text"] in reg10["excerpt"]
            assert "NOT fetched" in doc["capture_method"]


def test_corpus_vnext_frozen_plus_destination():
    corpus = load_corpus_vnext()  # asserts frozen Sprint06 hashes
    assert len(corpus) == 32
    manifest = json.loads(
        (DATA08 / "corpus_manifest_vnext.json").read_text(
            encoding="utf-8"))
    assert manifest["corpus_docs_vnext"] == 32
    assert manifest["publication_allowed"] is False
    assert manifest["gate0_status"] == "OPEN"
    dest_text = (DATA08 / "destination_corpus.jsonl").read_text(
        encoding="utf-8")
    assert hashlib.sha256(dest_text.encode("utf-8")).hexdigest() == \
        manifest["destination_corpus_sha256"]


def test_no_treatment_from_citation():
    graph = load_graph08()
    assert graph["counts"]["after"]["treatment_verified"] == 0
    for edge in graph["new_edges_sprint08"]:
        assert edge["relation_family"] == "structural"
        assert edge["relation"] == "same_section_sibling" or \
            edge["relation"] == "same_article_sibling"
    for pair in graph["retrieval_doc_pairs"]:
        assert pair["family"] != "treatment"
    # Relation families stay distinct in verified pairs.
    families = {p["family"] for p in retrieval_pairs08()}
    assert families == {"citation", "structural", "amendment",
                        "hierarchy"}
    assert "treatment" in graph["treatment_rule"].lower()


def test_pairs_endpoints_and_candidate_discipline():
    corpus_ids = {d["id"] for d in load_corpus_vnext()}
    verified = retrieval_pairs08()
    all_pairs = retrieval_pairs08(include_candidate=True)
    assert len(verified) == 13
    assert len(all_pairs) == 20
    assert all(p["status"] == "verified" for p in verified)
    for pair in all_pairs:
        assert pair["from_doc"] in corpus_ids
        assert pair["to_doc"] in corpus_ids
        assert pair["from_doc"] != pair["to_doc"]
    # Weak Punjab mapping is candidate-only, never verified.
    punjab = [p for p in all_pairs if p["edge_id"] == "G0-GRAPH-012"]
    assert punjab and punjab[0]["status"] == "candidate"


def test_blocked_destinations_recorded_not_fabricated():
    graph = load_graph08()
    blocked = {b["destination"]: b
               for b in graph["destination_documents_blocked"]}
    assert len(blocked) == 8
    dest_ids = {d["id"] for d in load_destination_docs()}
    # Blocked provisions have no destination doc claiming their text.
    assert not any("65b" in i or "bnss" in i or "specific_relief" in i
                   for i in dest_ids)
    for entry in blocked.values():
        assert entry["reason"]
        assert entry["needed_by_edges"]


def test_validate_and_diagnose():
    integrity = validate_integrity()
    assert integrity["destination_docs"] == 10
    assert integrity["treatment_edges"] == 0
    diag = diagnose()
    assert diag["publication_allowed"] is False
    assert diag["gate0_status"] == "OPEN"
    assert diag["level_a_count"] == 0
    assert len(diag["destination_obtained"]) == 10
    assert len(diag["destination_blocked"]) == 8


def test_expand_graph_destination_pair_arithmetic():
    pairs = [p for p in retrieval_pairs08()
             if p["edge_id"] == "G0-GRAPH-041"]
    ranked = [("dest_rbd_13_3_2026", 9.0), ("x", 8.0),
              ("dest_rbd_13_3a_2026", 1.0)]
    out = expand_graph(ranked, "linked provision please", pairs)
    assert [c for c, _ in out][1] == "dest_rbd_13_3a_2026"
    # Citation-family neighbour alone never demotes (no treatment):
    citation = [{"from_doc": "a", "to_doc": "b", "family": "citation",
                 "status": "verified"}]
    out = expand_graph([("a", 9.0), ("b", 8.0)], "plain", citation)
    assert out[0][0] == "a" and len(out) == 2
