"""Sprint07 Lane D tests: graph expansion data + delta wrapper.

Stdlib-only: importing lexagent.graph_sprint07 must not load the
embedding stack (dense import is lazy inside the measurement path).
No test tunes on eval; tuning tests use synthetic dev-shaped data.
"""
import json
from pathlib import Path

from lexagent.graph_sprint07 import (
    diagnose, evaluate_rankings, expand_graph, load_graph07, measure,
    retrieval_pairs, tune_on_dev,
)

REPO = Path(__file__).resolve().parent.parent
GRAPH07 = REPO / "data" / "graph_sprint07" / "graph_sprint07.json"
DIAGNOSIS = REPO / "data" / "graph_sprint07" / "diagnosis_sprint07.json"
CORPUS = REPO / "data" / "benchmark_auth_sprint06" / "corpus.jsonl"


def _corpus_ids():
    return {json.loads(line)["id"]
            for line in CORPUS.read_text(encoding="utf-8").splitlines()
            if line.strip()}


def test_graph_counts_before_after():
    graph = load_graph07()
    counts = graph["counts"]
    assert counts["carried_sprint06"] == {
        "total": 30, "verified": 17, "candidate": 13}
    assert counts["new_sprint07"] == {
        "total": 10, "verified": 4, "candidate": 6}
    assert counts["total_edges"] == 40
    assert counts["by_status"] == {"verified": 21, "candidate": 19}
    assert counts["treatment_verified"] == 0
    assert graph["publication_allowed"] is False
    assert graph["gate0_status"] == "OPEN"
    assert graph["level_a_count"] == 0


def test_new_edges_status_discipline():
    graph = load_graph07()
    new = graph["new_edges_sprint07"]
    assert len(new) == 10
    assert len({e["edge_id"] for e in new}) == 10
    for edge in new:
        assert edge["publication_allowed"] is False
        assert edge["level_a_claim"] is False
        assert edge["relation_family"] != "treatment"
        # Verified only from official-primary register excerpts.
        if edge["status"] == "verified":
            assert edge["source_id"] in {
                "G0-DOC-002", "G0-DOC-003", "G0-DOC-010"}
    families = {}
    for edge in new:
        families[edge["relation_family"]] = \
            families.get(edge["relation_family"], 0) + 1
    assert families == {"structural": 6, "saving": 1, "amendment": 1,
                        "hierarchy": 1, "temporal": 1}


def test_retrieval_pairs_verified_vs_candidate():
    graph = load_graph07()
    verified = retrieval_pairs(graph, include_candidate=False)
    all_pairs = retrieval_pairs(graph, include_candidate=True)
    assert len(verified) == 6  # Sprint06: 3
    assert len(all_pairs) == 12
    assert all(p["status"] == "verified" for p in verified)
    corpus_ids = _corpus_ids()
    for pair in all_pairs:
        assert pair["from_doc"] in corpus_ids
        assert pair["to_doc"] in corpus_ids
    endpoints = {p["from_doc"] for p in verified} | \
        {p["to_doc"] for p in verified}
    assert len(endpoints) == 7  # of 22 corpus docs; Sprint06: 4


def test_destination_docs_not_fabricated():
    graph = load_graph07()
    needed = graph["destination_documents_needed"]
    assert needed
    for entry in needed:
        assert entry["verbatim_text_in_register"] is False
        assert entry["status"] == "not_added_no_verbatim_text"


def test_expand_graph_hop_boost_and_decay():
    pairs = [{"from_doc": "a", "to_doc": "b", "family": "citation",
              "status": "verified"}]
    ranked = [("a", 9.0), ("c", 8.0), ("d", 7.0), ("b", 1.0)]
    # No hop intent: neighbour of rank-1 anchor scores 0.95*0.92=0.874,
    # below rank-2 seed base 0.91, so b reaches rank 3 at best.
    out = expand_graph(ranked, "plain question", pairs)
    assert [c for c, _ in out] == ["a", "c", "b", "d"]
    # Hop intent: b placed immediately below the anchor.
    out = expand_graph(ranked, "what is the linked provision", pairs)
    assert [c for c, _ in out] == ["a", "b", "c", "d"]
    # Candidate pairs are the caller's responsibility to exclude;
    # empty pair list leaves the order unchanged.
    out = expand_graph(ranked, "what is the linked provision", [])
    assert [c for c, _ in out] == ["a", "c", "d", "b"]


