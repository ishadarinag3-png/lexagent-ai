"""Sprint 13 Lane A: advanced graph + deterministic legal reasoning.

Synthetic fixtures only (labelled refs, no real citations asserted as
law).  Invariants under test: verified-only by default, candidate
labelled, treatment never from citation, authority never from
connectivity, unknown never assumed, publication_allowed=False.
"""
import pytest

from lexagent.legal_graph_advanced import (
    AdvancedLegalGraph, authority_score, graph_activation_decision,
)
from lexagent.legal_reasoning import (
    applicable_law_on_date, binding_or_persuasive, can_overrule,
    check_citations, compare_authority,
    detect_contradictory_propositions, missing_proviso_or_exception,
    reason_about_claim,
)

EV = "The earlier view is overruled."


def graph_with_treatment():
    g = AdvancedLegalGraph()
    g.add_node("OLD", node_type="judgment", court="high_court",
               jurisdiction="Punjab and Haryana", bench_size=2)
    g.add_node("NEW", node_type="judgment", court="high_court",
               jurisdiction="Punjab and Haryana", bench_size=3)
    g.add_edge("NEW", "OLD", "overrules", classification="verified",
               evidence_text=EV, provenance="fixture")
    return g


# ---------------------------------------------------------- adapters
def test_from_graph_json_candidate_labelled_and_excluded():
    g = AdvancedLegalGraph.from_graph_json({
        "edges": [
            {"from": "A s.1", "to": "B s.2", "relation": "cross_reference",
             "status": "verified", "provenance": "register",
             "evidence_url": "https://example.invalid/x"},
            {"from": "B s.2", "to": "C s.3", "relation": "cross_reference",
             "status": "candidate", "provenance": "guess"},
        ],
        "retrieval_doc_pairs": [
            {"from_doc": "doc_a", "to_doc": "doc_b", "family": "citation",
             "status": "verified", "edge_id": "E1"}],
    })
    hop = g.multi_hop("A s.1", direction="out")
    refs = {n["ref"] for n in hop["nodes"]}
    assert refs == {"A s.1", "B s.2"}  # candidate hop excluded
    assert hop["excluded_candidate_edges"] >= 1
    hop2 = g.multi_hop("A s.1", direction="out", include_candidate=True)
    c_node = next(n for n in hop2["nodes"] if n["ref"] == "C s.3")
    assert c_node["contains_candidate"] is True
    assert c_node["steps"][-1]["candidate"] is True
    assert hop["publication_allowed"] is False


def test_from_citation_edges_verified_by_only():
    g = AdvancedLegalGraph.from_citation_edges([
        {"from_ref": "X", "to_ref": "Y", "relation": "cites",
         "verified_by": "legal_graph:verified", "notes": "n"},
        {"from_ref": "X", "to_ref": "Z", "relation": "cites",
         "verified_by": "", "notes": ""},
    ])
    classes = {e["to_ref"]: e["classification"] for e in g.edges.values()}
    assert classes == {"Y": "verified", "Z": "unverified"}


def test_verified_treatment_requires_evidence():
    g = AdvancedLegalGraph()
    with pytest.raises(ValueError):
        g.add_edge("NEW", "OLD", "overrules", classification="verified")
    # URL + provenance is acceptable evidence; bare URL is not.
    with pytest.raises(ValueError):
        g.add_edge("NEW", "OLD", "overrules", classification="verified",
                   evidence_url="https://example.invalid")
    g.add_edge("NEW", "OLD", "overrules", classification="verified",
               evidence_url="https://example.invalid", provenance="gazette")


def test_incremental_idempotent_with_hash():
    g = AdvancedLegalGraph()
    e = {"from_ref": "A", "to_ref": "B", "relation": "references",
         "classification": "verified", "provenance": "fixture"}
    first = g.add_edges([e])
    second = g.add_edges([e, e])
    assert first["added"] == 1 and second["added"] == 0
    assert second["duplicates"] == 2 and second["total_edges"] == 1
    assert first["graph_hash"] == second["graph_hash"] == g.graph_hash()
    node = g.add_node("A", jurisdiction="Punjab")
    assert node["created"] is False and node["changed"] is True
    assert g.add_node("A", jurisdiction="Punjab")["changed"] is False


