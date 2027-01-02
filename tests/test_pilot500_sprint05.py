import json, os, re
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT.parents[1]  # ~/workspace
RECS = [json.loads(l) for l in (ROOT / "data/pilot500/claims.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
MANIFEST = json.loads((ROOT / "data/pilot500/manifest.json").read_text(encoding="utf-8"))
RECHECK = json.loads((ROOT / "data/pilot500/recheck_sprint05.json").read_text(encoding="utf-8"))
CLASSES = {"supported", "partially-supported", "contradicted", "outdated", "unsupported", "awaiting-human-review"}
TIERS = {"primary-located", "ledger-only", "not-located"}


def test_counts_and_uniqueness():
    assert len(RECS) == 500 == MANIFEST["total"]
    assert len({r["claim_id"] for r in RECS}) == 500
    assert Counter(r["chapter"] for r in RECS) == {65: 100, 75: 100, 76: 100, 77: 100, 78: 100}
    assert Counter(r["origin"] for r in RECS) == {"pilot100-carried-forward": 100, "sprint05-expansion": 400}
    norm = [re.sub(r"\s+", " ", r["verbatim_text"]).strip().lower() for r in RECS]
    assert len(set(norm)) == 500  # deduped


def test_schema_enums_and_gates():
    for r in RECS:
        assert r["classification"] in CLASSES
        assert r["evidence_tier"] in TIERS
        assert r["language"] in {"en", "pa"}
        assert r["publication_allowed"] is False
        assert r["level_a"] is False
        assert r["gate0_status"] == "OPEN"
        assert r["human_review_required"] is True
        assert r["source_file"] and isinstance(r["line_number"], int) and r["line_number"] >= 1
        assert r["verbatim_text"].strip()
        assert isinstance(r["evidence_anchors"], list)
    assert MANIFEST["publication_allowed"] is False and MANIFEST["level_a_count"] == 0


def test_classification_counts():
    c = Counter(r["classification"] for r in RECS)
    assert c == {"supported": 14, "partially-supported": 61, "contradicted": 1,
                 "outdated": 2, "awaiting-human-review": 422}
    new = [r for r in RECS if r["origin"] == "sprint05-expansion"]
    assert all(r["classification"] == "awaiting-human-review" for r in new)
    assert all(r["draft_correction_or_null"] is None for r in new)


def test_pilot100_carryforward_exact():
    p100 = {json.loads(l)["claim_id"]: json.loads(l)
            for l in (ROOT / "data/pilot100/claims.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()}
    carried = [r for r in RECS if r["origin"] == "pilot100-carried-forward"]
    assert {r["pilot100_claim_id"] for r in carried} == set(p100)
    for r in carried:
        assert r["verbatim_text"] == p100[r["pilot100_claim_id"]]["verbatim_text"]
    delta = [r for r in carried if r["classification"] != r["classification_sprint04"]]
    assert [r["pilot100_claim_id"] for r in delta] == ["P100-CH76-07"]
    assert delta[0]["classification"] == "supported" and delta[0]["evidence_tier"] == "primary-located"


def test_verbatim_vs_manuscript_lines():
    cache = {}
    checked = 0
    for r in RECS:
        p = WS / r["source_file"]
        if not p.exists():
            continue
        if r["source_file"] not in cache:
            cache[r["source_file"]] = p.read_text(encoding="utf-8").splitlines()
        lines = cache[r["source_file"]]
        # verbatim is the stripped manuscript line (pilot100 multi-line spans excluded)
        if r["line_end"] == r["line_number"]:
            assert lines[r["line_number"] - 1].strip() == r["verbatim_text"].strip(), r["claim_id"]
            checked += 1
    if checked == 0:
        # Manuscripts are owner-local draft material, not committed to this repo;
        # CI cannot re-verify verbatim lines. Manifest source hashes pin the
        # exact manuscript bytes checked locally (>=490 lines, Sprint 05 lane A).
        assert len(MANIFEST["source_sha256"]) == 5
        pytest.skip("manuscripts not present in this checkout (owner-local); "
                    "verbatim verified locally, source_sha256 in manifest")
    assert checked >= 490


def test_recheck_verdicts():
    v = RECHECK["verdicts"]
    assert len(v) == 10
    assert Counter(x["verdict"] for x in v) == {"confirm": 6, "revise": 4}
    assert RECHECK["counts"] == {"confirm": 6, "revise": 4, "withdraw": 0}
    assert RECHECK["publication_allowed"] is False
