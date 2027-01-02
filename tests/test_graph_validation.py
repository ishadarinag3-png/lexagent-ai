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


# --- GRAPH-VAL-003: GW01 anchor overlap + 041/042 draft package ---
import hashlib
import json
import pathlib

from lexagent.graph_validation import anchor_overlap_check


def _gw01_edge(**over):
    edge = clean_edge(evidence_url="", anchor="Schedule para 1")
    edge.update(over)
    return edge


def test_anchor_overlap_matched_prefix_and_exact_strings():
    doc = _doc(anchors=["Schedule para 1 (CPC s.26 proviso)", "s.49"])
    report = anchor_overlap_check([_gw01_edge()], [doc])
    row = report["rows"][0]
    assert row["classification"] == "anchor_matched"
    assert row["matched_pairs"] == [{
        "edge_component": "Schedule para 1",
        "register_anchor": "Schedule para 1 (CPC s.26 proviso)"}]
    assert report["warnings"] == []


def test_anchor_overlap_unmatched_gw08_no_status_change():
    edge = _gw01_edge(anchor="s.16 Schedule")
    report = anchor_overlap_check(
        [edge], [_doc(anchors=["Schedule para 1 (CPC s.26 proviso)"])])
    assert report["by_classification"] == {"anchor_unmatched": 1}
    assert [w["rule"] for w in report["warnings"]] == ["GW08"]
    assert edge["status"] == "verified"  # warn-only


def test_anchor_overlap_boundary_prevents_false_positive():
    # "s.49" must not match register "s.490"; "s.490" must not match "s.49".
    for edge_anchor, reg_anchor in [("s.49", "s.490"), ("s.490", "s.49")]:
        report = anchor_overlap_check(
            [_gw01_edge(anchor=edge_anchor)], [_doc(anchors=[reg_anchor])])
        assert report["by_classification"] == {"anchor_unmatched": 1}


def test_anchor_overlap_compound_and_range_components():
    doc = _doc(anchors=["s.17(1A)", "Schedule para 1 (x)",
                        "Schedule para 2 (y)"])
    edges = [_gw01_edge(anchor="ss.17(1A), 49 footnotes"),
             _gw01_edge(edge_id="T-002", anchor="Schedule paras 1-2")]
    report = anchor_overlap_check(edges, [doc])
    assert report["by_classification"] == {"anchor_matched": 2}
    assert report["rows"][0]["unmatched_components"] == ["49 footnotes"]
    assert report["rows"][1]["components_matched"] == 2


def test_anchor_overlap_only_gw01_edges_checked():
    edges = [clean_edge(),  # has evidence_url: not GW01
             clean_edge(edge_id="T-002", status="candidate",
                        evidence_url="")]
    report = anchor_overlap_check(edges, [_doc(anchors=["s.1 text"])])
    assert report["gw01_edges_checked"] == 0


def test_anchor_overlap_real_graph_census():
    edges, pairs, doc_ids = load_existing_graph()
    before = copy.deepcopy(edges)
    report = anchor_overlap_check(edges, load_register_docs())
    assert edges == before  # no mutation
    assert report["gw01_edges_checked"] == 10
    # Honest result: 9/10 overlap a register anchor; G0-GRAPH-009
    # "s.16 Schedule" is absent from G0-DOC-010's anchor list.
    assert report["by_classification"] == {
        "anchor_matched": 9, "anchor_unmatched": 1}
    assert (report["components_matched"], report["components_total"]) == (11, 15)
    assert [w["subject"] for w in report["warnings"]] == ["G0-GRAPH-009"]
    unmatched = [r for r in report["rows"]
                 if r["classification"] == "anchor_unmatched"]
    assert unmatched[0]["edge_anchor"] == "s.16 Schedule"
    assert unmatched[0]["register_anchors"] == [
        "Schedule para 1 (CPC s.26 proviso)",
        "Schedule para 2 (CPC s.35 substitution)"]
    # Traversal diff empty with the check run.
    verified_pairs = [p for p in pairs if p["status"] == "verified"]
    ranked = [(doc_ids[i], 1.0 - 0.01 * i) for i in range(12)]
    before_trav = expand_graph(ranked, "linked provision", verified_pairs)
    anchor_overlap_check(edges, load_register_docs())
    assert expand_graph(ranked, "linked provision",
                        verified_pairs) == before_trav


