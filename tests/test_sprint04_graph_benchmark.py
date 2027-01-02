"""Sprint04 Lane C tests: graph verification + dev-tuned benchmark.

No dense model is run here; results-file assertions read the recorded run.
"""
import json
from pathlib import Path

from lexagent.benchmark_sprint03 import load_dataset
from lexagent.benchmark_sprint04 import (
    AUTHENTIC_DOCS, AUTHENTIC_EDGES, AUTHENTIC_QUERIES, VARIANTS,
    apply_hop_boost, dev_score, expand_query, hop_intent, transliterate_indic,
)

REPO = Path(__file__).resolve().parent.parent


def _graph():
    return json.loads((REPO / "data/gate0/graph_sprint04.json").read_text(encoding="utf-8"))


def test_graph_counts_and_gate():
    g = _graph()
    assert g["gate0_status"] == "OPEN"
    assert g["level_a_count"] == 0
    assert g["publication_allowed"] is False
    assert g["counts"]["total_edges"] == 16
    assert g["counts"]["by_status"] == {"verified": 12, "candidate": 4}
    assert g["counts"]["original_12_candidates_now"] == {"verified": 8, "candidate": 4}
    assert g["counts"]["new_edges"] == 2
    assert g["counts"]["rejected"] == 0
    for e in g["edges"]:
        assert e["status"] in {"verified", "candidate", "rejected"}
        assert e["provenance"] and e["anchor"]
        assert e["publication_allowed"] is False and e["level_a_claim"] is False


def test_candidate_edges_stay_candidate():
    by_id = {e["edge_id"]: e for e in _graph()["edges"]}
    # primary text not read / official notification not located / counsel
    for eid in ("G0-GRAPH-004", "G0-GRAPH-005", "G0-GRAPH-008", "G0-GRAPH-014"):
        assert by_id[eid]["status"] == "candidate", eid
    for eid in ("G0-GRAPH-001", "G0-GRAPH-006", "G0-GRAPH-007",
                "G0-GRAPH-010", "G0-GRAPH-011", "G0-GRAPH-015"):
        assert by_id[eid]["status"] == "verified", eid


def test_transliteration_roundtrip():
    pa = "ਕੈਵੀਏਟ ਨੋਟਿਸ ਅਦਾਲਤ"
    hi = transliterate_indic(pa)
    assert any("\u0900" <= c <= "\u097f" for c in hi)
    assert transliterate_indic(hi) == pa
    assert expand_query("caveat notice") == "caveat notice"  # EN untouched
    assert pa in expand_query(pa) and hi in expand_query(pa)


def test_hop_intent_and_boost_dedupes():
    assert hop_intent("what is the linked subsequent provision?")
    assert hop_intent("ਜੁੜੀ ਅਗਲੀ ਵਿਵਸਥਾ ਕਿਹੜੀ ਹੈ")
    assert hop_intent("जुड़ा अगला प्रावधान कौन सा है")
    assert not hop_intent("what does the caveat section say?")
    ranked = [("a", 0.9), ("x", 0.8), ("b", 0.7), ("y", 0.6)]
    out = apply_hop_boost(ranked, "a", ["b", "b"])  # duplicate neighbour
    assert [c for c, _ in out] == ["a", "b", "x", "y"]
    assert apply_hop_boost(ranked, "missing", ["b"]) == ranked


def test_authentic_slice_labels():
    assert len(AUTHENTIC_DOCS) == 13
    assert len(AUTHENTIC_QUERIES) == 24
    assert all(d["publication_allowed"] is False for d in AUTHENTIC_DOCS)
    assert all(q["human_reviewed"] is False for q in AUTHENTIC_QUERIES)
    doc_ids = {d["id"] for d in AUTHENTIC_DOCS}
    for q in AUTHENTIC_QUERIES:
        assert set(q["relevance"]) <= doc_ids
    # candidate graph edges must not enter the authentic graph
    assert not any("004" in e["edge_id"] or "008" in e["edge_id"]
                   for e in AUTHENTIC_EDGES)


def test_frozen_dataset_hashes_unchanged():
    docs, eval_q, dev_q, edges, manifest = load_dataset()  # raises on mismatch
    assert len(eval_q) == 162 and len(dev_q) == 36 and len(docs) == 94


def test_results_record_dev_only_selection():
    r = json.loads((REPO / "data/benchmark160/sprint04_results.json").read_text(encoding="utf-8"))
    assert r["publication_allowed"] is False and r["level_a_count"] == 0
    sel = r["dev_selection"]
    assert sel["eval_used_for_tuning"] is False
    assert sel["chosen_variant"] in VARIANTS
    # chosen variant really is the dev-score winner
    scores = {v: dev_score(sel["variants_dev_metrics"][v]) for v in VARIANTS}
    assert sel["chosen_variant"] == max(scores, key=scores.get)
    for system in ("hybrid", "hybrid_graph"):
        m = r["frozen_eval_162_chosen_variant_only"][system]
        assert m["answerable_queries"] == 141
        assert 0.0 <= m["recall@1"] <= m["recall@5"] <= m["recall@10"] <= 1.0
        assert m["ndcg@10"] <= 1.0
    auth = r["authentic_v2"]["metrics_chosen_variant"]
    assert auth["hybrid_graph"]["recall@5"] >= auth["hybrid"]["recall@5"]
    assert auth["hybrid_graph"]["ndcg@10"] <= 1.0