# --------------------------------------------------------- traversal
def test_multi_hop_explainable_path_and_candidate_only():
    g = AdvancedLegalGraph.from_edge_dicts([
        {"from_ref": "A", "to_ref": "B", "relation": "read_with",
         "classification": "verified", "evidence_text": "read with B",
         "provenance": "fixture"},
        {"from_ref": "B", "to_ref": "C", "relation": "references",
         "classification": "verified", "evidence_text": "see C",
         "provenance": "fixture"},
        {"from_ref": "C", "to_ref": "D", "relation": "references",
         "classification": "candidate", "provenance": "guess"},
    ])
    path = g.explain_path("A", "C", direction="out")
    assert path["found"] and path["verified_path"]
    assert path["path_refs"] == ["A", "B", "C"]
    assert path["steps"][0]["evidence_text"] == "read with B"
    cand = g.explain_path("A", "D", direction="out")
    assert cand["found"] and cand["candidate_only_path"]
    assert cand["verified_path"] is False
    assert g.explain_path("A", "ZZZ", direction="out")["found"] is False


def test_multi_hop_jurisdiction_and_temporal_filters():
    g = AdvancedLegalGraph()
    g.add_node("B", jurisdiction="Delhi")
    g.add_node("C", jurisdiction="Punjab and Haryana")
    g.add_edge("A", "B", "references", classification="verified",
               provenance="f")
    g.add_edge("A", "C", "references", classification="verified",
               provenance="f", valid_from="2024-07-01")
    hop = g.multi_hop("A", direction="out",
                      jurisdiction="Punjab and Haryana")
    assert {n["ref"] for n in hop["nodes"]} == {"A", "C"}
    assert hop["excluded_other_jurisdiction"] == 1
    early = g.multi_hop("A", direction="out", as_of="2024-01-01")
    assert "C" not in {n["ref"] for n in early["nodes"]}


def test_ppr_and_expand_ranking_verified_only():
    g = AdvancedLegalGraph.from_edge_dicts([
        {"from_ref": "doc_a", "to_ref": "doc_b", "relation": "retrieval_pair",
         "classification": "verified", "provenance": "pair"},
        {"from_ref": "doc_b", "to_ref": "doc_c", "relation": "retrieval_pair",
         "classification": "candidate", "provenance": "guess"},
    ])
    ppr = g.personalized_pagerank(["doc_a"])
    assert ppr["doc_b"] > 0 and "doc_c" not in ppr
    ranked = g.expand_ranking([("doc_a", 0.9), ("doc_x", 0.5)])
    scores = dict(ranked)
    assert scores["doc_a"] == 0.9  # never reduced
    assert "doc_b" in scores and "doc_c" not in scores
    assert g.personalized_pagerank([]) == {}


# ---------------------------------------------------------- authority
def test_authority_hierarchy_bench_jurisdiction():
    sc = authority_score({"ref": "S", "court": "supreme_court",
                          "bench_size": 5}, "Punjab and Haryana")
    hc_home = authority_score(
        {"ref": "H", "court": "high_court", "bench_size": 2,
         "jurisdiction": "Punjab and Haryana"}, "Punjab and Haryana")
    hc_away = authority_score(
        {"ref": "H2", "court": "high_court", "bench_size": 2,
         "jurisdiction": "Delhi"}, "Punjab and Haryana")
    district = authority_score({"ref": "D", "court": "district_court",
                                "bench_size": 1}, "Punjab and Haryana")
    assert sc["score"] > hc_home["score"] > hc_away["score"]
    assert hc_home["score"] > district["score"]
    assert hc_away["jurisdiction_note"] == \
        "other_jurisdiction_persuasive_only"
    assert sc["connectivity_used"] is False


def test_authority_never_from_connectivity():
    g = AdvancedLegalGraph()
    g.add_node("POPULAR", court="district_court", bench_size=1)
    g.add_node("QUIET", court="supreme_court", bench_size=2)
    for i in range(20):
        g.add_edge(f"CITER{i}", "POPULAR", "cites",
                   classification="verified", provenance="f")
    ranked = g.authority_ranking(["POPULAR", "QUIET"])
    assert ranked[0]["ref"] == "QUIET"
    before = authority_score(g.nodes["POPULAR"])["score"]
    for i in range(20, 40):
        g.add_edge(f"CITER{i}", "POPULAR", "cites",
                   classification="verified", provenance="f")
    assert authority_score(g.nodes["POPULAR"])["score"] == before