def test_register_draft_package_proposal_only_register_unchanged():
    pkg = json.loads(pathlib.Path(
        "docs/autonomous-loop/graph-register-draft-041-042.json"
    ).read_text(encoding="utf-8"))
    assert pkg["mode"] == "proposal_only_no_register_mutation"
    assert pkg["publication_allowed"] is False
    assert pkg["gate0_status"] == "OPEN" and pkg["level_a_count"] == 0
    register_bytes = pathlib.Path(
        "data/gate0/source_register.json").read_bytes()
    assert pkg["register_sha256_at_proposal"] == \
        hashlib.sha256(register_bytes).hexdigest()
    assert [p["edge_id"] for p in pkg["proposals"]] == [
        "G0-GRAPH-041", "G0-GRAPH-042"]
    for proposal in pkg["proposals"]:
        draft = proposal["options"][1]["draft_entry"]
        # No fabricated hash/date/excerpt; never official-primary.
        assert draft["sha256"] is None and draft["excerpt"] is None
        assert draft["retrieval_date"] is None
        assert draft["authenticity_status"] in ("candidate", "pending")
        assert draft["counsel_review_status"] == "pending"
        assert draft["publication_allowed"] is False
        assert draft["level_a_claim"] is False


def test_anchor_overlap_adversarial_inputs():
    # Malformed register anchors (bare string) cannot match.
    report = anchor_overlap_check([_gw01_edge(anchor="s.49")],
                                  [_doc(anchors="s.49")])
    assert report["by_classification"] == {"anchor_unmatched": 1}
    # Oversized para range does not explode component count.
    report = anchor_overlap_check(
        [_gw01_edge(anchor="Schedule paras 1-9999")],
        [_doc(anchors=["Schedule para 1"])])
    assert report["components_total"] == 1
    # Missing register / empty anchor: unresolved flagged separately
    # (GW10, GRAPH-VAL-004), never matched/unmatched, no crash.
    report = anchor_overlap_check(
        [_gw01_edge(anchor="", source_id="NOPE")], [_doc(anchors=["s.49"])])
    assert report["by_classification"] == {"anchor_unresolved_source": 1}
    assert [w["rule"] for w in report["warnings"]] == ["GW10"]


# --- GRAPH-VAL-004: remaining verified (with evidence_url) + 009 ---
from lexagent.graph_validation import verified_anchor_overlap_check


def test_verified_anchor_overlap_only_with_url_matched_unmatched():
    doc = _doc(anchors=["s.1 text", "s.2"])
    edges = [clean_edge(anchor="s.1"),  # has evidence_url, matched
             clean_edge(edge_id="T-002", anchor="s.99"),
             _gw01_edge(edge_id="T-003"),  # no url: GW01 check, not here
             clean_edge(edge_id="T-004", status="candidate")]
    report = verified_anchor_overlap_check(edges, [doc])
    assert report["verified_with_evidence_url_checked"] == 2
    assert report["by_classification"] == {
        "anchor_matched": 1, "anchor_unmatched": 1}
    assert [(w["rule"], w["subject"]) for w in report["warnings"]] == [
        ("GW09", "T-002")]
    assert all(e["status"] in ("verified", "candidate") for e in edges)


def test_verified_anchor_overlap_unresolved_flagged_separately():
    # 041/042 pattern: unresolved source is neither matched nor
    # unmatched -- no register anchors exist to check against.
    edge = clean_edge(source_id="S08-UNKNOWN", anchor="Art.227")
    report = verified_anchor_overlap_check(
        [edge], [_doc(anchors=["Art.227"])])
    row = report["rows"][0]
    assert row["classification"] == "anchor_unresolved_source"
    assert row["resolution"] == "unresolved_non_register_id"
    assert row["register_anchors"] == [] and row["matched_pairs"] == []
    assert [w["rule"] for w in report["warnings"]] == ["GW10"]


