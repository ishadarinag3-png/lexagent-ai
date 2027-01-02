"""GRAPH-VAL-001: warn-only graph validation, 1 seeded violation/rule."""
import copy

from lexagent.graph_sprint07 import expand_graph
from lexagent.graph_validation import census, load_existing_graph, validate_graph


def clean_edge(**over):
    edge = {
        "edge_id": "T-001", "from": "Act A s.1", "to": "Act B s.2",
        "relation": "cross_reference", "relation_family": "citation",
        "status": "verified", "anchor": "s.1 text", "provenance": "official",
        "source_id": "G0-DOC-001", "evidence_url": "https://example.gov.in/x",
        "publication_allowed": False, "level_a_claim": False,
    }
    edge.update(over)
    return edge


def rules(report):
    return [v["rule"] for v in report["violations"]]


def test_clean_fixture_zero_false_positives():
    pair = {"edge_id": "T-001", "family": "citation", "status": "verified",
            "from_doc": "doc_a", "to_doc": "doc_b"}
    report = validate_graph([clean_edge()], [pair], ["doc_a", "doc_b"])
    assert report["violations"] == [] and report["warnings"] == []


def test_seeded_one_violation_per_rule():
    cases = [
        ("GV01", [clean_edge(**{"from": ""})], [], None),
        ("GV02", [clean_edge(relation_family="bogus")], [], None),
        ("GV03", [clean_edge(status="trusted")], [], None),
        ("GV04", [clean_edge(**{"to": "Act A s.1"})], [], None),
        ("GV05", [clean_edge(), clean_edge(**{"from": "X", "to": "Y"})],
         [], None),
        ("GV06", [clean_edge(), clean_edge(edge_id="T-002")], [], None),
        ("GV07", [clean_edge(relation="overrules",
                             relation_family="treatment")], [], None),
        ("GV08", [clean_edge(anchor="")], [], None),
        ("GV09", [clean_edge(publication_allowed=True)], [], None),
        ("GV10", [clean_edge(evidence_url="http://example.gov.in/x")],
         [], None),
        ("GV11", [clean_edge()],
         [{"edge_id": "T-404", "family": "citation", "status": "verified",
           "from_doc": "doc_a", "to_doc": "doc_b"}], ["doc_a", "doc_b"]),
        ("GV12", [clean_edge(status="candidate")],
         [{"edge_id": "T-001", "family": "citation", "status": "verified",
           "from_doc": "doc_a", "to_doc": "doc_b"}], ["doc_a", "doc_b"]),
        ("GV13", [clean_edge()],
         [{"edge_id": "T-001", "family": "citation", "status": "verified",
           "from_doc": "doc_a", "to_doc": "doc_missing"}], ["doc_a", "doc_b"]),
        ("GV14", [clean_edge(status="candidate")],
         [{"edge_id": "T-001", "family": "citation", "status": "Verified",
           "from_doc": "doc_a", "to_doc": "doc_b"}], ["doc_a", "doc_b"]),
    ]
    for expected, edges, pairs, docs in cases:
        report = validate_graph(edges, pairs, docs)
        assert rules(report) == [expected], (expected, report["violations"])


def test_missing_pair_edge_id_reports_not_crashes():
    pairs = [{"family": "citation", "status": "verified",
              "from_doc": "doc_a", "to_doc": "doc_b"},
             {"edge_id": "T-001", "family": "citation", "status": "verified",
              "from_doc": "doc_a", "to_doc": "doc_b"}]
    report = validate_graph([clean_edge()], pairs, ["doc_a", "doc_b"])
    assert rules(report) == ["GV11"]


def test_pair_downgrade_is_warning_not_violation():
    pair = {"edge_id": "T-001", "family": "citation", "status": "candidate",
            "from_doc": "doc_a", "to_doc": "doc_b"}
    report = validate_graph([clean_edge()], [pair], ["doc_a", "doc_b"])
    assert report["violations"] == []
    assert [w["rule"] for w in report["warnings"]] == ["GW02"]


def test_existing_graph_census():
    report = census()
    c = report["census"]
    assert c["total_edges"] == 42
    assert c["edges_by_status"] == {"candidate": 19, "verified": 23}
    assert c["treatment_edges"] == 0
    assert c["pairs_total"] == 20
    assert c["pairs_by_status"] == {"candidate": 7, "verified": 13}
    assert report["violations"] == [], report["violations"]
    # Honest warnings on the real graph, none hidden.
    assert report["warnings_by_rule"] == {"GW01": 10, "GW02": 1, "GW03": 1}
    assert report["publication_allowed"] is False
    assert report["gate0_status"] == "OPEN" and report["level_a_count"] == 0


