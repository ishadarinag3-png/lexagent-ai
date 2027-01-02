"""Sprint08 Lane A backlog adjudication: matrix integrity, counts, provenance, no publication."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D08 = ROOT / "data/pilot500_sprint08"
MATRIX = json.loads((D08 / "adjudication_sprint08.json").read_text())
PREV = json.loads((ROOT / "data/pilot500_sprint07/adjudication_sprint07.json").read_text())
EVIDENCE = json.loads((D08 / "evidence_sprint08.json").read_text())
CORRECTIONS = json.loads((D08 / "corrections_status_sprint08.json").read_text())
VALID = {"supported", "partially-supported", "awaiting-human-review", "contradicted", "outdated"}


def test_counts_before_after_and_movement():
    assert MATRIX["total"] == 500 and len(MATRIX["claims"]) == 500
    assert MATRIX["counts_before"] == PREV["counts_after"]
    assert MATRIX["counts_before"] == {"supported": 14, "partially-supported": 247,
        "awaiting-human-review": 235, "contradicted": 2, "outdated": 2}
    assert MATRIX["counts_after"] == {"supported": 14, "partially-supported": 290,
        "awaiting-human-review": 192, "contradicted": 2, "outdated": 2}
    assert sum(MATRIX["counts_after"].values()) == 500
    actual = Counter(c["classification_sprint08"] for c in MATRIX["claims"])
    assert {k: actual.get(k, 0) for k in MATRIX["counts_after"]} == MATRIX["counts_after"]


def test_moved_exactly_awaiting_to_partial_no_promotion_no_demotion():
    changed = [c["claim_id"] for c in MATRIX["claims"]
               if c["classification_before_sprint08"] != c["classification_sprint08"]]
    assert changed == MATRIX["moved_claim_ids"]
    assert MATRIX["moved_count"] == len(changed) == 43
    for c in MATRIX["claims"]:
        assert c["classification_sprint08"] in VALID
        if c["claim_id"] in MATRIX["moved_claim_ids"]:
            assert c["classification_before_sprint08"] == "awaiting-human-review"
            assert c["classification_sprint08"] == "partially-supported"
            assert c["evidence_anchor_sprint08"] is not None
    # anchor match never earns supported
    assert MATRIX["counts_after"]["supported"] == MATRIX["counts_before"]["supported"] == 14
    partial = MATRIX["partial_additional_anchor_ids"]
    assert MATRIX["partial_additional_anchor_count"] == len(partial) == 38
    by_id = {c["claim_id"]: c for c in MATRIX["claims"]}
    for cid in partial:
        assert by_id[cid]["classification_before_sprint08"] == "partially-supported"
        assert by_id[cid]["classification_sprint08"] == "partially-supported"


def test_originals_preserved_verbatim_order_ids():
    assert [c["claim_id"] for c in MATRIX["claims"]] == [c["claim_id"] for c in PREV["claims"]]
    for new, old in zip(MATRIX["claims"], PREV["claims"]):
        assert new["verbatim_text"] == old["verbatim_text"]
        assert new["classification_before_sprint08"] == old["classification_sprint07"]


def test_no_publication_gate0_level_a():
    assert MATRIX["publication_allowed"] is False
    assert MATRIX["gate0_status"] == "OPEN"
    assert MATRIX["level_a_count"] == 0
    for c in MATRIX["claims"]:
        assert c["publication_allowed"] is False
        assert c["level_a"] is False
        assert c["human_review_required"] is True
    assert EVIDENCE["publication_allowed"] is False and EVIDENCE["gate0_status"] == "OPEN"
    assert EVIDENCE["level_a_count"] == 0
    assert CORRECTIONS["publication_allowed"] is False and CORRECTIONS["gate0_status"] == "OPEN"
    assert CORRECTIONS["level_a_count"] == 0


def test_anchor_provenance_hashes_match_evidence():
    sources = EVIDENCE["sources"]
    for sid, s in sources.items():
        assert "indiacode" not in s["url"].lower(), sid  # India Code not automated-fetched
        assert s["retrieval_date"] == "2027-01-02"
        for anchor, text in s["anchors"].items():
            assert s["excerpt_sha256"][anchor] == hashlib.sha256(text.encode()).hexdigest()
    anchored = 0
    for c in MATRIX["claims"]:
        a = c["evidence_anchor_sprint08"]
        if a is None:
            continue
        anchored += 1
        s = sources[a["source_id"]]
        assert a["url"] == s["url"] and a["retrieval_date"] == s["retrieval_date"]
        for anchor in a["anchors"]:
            assert anchor in s["anchors"]
            assert a["excerpt_sha256"][anchor] == s["excerpt_sha256"][anchor]
    assert anchored == MATRIX["moved_count"] + MATRIX["partial_additional_anchor_count"]


def test_fee_recheck_not_located_no_figures():
    assert EVIDENCE["fee_recheck"]["result"] == "not-located"
    assert EVIDENCE["not_located_attempts"]


def test_corrections_second_pass_all_11_draft_only():
    assert CORRECTIONS["counts"] == {"confirm": 7, "revise": 4, "withdraw": 0,
                                      "total_draft_corrections": 11}
    assert len(CORRECTIONS["corrections"]) == 11
    for c in CORRECTIONS["corrections"]:
        assert c["sprint08_verdict"] in ("confirm", "revise", "withdraw")
        assert c["status"] == "draft-only-human-review-required-never-auto-publish"
        assert c["publication_allowed"] is False
        assert c["draft_correction_sprint08"]


def test_csv_matches_json():
    with open(D08 / "adjudication_sprint08.csv", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 500
    for row, c in zip(rows, MATRIX["claims"]):
        assert row["claim_id"] == c["claim_id"]
        assert row["classification_before_sprint08"] == c["classification_before_sprint08"]
        assert row["classification_sprint08"] == c["classification_sprint08"]
        assert row["publication_allowed"] == "False" and row["level_a"] == "False"