def test_verified_anchor_overlap_real_graph_census():
    edges, pairs, doc_ids = load_existing_graph()
    before = copy.deepcopy(edges)
    report = verified_anchor_overlap_check(edges, load_register_docs())
    assert edges == before  # no mutation, no status change
    assert report["verified_with_evidence_url_checked"] == 13
    # Honest result: 6 matched, 5 unmatched, 041/042 unresolved.
    assert report["by_classification"] == {
        "anchor_matched": 6, "anchor_unmatched": 5,
        "anchor_unresolved_source": 2}
    assert (report["components_matched"],
            report["components_total"]) == (6, 15)
    assert [w["subject"] for w in report["warnings"]
            if w["rule"] == "GW09"] == [
        "G0-GRAPH-006", "G0-GRAPH-011", "G0-GRAPH-012",
        "G0-GRAPH-015", "G0-GRAPH-016"]
    assert [w["subject"] for w in report["warnings"]
            if w["rule"] == "GW10"] == ["G0-GRAPH-041", "G0-GRAPH-042"]
    rows = {r["edge_id"]: r for r in report["rows"]}
    # Partial overlap stays visible: 007 matched on s.2 only.
    assert rows["G0-GRAPH-007"]["unmatched_components"] == [
        "new s.13(3)/(3A)"]
    assert rows["G0-GRAPH-006"]["edge_anchor"] == \
        "BSA s.63 / IEA s.65B table row"
    # GW01 (10) + remaining (13) cover all 23 verified exactly once.
    gw01 = anchor_overlap_check(edges, load_register_docs())
    ids = [r["edge_id"] for r in gw01["rows"] + report["rows"]]
    assert len(ids) == len(set(ids)) == 23
    assert set(ids) == {e["edge_id"] for e in edges
                        if e["status"] == "verified"}
    # Traversal diff empty with the check run.
    verified_pairs = [p for p in pairs if p["status"] == "verified"]
    ranked = [(doc_ids[i], 1.0 - 0.01 * i) for i in range(12)]
    before_trav = expand_graph(ranked, "linked provision", verified_pairs)
    verified_anchor_overlap_check(edges, load_register_docs())
    assert expand_graph(ranked, "linked provision",
                        verified_pairs) == before_trav


def test_gw08_009_disposition_proposal_only_register_unchanged():
    pkg = json.loads(pathlib.Path(
        "docs/autonomous-loop/graph-gw08-009-disposition.json"
    ).read_text(encoding="utf-8"))
    assert pkg["mode"] == "proposal_only_no_register_or_edge_mutation"
    assert pkg["publication_allowed"] is False
    assert pkg["gate0_status"] == "OPEN" and pkg["level_a_count"] == 0
    assert pkg["human_review_count"] == 0
    register_bytes = pathlib.Path(
        "data/gate0/source_register.json").read_bytes()
    assert pkg["register_sha256_at_proposal"] == \
        hashlib.sha256(register_bytes).hexdigest()
    assert pkg["edge"]["edge_id"] == "G0-GRAPH-009"
    assert pkg["edge"]["anchor"] == "s.16 Schedule"
    assert [o["option"] for o in pkg["options"]] == [
        "A_amend_register_anchors_G0-DOC-010",
        "B_correct_edge_anchor_G0-GRAPH-009"]
    # Neither option may claim the GW01 evidence_url gap is cured.
    assert pkg["gw01_evidence_url_gap_cured_by_either_option"] is False


# --- GRAPH-VAL-005: GW09 disposition proposals (proposal-only) ---
from lexagent.graph_validation import gw09_disposition_check


def _gw09_pkg():
    return json.loads(pathlib.Path(
        "docs/autonomous-loop/graph-gw09-dispositions.json"
    ).read_text(encoding="utf-8"))