def test_tune_on_dev_only_and_measure_shape():
    dev = [{"id": "d1", "category": "multi_hop",
            "query": "linked provision from a",
            "relevance": {"a": 2, "b": 1}}]
    hybrid = {"d1": [("a", 9.0), ("c", 8.0), ("b", 1.0)]}
    pairs = [{"from_doc": "a", "to_doc": "b", "family": "structural",
              "status": "verified"}]
    tuning = tune_on_dev(dev, hybrid, pairs)
    assert tuning["chosen"]["hop_boost"] is True
    assert len(tuning["grid"]) == 8
    result = measure(dev, hybrid, pairs, pairs, tuning["chosen"])
    assert result["publication_allowed"] is False
    assert result["gate0_status"] == "OPEN"
    assert result["hybrid_graph_verified"]["recall@5"] == 1.0
    assert result["delta_verified_vs_hybrid"]["ndcg@10"] >= 0.0


def test_evaluate_rankings_two_gold_ceiling():
    queries = [{"id": "q1", "category": "multi_hop", "query": "x",
                "relevance": {"a": 2, "b": 1}}]
    metrics = evaluate_rankings(queries, {"q1": [("a", 1.0), ("b", 0.9)]})
    # Perfect ordering of a two-gold query still caps recall@1 at 0.5.
    assert metrics["recall@1"] == 0.5
    assert metrics["recall@5"] == 1.0
    assert metrics["mrr"] == 1.0
    assert metrics["ndcg@10"] == 1.0


def test_diagnose_counts():
    diag = diagnose()
    assert diag["publication_allowed"] is False
    assert diag["gate0_status"] == "OPEN"
    s06 = diag["sprint06_pairs"]
    assert s06["edges_verified"] == 17
    assert s06["verified_edges_with_corpus_pair"] == 3
    assert s06["verified_edges_without_corpus_pair"] == 14
    assert s06["verified_pair_families"] == {"citation": 3}
    s07 = diag["sprint07_pairs"]
    assert s07["verified_edges_with_corpus_pair"] == 6
    assert s07["verified_pair_endpoint_doc_count"] == 7
    assert diag["eval_queries"] == 156
    assert diag["dev_queries"] == 36
    assert diag["recall_at_1_ceiling_eval_answerable"] == 0.8902
    cov06 = diag["gold_pair_coverage_eval_sprint06"]
    assert cov06["multi_hop"]["gold_pair_verified_edge"] == 5
    assert cov06["multi_hop"]["gold_pair_no_edge"] == 9
    assert cov06["conflicting"]["gold_pair_verified_edge"] == 0
    cov07 = diag["gold_pair_coverage_eval_sprint07"]
    assert cov07["multi_hop"]["gold_pair_verified_edge"] == 7
    assert cov07["multi_hop"]["gold_pair_no_edge"] == 0
    assert cov07["conflicting"]["gold_pair_verified_edge"] == 4
    fusion = diag["fusion_arithmetic"]
    assert fusion["neighbour_score_of_rank1_anchor"] == 0.874
    assert fusion["best_rank_by_score_without_hop_boost"] == 3


def test_diagnosis_snapshot_consistent():
    snap = json.loads(DIAGNOSIS.read_text(encoding="utf-8"))
    assert snap["publication_allowed"] is False
    assert snap["destination_absence"][
        "sprint06_verified_edges_without_corpus_pair"] == 14
    assert snap["metric_ceilings"]["recall_at_1_ceiling"] == 0.8902
    assert "MEASURED" in snap["sprint07_measurement_status"]
