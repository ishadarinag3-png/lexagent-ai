"""Sprint09 Lane C legal backlog: matrix integrity, counts, provenance, no publication."""
import csv, hashlib, json
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
D = ROOT / "data/sprint09_legal"
M = json.loads((D / "adjudication_sprint09.json").read_text())
PREV = json.loads((ROOT / "data/pilot500_sprint08/adjudication_sprint08.json").read_text())
EV = json.loads((D / "evidence_sprint09.json").read_text())
COR = json.loads((D / "corrections_status_sprint09.json").read_text())
VALID = {"supported","partially-supported","awaiting-human-review","contradicted","outdated"}

def test_counts_and_movement():
    assert M["total"] == 500 and len(M["claims"]) == 500 and M["head"] == "25d05cc"
    assert M["counts_before"] == PREV["counts_after"] == {"supported":14,"partially-supported":290,"awaiting-human-review":192,"contradicted":2,"outdated":2}
    assert M["counts_after"] == {"supported":14,"partially-supported":308,"awaiting-human-review":171,"contradicted":2,"outdated":5}
    assert sum(M["counts_after"].values()) == 500
    actual = Counter(c["classification_sprint09"] for c in M["claims"])
    assert {k: actual.get(k,0) for k in M["counts_after"]} == M["counts_after"]
    assert M["counts_after"]["supported"] == M["counts_before"]["supported"]  # anchor never promotes

def test_moves_exact():
    changed = [c["claim_id"] for c in M["claims"] if c["classification_before_sprint09"] != c["classification_sprint09"]]
    assert sorted(changed) == sorted(M["moved_claim_ids"]) and M["moved_count"] == 21
    assert len(M["moved_to_partial_ids"]) == 18 and len(M["moved_to_outdated_ids"]) == 3
    by = {c["claim_id"]: c for c in M["claims"]}
    for cid in M["moved_claim_ids"]:
        assert by[cid]["classification_before_sprint09"] == "awaiting-human-review"
        assert by[cid]["evidence_anchor_sprint09"]
    for cid in M["moved_to_partial_ids"]: assert by[cid]["classification_sprint09"] == "partially-supported"
    for cid in M["moved_to_outdated_ids"]: assert by[cid]["classification_sprint09"] == "outdated"
    assert M["partial_additional_anchor_count"] == len(M["partial_additional_anchor_ids"]) == 7
    for cid in M["partial_additional_anchor_ids"]:
        assert by[cid]["classification_before_sprint09"] == by[cid]["classification_sprint09"] == "partially-supported"
        assert by[cid]["evidence_anchor_sprint09"]

def test_originals_preserved():
    assert [c["claim_id"] for c in M["claims"]] == [c["claim_id"] for c in PREV["claims"]]
    for new, old in zip(M["claims"], PREV["claims"]):
        assert new["verbatim_text"] == old["verbatim_text"]
        assert new["classification_before_sprint09"] == old["classification_sprint08"]
        assert new["classification_sprint09"] in VALID

def test_no_publication_gate0():
    for obj in (M, EV, COR):
        assert obj["publication_allowed"] is False and obj["gate0_status"] == "OPEN" and obj["level_a_count"] == 0
    for c in M["claims"]:
        assert c["publication_allowed"] is False and c["level_a"] is False and c["human_review_required"] is True

def test_provenance_hashes_no_india_code():
    sources = EV["sources"]
    for sid, s in sources.items():
        assert "indiacode" not in s["url"].lower(), sid
        assert s["retrieval_date"] in ("2027-01-02",)  # repo-reused keep original 2027-01-02 too
        for anchor, text in s["anchors"].items():
            assert s["excerpt_sha256"][anchor] == hashlib.sha256(text.encode()).hexdigest(), (sid, anchor)
    anchored = 0
    for c in M["claims"]:
        for a in (c["evidence_anchor_sprint09"] or []):
            anchored += 1
            s = sources[a["source_id"]]
            assert a["url"] == s["url"] and a["retrieval_date"] == s["retrieval_date"]
            for anchor in a["anchors"]:
                assert anchor in s["anchors"] and a["excerpt_sha256"][anchor] == s["excerpt_sha256"][anchor]
    assert anchored >= M["moved_count"] + M["partial_additional_anchor_count"]

def test_fee_and_blocked_recorded():
    assert EV["fee_recheck"]["result"] == "not-located"
    assert any("Special Marriage" in x for x in EV["not_located_attempts"])
    assert any("Punjab Land Revenue" in x for x in EV["not_located_attempts"])

def test_corrections_third_pass():
    assert COR["counts"] == {"confirm":9,"revise":2,"withdraw":0,"total_draft_corrections_rechecked":11,
                             "new_draft_corrections_sprint09":3,"total_draft_corrections":14}
    assert len(COR["corrections"]) == 11 and len(COR["new_draft_corrections"]) == 3
    for c in COR["corrections"] + COR["new_draft_corrections"]:
        assert c["status"] == "draft-only-human-review-required-never-auto-publish"
        assert c["publication_allowed"] is False and c["draft_correction_sprint09"]

def test_csv_matches():
    with open(D / "adjudication_sprint09.csv", newline="") as f: rows = list(csv.DictReader(f))
    assert len(rows) == 500
    for row, c in zip(rows, M["claims"]):
        assert row["claim_id"] == c["claim_id"]
        assert row["classification_sprint09"] == c["classification_sprint09"]
        assert row["publication_allowed"] == "False" and row["level_a"] == "False"
