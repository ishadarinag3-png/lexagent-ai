"""Sprint06 Lane B tests: authentic benchmark + graph expansion.

No dense model is run here; assertions read the recorded genuine
e5-small measurement in data/benchmark_auth_sprint06/results.json.
"""
import hashlib
import json
import unicodedata
from collections import Counter
from pathlib import Path

from lexagent.benchmark_sprint03 import load_dataset as load_frozen
from lexagent.benchmark_sprint06 import (
    DATA, GRAPH_OUT, REGISTER, build_corpus, build_graph,
    fabricated_citation06, frozen162_hashes, graph_expand, load_dataset,
)

REPO = Path(__file__).resolve().parent.parent


def _results():
    return json.loads((DATA / "results.json").read_text(encoding="utf-8"))


def _graph():
    return json.loads(GRAPH_OUT.read_text(encoding="utf-8"))


# ---------------------------------------------------------- corpus authenticity
def test_corpus_docs_are_exact_register_substrings():
    register = json.loads(REGISTER.read_text(encoding="utf-8"))
    by_source = {d["source_id"]: d for d in register["documents"]}
    docs, _, _, _ = load_dataset()
    assert len(docs) == 22
    for d in docs:
        assert d["publication_allowed"] is False and d["level_a_claim"] is False
        assert hashlib.sha256(d["text"].encode("utf-8")).hexdigest() == d["text_sha256"]
        if d["source_id"] == "SPRINT01-FIXTURE":
            assert d["citation"] in ("Constitution Article 14", "Constitution Article 21")
            continue
        src = by_source[d["source_id"]]
        assert d["text"] in src["excerpt"], d["id"]  # no paraphrase/shortening
        assert d["register_excerpt_sha256"] == src["sha256"]
        assert hashlib.sha256(src["excerpt"].encode("utf-8")).hexdigest() == src["sha256"]
        assert d["authenticity_status"] == src["authenticity_status"]


def test_no_doc_from_entries_without_verbatim_excerpt():
    docs, _, _, manifest = load_dataset()
    assert not {d["source_id"] for d in docs} & {"G0-DOC-005", "G0-DOC-008", "G0-DOC-009"}
    assert manifest["corpus_authenticity"] == {
        "pending": 13, "official-primary": 7, "fixture_public_text": 2}
    assert build_corpus() == docs  # deterministic rebuild


def test_query_counts_authorship_and_disjoint_splits():
    _, eval_q, dev_q, manifest = load_dataset()
    assert len(eval_q) == 156 and len(dev_q) == 36
    assert Counter(q["lang"] for q in eval_q) == {"en": 52, "pa": 52, "hi": 52}
    assert manifest["answerable_eval"] == 132 and manifest["abstain_eval"] == 24
    for cat in ("exact_citation", "difficult_terminology", "paraphrase", "amendment",
                "temporal", "conflicting", "multi_hop", "fabricated_citation", "abstention"):
        assert manifest["per_category_eval"][cat] >= 12, cat
    norm = lambda s: unicodedata.normalize("NFC", s).strip().lower()
    assert not ({norm(q["query"]) for q in dev_q} & {norm(q["query"]) for q in eval_q})
    assert len({q["id"] for q in dev_q + eval_q}) == 192
    for q in dev_q + eval_q:
        assert q["human_reviewed"] is False and q["human_validation"] == "0"
        assert q["publication_allowed"] is False
        assert "Sprint06" in q["query_authorship"]
        if q["expected_behavior"] == "abstain":
            assert q["relevance"] == {}


def test_frozen_162_unchanged():
    load_frozen()  # raises on hash mismatch
    r = _results()
    assert r["frozen162_unchanged"] is True
    assert r["frozen162_sha256_before"] == r["frozen162_sha256_after"] == frozen162_hashes()


# ---------------------------------------------------------- guard + graph
def test_fabricated_guard_no_false_positive_on_answerable():
    _, eval_q, dev_q, _ = load_dataset()
    for q in eval_q + dev_q:
        if q["expected_behavior"] == "answer":
            assert not fabricated_citation06(q["query"]), q["id"]
        if q["category"] == "fabricated_citation":
            assert fabricated_citation06(q["query"]), q["id"]


def test_graph_counts_families_and_treatment_rule():
    g = _graph()
    assert g == build_graph()
    c = g["counts"]
    assert c["total_edges"] == 30 and c["by_status"] == {"verified": 17, "candidate": 13}
    assert c["carried_sprint05"] == {"total": 22, "verified": 15, "candidate": 7}
    assert c["new_sprint06"] == {"total": 8, "verified": 2, "candidate": 6}
    # relation families distinct; treatment never inferred, 0 treatment edges
    assert c["by_relation_family"].get("treatment", 0) == 0
    assert set(c["by_relation_family"]) == {
        "citation", "saving", "amendment", "repeal", "temporal",
        "hierarchy", "reuse_candidate"}
    for e in g["edges"]:
        assert e["publication_allowed"] is False and e["level_a_claim"] is False
        assert e["status"] in ("verified", "candidate")
        if e["status"] == "verified":
            assert e["relation"] not in ("overrules", "follows", "distinguishes", "affirms")
    new_verified = [e["edge_id"] for e in g["edges"]
                    if e["carried_from"] == "new_sprint06" and e["status"] == "verified"]
    assert new_verified == ["G0-GRAPH-023", "G0-GRAPH-024"]


def test_graph_expand_verified_pairs_only():
    pairs = [p for p in _graph()["retrieval_doc_pairs"] if p["status"] == "verified"]
    assert len(pairs) == 3
    ranked = [("auth_reg_17_1a", 0.9), ("auth_lim_5", 0.8)]
    out = graph_expand(ranked, "linked provision also consider", pairs)
    ids = [c for c, _ in out]
    assert ids[0] == "auth_reg_17_1a" and ids[1] == "auth_tpa_53a"  # hop below anchor
    # candidate pair must not expand when only verified pairs are passed
    out2 = graph_expand([("auth_bsa_63_4", 0.9)], "certificate", pairs)
    assert [c for c, _ in out2] == ["auth_bsa_63_4"]


# ---------------------------------------------------------- recorded results
def test_recorded_results_genuine_dense_and_metrics():
    r = _results()
    assert r["publication_allowed"] is False and r["gate0_status"] == "OPEN"
    assert r["level_a_count"] == 0 and r["human_validation"] == "0/156"
    d = r["dense"]
    assert d["neural"] is True and d["backend"] == "e5-small_onnx_int8_genuine"
    assert d["batch_size"] == 1 and d["dims"] == 384 and d["peak_rss_mb"] > 100
    ev = r["eval"]
    for s in ("sparse", "dense", "hybrid", "hybrid_graph"):
        m = ev[s]
        assert m["answerable_queries"] == 132 and m["citation_accuracy_n"] == 18
        assert 0 <= m["recall@1"] <= m["recall@5"] <= m["recall@10"] <= 1
        assert m["fabricated_rejection"] == 1.0
    assert ev["hybrid"]["recall@1"] > ev["dense"]["recall@1"] > ev["sparse"]["recall@1"]
    # graph delta is near-zero on this corpus and must stay honestly reported
    assert abs(r["graph_delta_vs_hybrid"]["recall@1"]) <= 0.01
    assert r["graph_counts"]["by_status"] == {"verified": 17, "candidate": 13}