# ------------------------------------------------- treatment/temporal
def test_precedent_treatment_verified_and_jurisdiction():
    g = graph_with_treatment()
    out = g.precedent_treatment("OLD", jurisdiction="Punjab and Haryana")
    assert out["status"] == "overruled"
    assert out["determining_edges"][0]["evidence_text"] == EV
    # Candidate treatment never determines status.
    g2 = AdvancedLegalGraph()
    g2.add_edge("N", "O", "overrules", classification="candidate",
                provenance="guess")
    out2 = g2.precedent_treatment("O")
    assert out2["status"] == "unknown_incomplete"
    assert out2["candidate_or_unverified_edges"]
    # Other-jurisdiction HC treatment is persuasive only.
    g3 = AdvancedLegalGraph()
    g3.add_node("DELHI_HC", court="high_court", jurisdiction="Delhi")
    g3.add_edge("DELHI_HC", "OLD", "overrules", classification="verified",
                evidence_text=EV, provenance="f")
    out3 = g3.precedent_treatment("OLD", jurisdiction="Punjab and Haryana")
    assert out3["status"] == "unknown_incomplete"
    assert out3["persuasive_only_edges"]


def test_statutory_applicability_dates():
    g = AdvancedLegalGraph()
    g.add_edge("Act 2024", "BNSS s.1", "commences_on",
               classification="verified", provenance="gazette",
               evidence_url="https://example.invalid",
               valid_from="2024-07-01")
    g.add_edge("Amendment 2025", "BNSS s.1", "amends",
               classification="verified", provenance="gazette",
               valid_from="2025-01-01")
    assert g.statutory_applicability("BNSS s.1", "2024-06-30")["status"] \
        == "not_yet_in_force"
    assert g.statutory_applicability("BNSS s.1", "2024-08-01")["status"] \
        == "in_force"
    assert g.statutory_applicability("BNSS s.1", "2025-06-01")["status"] \
        == "in_force_as_amended"
    # No evidence at all: unknown, never assumed in force.
    unknown = g.statutory_applicability("Mystery s.9", "2025-06-01")
    assert unknown["status"] == "unknown_incomplete"
    assert unknown["assumed_in_force"] is False


def test_applicable_law_repeal_and_saving_candidate_excluded():
    events = [
        {"relation": "commences_on", "classification": "verified",
         "valid_from": "2020-01-01", "provenance": "g"},
        {"relation": "repeals", "classification": "verified",
         "valid_from": "2024-07-01", "provenance": "g"},
        {"relation": "saving_for", "classification": "candidate",
         "valid_from": "2024-07-01", "provenance": "guess"},
    ]
    out = applicable_law_on_date("IPC s.1", "2025-01-01", events=events)
    assert out["status"] == "repealed_or_superseded"
    assert out["candidate_or_unverified_excluded"]
    events[-1]["classification"] = "verified"
    out2 = applicable_law_on_date("IPC s.1", "2025-01-01", events=events)
    assert out2["status"] == "repealed_with_saving"


def test_contradictions_and_provenance():
    g = AdvancedLegalGraph()
    g.add_edge("N", "O", "overrules", classification="verified",
               evidence_text=EV, provenance="f", source_id="S1")
    g.add_edge("N", "O", "follows", classification="verified",
               evidence_text="We follow it.", provenance="f")
    kinds = {c["kind"] for c in g.contradictions()}
    assert "overrules_and_follows" in kinds
    report = g.provenance_report()
    assert report["by_classification"]["verified"] == 2
    assert report["edges_missing_provenance"]  # source_id missing on one
    assert report["publication_allowed"] is False


def test_activation_decision_selective_and_dual_level():
    plain = graph_activation_decision("What does section 173 require?")
    assert plain["use_graph"] is False and plain["mode"] == "none"
    temporal = graph_activation_decision(
        "Was IPC section 302 in force as of 2023, and what replaced it "
        "after repeal?")
    assert temporal["use_graph"] and temporal["mode"] == "temporal"
    assert temporal["include_candidate"] is False
    theme = graph_activation_decision(
        "Doctrine of precedent: when can a larger bench overrule?")
    assert theme["level"] == "high" and theme["mode"] == "treatment"
    # Base decision from runtime_pipeline is merged, never downgraded.
    merged = graph_activation_decision(
        "plain text", base_decision={"use_graph": True,
                                     "reasons": ["multi_hop"]})
    assert merged["use_graph"] and "multi_hop" in merged["reasons"]


