"""Sprint05 Lane B tests: Punjabi retrieval components + graph expansion.

No dense model is run here; frozen-eval assertions read the recorded
single measurement in data/retrieval_sprint05/sprint05_results.json.
"""
import hashlib
import json
from pathlib import Path

from lexagent.benchmark_sprint03 import DATA, SparseBM25, load_dataset
from lexagent.retrieval_sprint05 import (
    BASE, FULL, VARIANTS, citation_rerank, demoted_ids, dense_query_text,
    dev_score, dictionary_expand, frozen_hashes, normalize_extra, prf_expand,
    sparse_query_text,
)

REPO = Path(__file__).resolve().parent.parent
RESULTS = REPO / "data/retrieval_sprint05/sprint05_results.json"
GRAPH = REPO / "data/graph_sprint05/graph_sprint05.json"


def _results():
    return json.loads(RESULTS.read_text(encoding="utf-8"))


# ---------------------------------------------------------- components
def test_dictionary_pa_hi_to_english():
    out = dictionary_expand("ਅਪੀਲ ਮਿਆਦ ਦੇਰੀ ਮਾਫੀ ਕਾਫੀ ਕਾਰਨ")
    assert "appeal" in out and "limitation" in out and "condonation" in out
    out_hi = dictionary_expand("वादपत्र अस्वीकृति विधि द्वारा वर्जित")
    assert "plaint" in out_hi and "rejection" in out_hi


def test_dictionary_reverse_english_to_pa_hi_and_ablation():
    out = dictionary_expand("Explain caveat notice before interim order")
    assert "ਕੈਵੀਏਟ" in out and "कैविएट" in out and "ਅੰਤਰਿਮ" in out
    no_rev = dictionary_expand("Explain caveat notice", reverse=False)
    assert "ਕੈਵੀਏਟ" not in no_rev


def test_dictionary_preserves_original_and_noop():
    q = "unrelated english words only"
    assert dictionary_expand(q).startswith(q)
    assert dictionary_expand("") == ""


def test_normalize_extra_folding():
    assert normalize_extra("§148A") == "section 148 A"
    # addak/tippi variants fold to the same search form
    assert normalize_extra("ਅੱਪੀਲ") == normalize_extra("ਅਪੀਲ")
    assert normalize_extra("ਜ਼ਮਾਨਤ")  # nukta kept here; hybrid_v2 folds it


def test_sparse_and_dense_query_text_composition():
    q = "ਅਪੀਲ ਮਿਆਦ"
    base = sparse_query_text(q, BASE)
    assert "appeal" not in base  # Sprint04 base has no dictionary
    full = sparse_query_text(q, FULL)
    assert "appeal" in full and "limitation" in full
    assert "appeal" in dense_query_text(q, FULL)
    assert "appeal" not in dense_query_text(q, BASE)


def test_citation_rerank_pin_and_demote():
    docs = {c: {"id": c, "citation": c} for c in ("[A]", "[A-OLD]", "[B]", "[C]")}
    ranked = [("[B]", 0.05), ("[A-OLD]", 0.04), ("[A]", 0.03), ("[C]", 0.02)]
    out = citation_rerank(ranked, "what does [A] say now?", docs, {"[A-OLD]"})
    assert out[0][0] == "[A]"            # exact citation pinned
    assert out[-1][0] == "[A-OLD]"       # superseded demoted
    # no exact/demoted signal -> order unchanged
    assert citation_rerank(ranked, "general question", docs, set()) == ranked


def test_demoted_ids_only_from_labelled_edges():
    docs = [{"id": "d1", "citation": "[A]", "section_ref": "[A]"},
            {"id": "d2", "citation": "[A-OLD]", "section_ref": "[A-OLD]"},
            {"id": "d3", "citation": "[B]", "section_ref": "[B]"}]
    edges = [{"from_ref": "[A]", "to_ref": "[A-OLD]", "relation": "supersedes"},
             {"from_ref": "[A]", "to_ref": "[B]", "relation": "cites"}]
    # mere citation never demotes / infers treatment
    assert demoted_ids(edges, docs) == {"d2"}


def test_prf_expand_adds_distinctive_terms():
    docs = [{"id": "d1", "citation": "", "section_ref": "",
             "text": "caveat notice interim order civil suit hearing"},
            {"id": "d2", "citation": "", "section_ref": "",
             "text": "cheque dishonour bank memo drawer payee"}]
    sparse = SparseBM25(docs)
    ranked = sparse.rank("caveat notice")
    out = prf_expand(sparse, "caveat notice", ranked)
    assert out.startswith("caveat notice") and len(out) > len("caveat notice")