def test_gw09_dispositions_exact_live_strings_no_mutation():
    pkg = _gw09_pkg()
    edges, pairs, doc_ids = load_existing_graph()
    before = copy.deepcopy(edges)
    report = gw09_disposition_check(pkg, edges, load_register_docs())
    assert edges == before  # warn-only, no status change
    assert report["violations"] == [] and report["proposals_checked"] == 5
    assert pkg["gw09_edge_ids"] == [
        "G0-GRAPH-006", "G0-GRAPH-011", "G0-GRAPH-012",
        "G0-GRAPH-015", "G0-GRAPH-016"]
    assert pkg["publication_allowed"] is False
    assert pkg["gate0_status"] == "OPEN" and pkg["level_a_count"] == 0
    assert pkg["human_review_count"] == 0
    # Register + edge sources unchanged since proposal (sha256 receipt).
    assert pkg["register_sha256_at_proposal"] == hashlib.sha256(
        pathlib.Path("data/gate0/source_register.json").read_bytes()
    ).hexdigest()
    for rel, digest in pkg["edge_source_sha256_at_proposal"].items():
        assert hashlib.sha256(pathlib.Path(rel).read_bytes()).hexdigest() \
            == digest
    by_id = {p["edge_id"]: p for p in pkg["proposals"]}
    # Scope traps named in criteria are present, not smoothed over.
    assert "table row" in by_id["G0-GRAPH-006"]["edge_anchor"]
    assert any("G0-DOC-005" in r and "042" in r
               for r in by_id["G0-GRAPH-011"]["scope_risks"])
    assert any("G0-DOC-005" in r and "042" in r
               for r in by_id["G0-GRAPH-016"]["scope_risks"])
    assert "Explanation" in by_id["G0-GRAPH-015"]["edge_anchor"]
    for proposal in pkg["proposals"]:
        assert len(proposal["options"]) >= 2
        assert proposal["register_counsel_review_status"] == "pending"
        assert proposal["register_authenticity_status"] in (
            "pending", "candidate")  # never upgraded
        for option in proposal["options"]:
            assert option["executed"] is False
            assert option["authenticity_upgrade"] is False
    # Traversal diff empty with the check run.
    verified_pairs = [p for p in pairs if p["status"] == "verified"]
    ranked = [(doc_ids[i], 1.0 - 0.01 * i) for i in range(12)]
    before_trav = expand_graph(ranked, "linked provision", verified_pairs)
    gw09_disposition_check(pkg, edges, load_register_docs())
    assert expand_graph(ranked, "linked provision",
                        verified_pairs) == before_trav


def test_gw09_disposition_check_rejects_stale_or_upgrading_package():
    edges, _pairs, _ids = load_existing_graph()
    docs = load_register_docs()

    def rules(mutator):
        pkg = copy.deepcopy(_gw09_pkg())
        mutator(pkg)
        return [v["rule"] for v in
                gw09_disposition_check(pkg, edges, docs)["violations"]]

    # Stale exact string, dropped proposal, duplicate proposal.
    assert "GD03" in rules(
        lambda p: p["proposals"][0].update(edge_anchor="s.63(1)"))
    assert "GD02" in rules(lambda p: p["proposals"].pop())
    assert "GD02" in rules(
        lambda p: p["proposals"].append(p["proposals"][0]))
    # Executed / authenticity-upgrading option; Gate 0 closure claim.
    assert "GD05" in rules(lambda p: p["proposals"][0]["options"][0]
                           .update(executed=True))
    assert "GD05" in rules(lambda p: p["proposals"][0]["options"][0]
                           .update(authenticity_upgrade=True))
    assert "GD01" in rules(lambda p: p.update(gate0_status="CLOSED"))
    assert "GD01" in rules(lambda p: p.update(publication_allowed=True))
    # Single-option / missing recommendation is not a disposition.
    assert "GD04" in rules(
        lambda p: p["proposals"][0].update(options=p["proposals"][0]
                                           ["options"][:1]))
    assert gw09_disposition_check("nope", edges, docs)["violations"]