# ------------------------------------------------------------ reasoning
def test_hierarchy_bench_can_overrule():
    sc5 = {"ref": "A", "court": "supreme_court", "bench_size": 5}
    sc2 = {"ref": "B", "court": "supreme_court", "bench_size": 2}
    hc = {"ref": "C", "court": "high_court", "bench_size": 3}
    assert can_overrule(sc5, sc2)["can_overrule"] is True
    assert can_overrule(sc2, sc5)["outcome"] == "refer_to_larger_bench"
    assert can_overrule(hc, sc2)["can_overrule"] is False
    assert can_overrule({"ref": "X"}, sc2)["can_overrule"] is None
    assert compare_authority(sc5, hc)["prevails"] == "a"
    equal = compare_authority(sc2, dict(sc2, ref="B2"))
    assert equal["prevails"] is None
    assert equal["outcome"] == "conflict_unresolved"


def test_binding_vs_persuasive():
    forum = {"court": "district_court", "jurisdiction": "Punjab and Haryana"}
    sc = {"court": "supreme_court"}
    hc_home = {"court": "high_court", "jurisdiction": "Punjab and Haryana"}
    hc_away = {"court": "high_court", "jurisdiction": "Delhi"}
    assert binding_or_persuasive(sc, forum)["value"] == "binding"
    assert binding_or_persuasive(hc_home, forum)["value"] == "binding"
    assert binding_or_persuasive(hc_away, forum)["value"] == "persuasive"
    assert binding_or_persuasive({"court": "district_court"},
                                 {"court": "high_court"})["value"] == \
        "not_binding_on_forum"
    assert binding_or_persuasive({}, forum)["value"] == "unknown"


def test_contradictory_propositions():
    props = [
        {"ref": "Act s.5", "text": "Appeal shall be filed within 30 days "
                                   "and the court may condone delay."},
        {"ref": "Act s.5", "text": "Appeal shall not be filed within 90 "
                                   "days and the court may condone delay."},
        {"ref": "Act s.6", "text": "A different provision entirely."},
    ]
    out = detect_contradictory_propositions(props)
    assert len(out) == 1
    assert "opposite_polarity_same_subject" in out[0]["reasons"]
    assert "numeric_period_mismatch_day" in out[0]["reasons"]
    assert detect_contradictory_propositions(props[:1]) == []


def test_missing_proviso_or_exception():
    source = ("The court may reject the plaint: Provided that no plaint "
              "shall be rejected without hearing the plaintiff.")
    claim = "The court always rejects the plaint."
    out = missing_proviso_or_exception(claim, source)
    assert out["status"] == "alert"
    kinds = {a["kind"] for a in out["alerts"]}
    assert "missing_proviso_or_exception" in kinds
    assert "absolutist_claim_vs_qualified_source" in kinds
    ok = missing_proviso_or_exception(
        "The court may reject, provided that the plaintiff is heard.",
        source)
    assert ok["status"] == "no_omission_detected"
    assert missing_proviso_or_exception(claim, "")["status"] == \
        "unknown_no_source"


def test_check_citations_fabricated_vs_unsupported():
    out = check_citations(
        "See 2099 INSC 12 and 2024 INSC 100 and 2024 INSC.",
        known_refs=["2024 INSC 100"])
    assert out["fabricated_suspect"] == ["2099 INSC 12"]
    assert out["unsupported"] == []
    assert out["malformed_citation_like"]
    out2 = check_citations("See (2020) 5 SCC 123.", known_refs=[])
    assert out2["unsupported"] == ["(2020) 5 SCC 123"]
    assert out2["fabricated_suspect"] == []  # absence != fabrication
    out3 = check_citations("See 2024 INSC 0.")
    assert out3["fabricated_suspect"] == ["2024 INSC 0"]


def test_reason_about_claim_aggregate_downgrade_only():
    g = graph_with_treatment()
    out = reason_about_claim(
        "OLD is good law and always applies, see 2099 INSC 1.",
        graph=g, known_refs=[], source_text="Provided that it applies "
                                            "except where excluded.")
    assert out["abstain_recommended"] is True
    assert out["verified"] is False
    assert "fabricated_suspect_citation" in out["flags"]
    clean = reason_about_claim("Section 173 requires a report.")
    assert clean["flags"] == [] and clean["verified"] is False
    assert clean["publication_allowed"] is False