def test_variants_cover_add_one_and_leave_one_out():
    for name in ("base_sprint04", "add_normalize", "add_dict_sparse",
                 "add_doc_gloss", "add_prf", "add_cite_rerank", "full",
                 "full_minus_dict", "full_minus_prf", "full_minus_cite_rerank",
                 "full_minus_normalize", "full_minus_doc_gloss"):
        assert name in VARIANTS
    assert BASE.components() == 0 and FULL.components() == 6


# ---------------------------------------------------------- leakage guard
def test_frozen_files_hash_unchanged():
    manifest = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
    assert frozen_hashes() == manifest["sha256"]
    for name, h in manifest["sha256"].items():
        assert hashlib.sha256((DATA / name).read_bytes()).hexdigest() == h
    docs, eval_q, dev_q, edges, _ = load_dataset()  # raises on mismatch
    assert len(eval_q) == 162 and len(dev_q) == 36 and len(docs) == 94


def test_dictionary_source_has_no_eval_query_text():
    # The dictionary module must not embed frozen-eval query strings.
    src = (REPO / "lexagent/retrieval_sprint05.py").read_text(encoding="utf-8")
    eval_rows = [json.loads(l) for l in
                 (DATA / "eval_queries.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    for q in eval_rows:
        assert q["query"] not in src


# ---------------------------------------------------------- recorded run
def test_recorded_dev_selection_and_single_frozen_measurement():
    r = _results()
    assert r["publication_allowed"] is False
    assert r["gate0_status"] == "OPEN" and r["level_a_count"] == 0
    assert r["frozen_hashes_unchanged"] is True
    sel = r["dev_selection"]
    assert sel["eval_used_for_tuning"] is False
    assert sel["frozen_measurements"] == 1
    assert set(sel["scores"]) == set(VARIANTS)
    # chosen is the dev-score argmax under the predeclared tie-break
    order = list(VARIANTS)
    best = max(order, key=lambda v: (sel["scores"][v],
                                     -VARIANTS[v].components(), -order.index(v)))
    assert sel["chosen_variant"] == best
    for name, m in sel["variants_dev_metrics"].items():
        assert abs(dev_score(m) - sel["scores"][name]) < 1e-6
    # base variant reproduces Sprint04 dev graph metrics exactly
    g = sel["variants_dev_metrics"]["base_sprint04"]["hybrid_graph"]
    assert (g["recall@1"], g["recall@5"], g["mrr"]) == (0.7667, 0.9, 0.8791)


def test_recorded_frozen_metrics_vs_sprint04():
    r = _results()
    ev = r["frozen_eval_162_chosen_variant_only"]
    for s in ("hybrid", "hybrid_graph"):
        m = ev[s]
        assert m["answerable_queries"] == 141
        assert m["fabricated_rejection"] == 1.0
        assert set(m["by_language"]) == {"en", "pa", "hi"}
        cross = m["by_category"]["cross_lingual"]
        assert cross["n"] == 24 and cross["recall@5"] == 1.0
        for k in ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10"):
            assert 0.0 <= m[k] <= 1.0
            assert r["delta_vs_sprint04"][s][k] > 0  # all improved, as recorded
    assert r["dense_dev_phase"]["neural"] is True
    assert r["dense_eval_phase"]["backend"] == "e5-small_onnx_int8_genuine"
    assert r["dense_eval_phase"]["batch_size"] == 1


# ---------------------------------------------------------- graph
def test_graph_sprint05_counts_and_candidates():
    g = json.loads(GRAPH.read_text(encoding="utf-8"))
    assert g["gate0_status"] == "OPEN" and g["level_a_count"] == 0
    assert g["publication_allowed"] is False
    assert g["counts"]["total_edges"] == 22
    assert g["counts"]["by_status"] == {"verified": 15, "candidate": 7}
    assert g["counts"]["carried_sprint04"] == {"total": 16, "verified": 12, "candidate": 4}
    assert g["counts"]["new_sprint05"] == {"total": 6, "verified": 3, "candidate": 3}
    by_id = {e["edge_id"]: e for e in g["edges"]}
    assert len(by_id) == 22
    # remaining Sprint04 candidates stay candidate (no new primary capture)
    for eid in ("G0-GRAPH-004", "G0-GRAPH-005", "G0-GRAPH-008", "G0-GRAPH-014"):
        assert by_id[eid]["status"] == "candidate", eid
        assert eid in g["candidate_recheck_sprint05"]
    # new verified edges anchor only in official-primary register docs
    for eid in ("G0-GRAPH-017", "G0-GRAPH-018", "G0-GRAPH-019"):
        assert by_id[eid]["status"] == "verified"
        assert by_id[eid]["source_id"] in ("G0-DOC-002", "G0-DOC-010")
    for eid in ("G0-GRAPH-020", "G0-GRAPH-021", "G0-GRAPH-022"):
        assert by_id[eid]["status"] == "candidate"
    for e in g["edges"]:
        assert e["provenance"] and e["anchor"] and e["source_id"]
        assert e["publication_allowed"] is False and e["level_a_claim"] is False
