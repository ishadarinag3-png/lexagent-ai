import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CLAIMS = [json.loads(l) for l in (ROOT / "data/pilot100/claims.jsonl").read_text().splitlines() if l.strip()]
EVIDENCE = json.loads((ROOT / "data/pilot100/evidence_sprint04.json").read_text())
RECORDS = EVIDENCE["records"]
CLASSIFICATIONS = {"supported", "contradicted", "outdated", "partially-supported",
                   "unsupported", "awaiting-human-review"}
TIERS = {"primary-located", "ledger-only", "not-located"}


def test_100_claims_unique_and_matching():
    assert len(RECORDS) == 100
    assert len({r["claim_id"] for r in RECORDS}) == 100
    assert [r["claim_id"] for r in RECORDS] == [c["claim_id"] for c in CLAIMS]


def test_verbatim_exact_match():
    by_id = {c["claim_id"]: c for c in CLAIMS}
    for r in RECORDS:
        assert r["verbatim"] == by_id[r["claim_id"]]["verbatim_text"], r["claim_id"]


def test_enums_and_publication_false():
    assert EVIDENCE["publication_allowed"] is False
    assert EVIDENCE["gate0_status"] == "OPEN"
    assert EVIDENCE["level_a_count"] == 0
    for r in RECORDS:
        assert r["classification"] in CLASSIFICATIONS, r["claim_id"]
        assert r["evidence_tier"] in TIERS, r["claim_id"]
        assert r["publication_allowed"] is False
        assert r["level_a"] is False
        assert r["gate0_status"] == "OPEN"
        assert r["human_review_required"] is True
        assert r["rationale"]


def test_corrections_require_primary_evidence():
    for r in RECORDS:
        if r["draft_correction_or_null"] is not None:
            assert r["evidence_tier"] == "primary-located", r["claim_id"]
            assert any(s.get("authority") == "primary" for s in r["sources"]), r["claim_id"]


def test_source_records_complete():
    for r in RECORDS:
        if r["evidence_tier"] == "primary-located":
            assert any(s.get("authority") == "primary" for s in r["sources"]), r["claim_id"]
        for s in r["sources"]:
            assert s["identity"] and s["publisher"] and s["anchor"]
            assert s["retrieval_date"] == "2027-01-02"
            assert "excerpt" in s["hash_or_excerpt_hash_scope"]
            assert "url" in s  # may be None where direct primary PDF not located; disclosed in publisher/rationale
