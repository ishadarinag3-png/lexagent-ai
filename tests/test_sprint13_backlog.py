"""Sprint13 Lane D: taxonomy, denominators, evidence moves, no publication.

Run: env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY \
  .venv/bin/python -m pytest tests/test_sprint13_backlog.py -q
"""
import hashlib
import json
from collections import Counter
from pathlib import Path

from lexagent.backlog_sprint13 import (
    ADDITIONAL_ANCHOR_CANDIDATES, BASELINE_COUNTS, BENCHMARK_AWAITING_FORM_TRIAGE,
    BLOCKED_ATTEMPTS, DRAFT_CORRECTIONS_SPRINT13, MOVES, NON_PROPOSITIONAL,
    SOURCES, TAXONOMY, TOTAL, classify_entries, classify_form,
    counts_after_moves, render_per_entry_markdown, summarize,
)

ROOT = Path(__file__).resolve().parents[1]
MATRIX = json.loads(
    (ROOT / "data/sprint10_legal/adjudication_sprint10.json").read_text())
ENTRIES = classify_entries(MATRIX["claims"])
SUMMARY = summarize(ENTRIES)


def test_baseline_counts_match_sprint10_matrix():
    assert MATRIX["total"] == TOTAL == 500
    assert MATRIX["counts_after"] == BASELINE_COUNTS
    actual = Counter(c["classification_sprint10"] for c in MATRIX["claims"])
    assert {k: actual.get(k, 0) for k in BASELINE_COUNTS} == BASELINE_COUNTS
    assert sum(BENCHMARK_AWAITING_FORM_TRIAGE.values()) == 162


def test_per_entry_list_complete_no_deletion_originals_kept():
    assert len(ENTRIES) == 500
    assert [e["claim_id"] for e in ENTRIES] == \
        [c["claim_id"] for c in MATRIX["claims"]]
    for entry, claim in zip(ENTRIES, MATRIX["claims"]):
        assert entry["classification_sprint10"] == \
            claim["classification_sprint10"]
        assert entry["form_class_sprint13"] in TAXONOMY
        assert entry["non_propositional"] == \
            (entry["form_class_sprint13"] in NON_PROPOSITIONAL)
        assert entry["publication_allowed"] is False
        assert entry["level_a"] is False
        assert entry["human_review_required"] is True
    table = render_per_entry_markdown(ENTRIES)
    assert table.count("\n") == 502  # header + separator + 500 rows


def test_both_denominators_reported_no_percentage_gaming():
    assert SUMMARY["original_denominator"] == 500
    assert SUMMARY["substantive_denominator"] == \
        500 - SUMMARY["non_propositional_total"]
    assert SUMMARY["awaiting_total"] == 162
    assert SUMMARY["awaiting_substantive"] == \
        162 - SUMMARY["awaiting_non_propositional"]
    # Benchmark heuristic was ~98/162 non-propositional awaiting; the
    # deterministic recount must land in a sane band, and its exact value
    # (printed by the test run) is the quotable number, not ~98.
    assert 70 <= SUMMARY["awaiting_non_propositional"] <= 125, SUMMARY
    assert "headline forever" in SUMMARY["rule"]


def test_classifier_form_examples():
    assert classify_form("Copying rule: not located.")[0] == \
        "gap-statement-not-located-or-fee-form"
    assert classify_form("ਪ੍ਰਸ਼ਨ 4: ਧਾਰਾ 6 ਕਿਵੇਂ ਲਾਗੂ ਹੁੰਦੀ ਹੈ?")[0] == \
        "mcq-question-assessment"
    assert classify_form("Specimen plaint: That the plaintiff...")[0] == \
        "specimen-template-checklist"
    assert classify_form(
        "The Registrar shall retain the sealed cover in his fireproof "
        "box under section 43(2) of the Registration Act, 1908.")[0] == \
        "substantive-proposition"
    # Long law-asserting entry under a label stays substantive.
    long_text = "Practice guidance: " + ("section 63 requires attestation "
                                        "by two witnesses. " * 30)
    assert classify_form(long_text)[0] == "substantive-proposition"


def test_exact_count_movement_no_promotion_to_supported():
    after = counts_after_moves()
    assert after == {"supported": 14, "partially-supported": 318,
                     "awaiting-human-review": 160, "contradicted": 2,
                     "outdated": 6}
    assert after["supported"] == BASELINE_COUNTS["supported"] == 14
    by_id = {c["claim_id"]: c for c in MATRIX["claims"]}
    for move in MOVES:
        assert by_id[move["claim_id"]]["classification_sprint10"] == \
            move["from"] == "awaiting-human-review"
        assert move["to"] in ("partially-supported", "outdated")
        source = SOURCES[move["source_id"]]
        for anchor in move["anchors"]:
            assert anchor in source["anchors"]
    for cid in ADDITIONAL_ANCHOR_CANDIDATES:
        assert cid in by_id  # anchor only; classification unchanged


def test_sources_official_no_india_code_hashes_match():
    for sid, source in SOURCES.items():
        assert "indiacode" not in source["url"].lower(), sid
        assert source["retrieval_date"] == "2027-01-02"
        for anchor, text in source["anchors"].items():
            assert source["excerpt_sha256"][anchor] == \
                hashlib.sha256(text.encode()).hexdigest()
    assert BLOCKED_ATTEMPTS  # honest abstains recorded


def test_draft_corrections_draft_only_no_publication():
    assert len(DRAFT_CORRECTIONS_SPRINT13) == 3
    kinds = {c["kind"] for c in DRAFT_CORRECTIONS_SPRINT13}
    assert "new-draft-correction" in kinds
    for correction in DRAFT_CORRECTIONS_SPRINT13:
        assert correction["status"] == \
            "draft-only-human-review-required-never-auto-publish"
        assert correction["publication_allowed"] is False
    assert MATRIX["publication_allowed"] is False
    assert MATRIX["gate0_status"] == "OPEN"
    assert MATRIX["level_a_count"] == 0
