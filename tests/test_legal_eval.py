"""Tests for the hybrid RAG evaluation lane (lexagent/legal_eval.py).

The fixture corpus is explicitly synthetic (only Constitution of India
Articles 14/21 are real short public legal text), ingested with
authenticity_confirmed=False, and never publishable. Assertions reflect the
verifier's actual observed behaviour on this fixture; in particular the
numeric-contradiction claims are reported through the false-verification
rate rather than assumed blocked.
"""

from __future__ import annotations

import pytest

from lexagent.legal_eval import (
    RETRIEVAL_PATHS,
    format_markdown_report,
    load_fixture,
    recall_at_k,
    reciprocal_rank,
    run_evaluation,
)

ART14 = (
    "The State shall not deny to any person equality before the law or the "
    "equal protection of the laws within the territory of India."
)
ART21 = (
    "No person shall be deprived of his life or personal liberty except "
    "according to procedure established by law."
)


@pytest.fixture(scope="module")
def fixture():
    return load_fixture()


@pytest.fixture(scope="module")
def results():
    return run_evaluation()


def test_fixture_loads_and_is_labelled_synthetic(fixture):
    metadata = fixture["metadata"]
    assert metadata["synthetic"] is True
    assert metadata["publication_allowed"] is False
    assert "synthetic" in metadata["provenance"].lower()
    assert fixture["documents"] and fixture["queries"] and fixture["claims"]

    chunk_keys = [
        ch["chunk_key"] for doc in fixture["documents"] for ch in doc["chunks"]
    ]
    assert len(chunk_keys) == len(set(chunk_keys))
    for query in fixture["queries"]:
        assert set(query["expected_chunk_keys"]) <= set(chunk_keys)
    for claim in fixture["claims"]:
        assert claim["expected"] in {"supported", "not_supported"}

    for doc in fixture["documents"]:
        if doc["key"] == "constitution_of_india":
            assert doc["source_code"] == "Constitution of India (public legal text)"
            texts = {ch["chunk_key"]: ch["text"] for ch in doc["chunks"]}
            assert texts["const_art14"] == ART14
            assert texts["const_art21"] == ART21
        else:
            # Every non-Constitution document is invented paraphrase and must
            # say so in its title and in every chunk.
            assert "[SYNTHETIC]" in doc["title"]
            for ch in doc["chunks"]:
                assert ch["text"].startswith("[SYNTHETIC]")
        if doc["citation"]:
            assert "(SYNTHETIC)" in doc["citation"]


def test_metric_helpers_math():
    ranked = ["a", "b", "c", "d"]
    assert recall_at_k(ranked, ["a"], 1) == 1.0
    assert recall_at_k(ranked, ["b"], 1) == 0.0
    assert recall_at_k(ranked, ["a", "c"], 1) == 0.5
    assert recall_at_k(ranked, ["a", "c"], 5) == 1.0
    assert recall_at_k(ranked, ["missing"], 10) == 0.0
    assert recall_at_k(ranked, [], 5) == 0.0
    assert recall_at_k([], ["a"], 5) == 0.0

    assert reciprocal_rank(ranked, ["a"]) == 1.0
    assert reciprocal_rank(ranked, ["c"]) == pytest.approx(1 / 3)
    assert reciprocal_rank(ranked, ["d", "b"]) == 0.5
    assert reciprocal_rank(ranked, ["missing"]) == 0.0
    assert reciprocal_rank([], ["a"]) == 0.0


def test_run_evaluation_reports_all_paths_and_bounded_metrics(results):
    assert results["publication_allowed"] is False
    assert results["fixture"]["synthetic"] is True
    assert results["corpus"]["authenticity_confirmed"] is False
    assert results["neural_embedding"]["executed"] is False
    assert results["embedder"]["neural_transformer"] is False

    paths = results["retrieval"]["paths"]
    assert set(paths) == set(RETRIEVAL_PATHS) == {"bm25", "tfidf", "dense", "hybrid"}
    for metrics in paths.values():
        assert set(metrics) == {"recall@1", "recall@5", "recall@10", "mrr"}
        for value in metrics.values():
            assert 0.0 <= value <= 1.0
    for value in results["citation_accuracy"].values():
        assert 0.0 <= value <= 1.0

    verification = results["verification"]
    for key in ("false_verification_rate", "abstention_rate", "supported_recall"):
        assert 0.0 <= verification[key] <= 1.0
    confusion_total = sum(
        sum(row.values()) for row in verification["confusion"].values()
    )
    assert confusion_total == verification["claim_count"]


def test_exact_citation_query_hybrid_top1(results):
    citation_rows = [
        row
        for row in results["retrieval"]["per_query"]
        if row["kind"] == "exact_citation"
    ]
    assert citation_rows
    for row in citation_rows:
        assert row["top1"]["hybrid"] in row["expected_chunk_keys"]
    assert results["citation_accuracy"]["hybrid"] == 1.0


def test_punjabi_query_retrieves_expected_chunk_in_hybrid_top5(results):
    punjabi_rows = [
        row for row in results["retrieval"]["per_query"] if row["language"] == "pa"
    ]
    assert punjabi_rows
    for row in punjabi_rows:
        hybrid_top5 = row["rankings"]["hybrid"][:5]
        assert any(key in hybrid_top5 for key in row["expected_chunk_keys"])


def test_fabricated_citation_claim_not_predicted_supported(results):
    rows = {row["id"]: row for row in results["verification"]["per_claim"]}
    fabricated = [
        row
        for row in rows.values()
        if row["kind"] == "fabricated_citation"
    ]
    assert fabricated
    for row in fabricated:
        assert row["expected"] == "not_supported"
        assert row["predicted"] != "supported"


def test_verification_rates_are_reported_from_confusion(results):
    verification = results["verification"]
    confusion = verification["confusion"]
    not_supported_total = sum(confusion["not_supported"].values())
    supported_total = sum(confusion["supported"].values())
    abstentions = confusion["supported"]["abstain"] + confusion["not_supported"]["abstain"]

    # Rates must be honestly derived from the confusion counts, whatever the
    # verifier actually did — including if a numeric-contradiction claim were
    # falsely supported (it would show up here, not be hidden).
    assert verification["false_verification_rate"] == pytest.approx(
        confusion["not_supported"]["supported"] / not_supported_total, abs=1e-4
    )
    assert verification["abstention_rate"] == pytest.approx(
        abstentions / verification["claim_count"], abs=1e-4
    )
    assert verification["supported_recall"] == pytest.approx(
        confusion["supported"]["supported"] / supported_total, abs=1e-4
    )

    # Observed behaviour on this fixture (2027-01-01): numeric contradictions
    # and negation flips are rejected, the unsupported topic abstains, and no
    # not_supported claim is falsely verified.
    rows = {row["id"]: row for row in verification["per_claim"]}
    for claim_id in ("c06", "c07", "c10", "c11"):
        assert rows[claim_id]["predicted"] == "not_supported"
    assert verification["false_verification_rate"] == 0.0


def test_markdown_report_contains_metric_tables(results):
    report = format_markdown_report(results)
    assert "| Path | Recall@1 | Recall@5 | Recall@10 | MRR |" in report
    assert "False-verification rate" in report
    assert "publication_allowed=false" in report
    assert "neural embedding executed: false" in report
