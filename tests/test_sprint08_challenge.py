"""Sprint08 fresh held-out challenge: dataset integrity / freeze / leakage.

These tests never re-run retrieval and never tune on the challenge;
they verify the frozen artefacts and the recorded first evaluation.
"""
import hashlib
import json
import re
import unicodedata
from collections import Counter
from datetime import datetime
from pathlib import Path

from lexagent.benchmark_sprint08 import (CATEGORY_COUNTS, DATA, PRIOR_SETS,
                                         REPO, build_queries, leakage_report,
                                         load_challenge)

ROWS, MANIFEST = load_challenge()
RESULTS = json.loads((DATA / "results.json").read_text(encoding="utf-8"))
CORPUS = [json.loads(l) for l in (REPO / "data/benchmark_auth_sprint06/corpus.jsonl")
          .read_text(encoding="utf-8").splitlines() if l.strip()]


def test_counts_languages_categories_balance():
    assert len(ROWS) == 156
    assert Counter(r["lang"] for r in ROWS) == {"en": 52, "pa": 52, "hi": 52}
    assert Counter(r["category"] for r in ROWS) == {
        c: n * 3 for c, n in CATEGORY_COUNTS.items()}
    for lang in ("en", "pa", "hi"):
        sub = [r for r in ROWS if r["lang"] == lang]
        assert Counter(r["category"] for r in sub) == Counter(CATEGORY_COUNTS)
        assert Counter(r["expected_behavior"] for r in sub) == {
            "answer": 26, "abstain": 26}
    assert Counter(r["expected_behavior"] for r in ROWS) == {
        "answer": 78, "abstain": 78}
    assert len({r["id"] for r in ROWS}) == 156


def test_freeze_hash_and_timestamp_before_evaluation():
    assert MANIFEST["frozen"] is True
    assert MANIFEST["evaluation_status_at_freeze"] == "not_evaluated"
    for name, h in MANIFEST["sha256"].items():
        assert hashlib.sha256((DATA / name).read_bytes()).hexdigest() == h
    frozen = datetime.fromisoformat(MANIFEST["frozen_at_utc"])
    evaluated = datetime.fromisoformat(RESULTS["evaluated_at_utc"])
    assert frozen < evaluated
    assert RESULTS["manifest_sha256"] == hashlib.sha256(
        (DATA / "manifest.json").read_bytes()).hexdigest()
    assert RESULTS["dataset_sha256"] == MANIFEST["sha256"]
    assert "first evaluation after freeze" in RESULTS["rerun_disclosure"]


def test_provenance_human_validation_publication():
    assert MANIFEST["human_validation"] == "0/156"
    assert MANIFEST["publication_allowed"] is False
    assert MANIFEST["gate0_status"] == "OPEN"
    assert MANIFEST["level_a_count"] == 0
    assert RESULTS["human_validation"] == "0/156"
    assert RESULTS["publication_allowed"] is False
    for r in ROWS:
        assert r["human_reviewed"] is False
        assert r["human_validation"] == "0"
        assert r["publication_allowed"] is False
        assert r["provenance"] and r["construction_note"]
        assert r["query_authorship"].startswith("Sprint08 Lane B")


def test_gold_grounding_in_authentic_corpus():
    by_id = {d["id"]: d for d in CORPUS}
    assert len(CORPUS) == 22
    for r in ROWS:
        assert (r["expected_behavior"] == "answer") == bool(r["relevance"])
        for doc_id, grade in r["relevance"].items():
            assert doc_id in by_id and grade in (1, 2)
        for doc_id in r["grounding_doc_ids"]:
            assert doc_id in by_id
        assert r["grounding_source_ids"] == sorted(
            {by_id[g]["source_id"] for g in r["grounding_doc_ids"]})
    # authored source regenerates the frozen rows exactly (no drift)
    assert build_queries() == ROWS


def test_scripts_pa_gurmukhi_hi_devanagari():
    for r in ROWS:
        if r["lang"] == "pa":
            assert re.search(r"[\u0a00-\u0a7f]", r["query"]), r["id"]
        if r["lang"] == "hi":
            assert re.search(r"[\u0900-\u097f]", r["query"]), r["id"]


def test_no_leakage_vs_prior_dev_eval_challenge_sets():
    leak = leakage_report(ROWS)
    assert leak["exact_overlap_ids"] == []
    assert leak["prior_queries"] == 458
    assert leak["max_token_jaccard_vs_prior"] < 0.90
    assert MANIFEST["leakage"]["exact_overlap_ids"] == []
    # normalised texts unique inside the challenge too
    norms = [" ".join(unicodedata.normalize("NFKC", r["query"]).lower().split())
             for r in ROWS]
    assert len(set(norms)) == 156
    assert set(PRIOR_SETS) == set(MANIFEST["leakage"]["prior_sets"])


def test_results_structure_and_metric_consistency():
    assert RESULTS["dense"]["backend"] == "e5-small_onnx_int8_genuine"
    assert RESULTS["dense"]["neural"] is True
    assert RESULTS["frozen_prior_sets_unchanged"] is True
    for layer in ("safeguarded_sprint07",
                  "baseline_sprint06_guard_threshold0"):
        systems = RESULTS["decision_layers"][layer]
        assert set(systems) == {"sparse", "dense", "hybrid", "hybrid_graph",
                                "hybrid_graph_candidate_sensitivity"}
        for m in systems.values():
            assert m["n"] == 156 and m["answerable_n"] == 78
            assert m["abstain_expected_n"] == 78
            assert m["citation_accuracy_n"] == 54
            assert m["fp_count"] == len(m["fp_ids"])
            assert m["fn_count"] == len(m["fn_ids"])
            assert abs(m["correct_abstention"]
                       - (1 - m["fp_count"] / 78)) < 0.001
            for k in ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10"):
                assert 0.0 <= m[k] <= 1.0
            assert set(m["by_language"]) == {"en", "pa", "hi"}
            assert set(m["by_category"]) == set(CATEGORY_COUNTS)
            for sub in m["by_language"].values():
                assert sub["n"] == 52 and sub["answerable_n"] == 26
    assert set(RESULTS["per_query_top5"]) == {r["id"] for r in ROWS}