def test_warn_mode_traversal_diff_empty_and_no_mutation():
    edges, pairs, doc_ids = load_existing_graph()
    edges_before, pairs_before = copy.deepcopy(edges), copy.deepcopy(pairs)
    verified_pairs = [p for p in pairs if p["status"] == "verified"]
    ranked = [(doc_ids[i], 1.0 - 0.01 * i) for i in range(12)]
    before = expand_graph(ranked, "linked provision", verified_pairs)
    validate_graph(edges, pairs, doc_ids)
    after = expand_graph(ranked, "linked provision", verified_pairs)
    assert before == after
    assert edges == edges_before and pairs == pairs_before


# --- GRAPH-VAL-002: source_id register cross-check (warn-only) ---
from lexagent.graph_validation import load_register_docs, source_cross_check


def _doc(sid="G0-DOC-001", authenticity="official-primary", **over):
    doc = {"source_id": sid, "authenticity_status": authenticity,
           "counsel_review_status": "pending",
           "gate0_status": "open_blocked_pending_counsel",
           "url": "https://example.gov.in/x", "excerpt": "verbatim excerpt"}
    doc.update(over)
    return doc


def test_cross_check_clean_resolved_no_warnings():
    report = source_cross_check([clean_edge(source_id="G0-DOC-001")], [_doc()])
    assert report["by_resolution"] == {"resolved_register": 1}
    assert report["warnings"] == []
    assert report["rows"][0]["evidence_url_class"] == \
        "present_matches_register_url"


def test_cross_check_unresolved_and_missing_flagged_with_reason():
    edges = [clean_edge(source_id="S08-EXAMPLE"),
             clean_edge(edge_id="T-002", source_id="")]
    report = source_cross_check(edges, [_doc()])
    assert report["by_resolution"] == {
        "missing_source_id": 1, "unresolved_non_register_id": 1}
    assert [w["rule"] for w in report["warnings"]] == ["GW04", "GW04"]
    assert all(r["reason"] for r in report["rows"])


def test_cross_check_verified_on_pending_register_is_gw05_not_demoted():
    edge = clean_edge(source_id="G0-DOC-001")
    report = source_cross_check([edge], [_doc(authenticity="pending")])
    assert [w["rule"] for w in report["warnings"]] == ["GW05"]
    assert edge["status"] == "verified"  # warn-only: no status change


def test_cross_check_gw01_classification():
    backed = clean_edge(source_id="G0-DOC-001", evidence_url="")
    gap = clean_edge(edge_id="T-002", source_id="S08-X", evidence_url="")
    bare = clean_edge(edge_id="T-003", source_id="G0-DOC-002",
                      evidence_url="")
    report = source_cross_check(
        [backed, gap, bare],
        [_doc(), _doc("G0-DOC-002", excerpt="", url="")])
    assert report["gw01_classes"] == {
        "register_entry_missing_excerpt_or_url": 1,
        "register_excerpt_present": 1, "unresolved_gap": 1}


def test_cross_check_real_graph_census():
    edges, pairs, doc_ids = load_existing_graph()
    before = copy.deepcopy(edges)
    report = source_cross_check(edges, load_register_docs())
    assert edges == before  # no mutation
    assert report["edges_checked"] == 42
    assert report["register_documents"] == 11
    assert report["by_resolution"] == {
        "resolved_register": 40, "unresolved_non_register_id": 2}
    # Honest headline: only 13/23 verified edges rest on an
    # official-primary register entry; 8 pending/candidate, 2 unresolved.
    assert report["by_status_and_authenticity"] == {
        "candidate/candidate": 2, "candidate/pending": 17,
        "verified/candidate": 2, "verified/official-primary": 13,
        "verified/pending": 6, "verified/unresolved": 2}
    # All 10 GW01 edges are register-excerpt-backed, none a true gap;
    # presence only (not anchor/proposition support); no backfill.
    assert report["gw01_classes"] == {"register_excerpt_present": 10}
    assert report["warnings_by_rule"] == {"GW04": 2, "GW05": 8, "GW06": 6}
    assert report["unused_register_documents"] == ["G0-DOC-003"]
    unresolved = [r["edge_id"] for r in report["rows"]
                   if r["resolution"] != "resolved_register"]
    assert unresolved == ["G0-GRAPH-041", "G0-GRAPH-042"]


def test_cross_check_duplicate_register_cannot_upgrade_authenticity():
    docs = [_doc(authenticity="pending"), _doc(authenticity="official-primary"),
            "malformed"]
    report = source_cross_check([clean_edge(source_id=" G0-DOC-001 ")], docs)
    assert [w["rule"] for w in report["warnings"]] == ["GW07", "GW07", "GW05"]
    assert report["rows"][0]["register_authenticity"] == "pending"
