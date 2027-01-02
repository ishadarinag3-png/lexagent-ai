"""Sprint10 Lane D: isolated read-only Civil adapter + package generator.

Offline, Rs.0, publication_allowed=false, Gate 0 OPEN, Level A 0.
Manuscript E2E runs against the owner-authorized local Ch65/75-78 compiled
manuscripts when present (skipped in CI without them); synthetic fixtures
cover the same paths deterministically.
"""
import csv, hashlib, io, json, sys, zipfile
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT)); sys.path.insert(0, str(ROOT / "scripts"))
from lexagent import civil_adapter as ca
import review_package_sprint08 as rp

WORKSPACE = Path.home() / "workspace"
HAS_MANUSCRIPTS = all((WORKSPACE / rel).is_file()
                      for rel in ca.MANUSCRIPT_RELATIVE.values())


def _fake_snapshot():
    return {"sprint": 10, "adjudication_path": "fake", "corrections": {
                "C2": {"claim_id": "C2", "draft_correction_sprint10": "fix two",
                       "sprint10_verdict": "confirm"}},
            "claims": [
                {"claim_id": "C1", "chapter": 65, "language": "en",
                 "verbatim_text": "Alpha paragraph text.", "source_file": "x.md",
                 "line_number": 3, "classification_sprint10": "contradicted",
                 "evidence_anchor": {"source_id": "S1", "anchors": ["s.1"],
                                     "url": "https://example.gov.in/a"},
                 "evidence_anchor_sprint10": [{"source_id": "S2", "anchors": ["s.2"],
                                               "url": "https://example.gov.in/b"}],
                 "draft_correction_or_null": "fix one"},
                {"claim_id": "C2", "chapter": 65, "language": "pa",
                 "verbatim_text": "Beta missing text.", "source_file": "x.md",
                 "line_number": 9, "classification_sprint10": "awaiting-human-review",
                 "draft_correction_or_null": None},
                {"claim_id": "C3", "chapter": 65, "language": "en",
                 "verbatim_text": "Gamma drifted text.", "source_file": "x.md",
                 "line_number": 1, "classification_sprint10": "partially-supported",
                 "draft_correction_or_null": None}],
            "gate0_status": "OPEN", "level_a": 0, "publication_allowed": False,
            "approve_is_not_publish": True}


def _fake_root(tmp_path):
    rel = ca.MANUSCRIPT_RELATIVE[65]
    path = tmp_path / rel
    path.parent.mkdir(parents=True)
    path.write_text("# Ch65\n\nAlpha paragraph text.\n\nGamma drifted text.\n",
                    encoding="utf-8")
    return path


def test_snapshot_fail_closed_and_counts():
    snap = ca.load_snapshot()
    assert snap["sprint"] >= 9 and len(snap["claims"]) == 500
    assert Counter(c["chapter"] for c in snap["claims"]) == {
        65: 100, 75: 100, 76: 100, 77: 100, 78: 100}
    assert snap["publication_allowed"] is False and snap["level_a"] == 0
    assert snap["gate0_status"] == "OPEN"


def test_unauthorized_chapter_and_publish_refused(tmp_path):
    with pytest.raises(ca.CivilAdapterError):
        ca.manuscript_path(79, tmp_path)
    with pytest.raises(ca.CivilAdapterError):
        ca.manuscript_path(65, tmp_path)  # missing manuscript
    with pytest.raises(ca.CivilAdapterError):
        ca.validate_decision("C1", "publish", reviewer="x")
    rec = ca.validate_decision("C1", "approve", reviewer="Babbu")
    assert rec["publication_allowed"] is False and rec["published"] is False
    assert rec["approve_is_not_publish"] is True and rec["persisted"] is False


def test_normalize_anchors_cumulative_dict_and_list():
    claim = _fake_snapshot()["claims"][0]
    anchors = ca.normalize_anchors(claim)
    assert [a["identity"] for a in anchors] == ["S1", "S2"]  # list form kept
    assert ca.normalize_anchors({"evidence_anchor": None}) == []


def test_verify_chapter_synthetic_discrepancies_and_readonly(tmp_path):
    path = _fake_root(tmp_path)
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    report = ca.verify_chapter(65, tmp_path, _fake_snapshot())
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before  # read-only
    assert report["total_claims"] == 3 and report["located_exact"] == 2
    kinds = {(d["claim_id"], d["kind"]) for d in report["discrepancies"]}
    assert ("C1", "classification-contradicted") in kinds
    assert ("C2", "verbatim-not-located") in kinds
    assert ("C2", "correction-missing-evidence") in kinds
    assert ("C3", "line-drift") in kinds
    c1, c2 = report["items"][0], report["items"][1]
    assert c1["paragraph_evidence"]["paragraph"]["line_start"] == 3
    assert c1["draft_correction"]["traceability"].startswith("evidence-linked:")
    assert "MISSING-EVIDENCE WARNING" in c2["draft_correction"]["missing_evidence_warning"]
    assert all(i["human_review"]["decision"] == "" for i in report["items"])
    assert report["publication_allowed"] is False and report["website_touched"] is False


def test_adapter_isolation_no_network_or_write_paths():
    src = (ROOT / "lexagent/civil_adapter.py").read_text(encoding="utf-8")
    for forbidden in ("import requests", "urllib", "socket", "write_text",
                      "write_bytes", "from lexagent.api", "import lexagent.api",
                      "frontend/", "index.html"):
        assert forbidden not in src, forbidden


@pytest.mark.skipif(not HAS_MANUSCRIPTS, reason="authorized manuscripts not present")
def test_local_e2e_authorized_manuscripts_readonly():
    before = {c: hashlib.sha256((WORKSPACE / rel).read_bytes()).hexdigest()
              for c, rel in ca.MANUSCRIPT_RELATIVE.items()}
    report = ca.run_local_e2e(WORKSPACE)
    after = {c: hashlib.sha256((WORKSPACE / rel).read_bytes()).hexdigest()
             for c, rel in ca.MANUSCRIPT_RELATIVE.items()}
    assert before == after  # manuscripts untouched
    assert report["total_claims"] == 500 and sum(report["counts"].values()) == 500
    assert report["located_exact"] >= 490
    assert report["draft_corrections"] >= 11
    assert report["publication_allowed"] is False and report["level_a"] == 0
    assert report["gate0_status"] == "OPEN" and report["live_api_calls"] == 0
    assert report["website_touched"] is False and report["read_only"] is True
    queue = ca.human_review_queue(ca.AUTHORIZED_CHAPTERS, WORKSPACE)
    assert len(queue) == 500
    assert queue[0]["classification"] in ("contradicted", "outdated")
    assert all(q["human_review"]["decision"] == "" for q in queue)
    for q in queue:
        corr = q["draft_correction"]
        if corr:
            assert corr["traceability"]  # evidence-linked or explicit warning
            assert bool(corr["evidence_identities"]) != bool(corr["missing_evidence_warning"])


# --- review package generator (coordinator regenerates final zip) ---

def test_package_corrections_traceable_or_warning():
    for snap in ("sprint08", "latest"):
        items = rp.load_items(snap)
        assert len(items) == 500
        assert all(i["decision"] == "" and i["publication_allowed"] is False
                   and i["approve_is_not_publish"] is True for i in items)
        for i in items:
            if i["proposed_correction"]:
                assert i["correction_traceability"]
                assert bool(i["primary_evidence"]) != bool(i["missing_evidence_warning"])
                if i["missing_evidence_warning"]:
                    assert "MISSING-EVIDENCE WARNING" in i["missing_evidence_warning"]


def test_package_manifest_xss_csv_gate0_and_approve_not_publish(tmp_path):
    out = tmp_path / "pkg.zip"
    m = rp.build(out, tmp_path / "data", snapshot="latest")
    assert m["total"] == 500 and m["gate0_status"] == "OPEN"
    assert m["publication_allowed"] is False and m["approve_is_not_publish"] is True
    assert m["corrections"] == (m["corrections_evidence_linked"]
                                + m["corrections_missing_evidence"])
    assert m["zip_sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
    with zipfile.ZipFile(out) as z:
        man = json.loads(z.read("manifest.json"))
        for name, digest in man["file_sha256"].items():
            assert hashlib.sha256(z.read(name)).hexdigest() == digest, name
        gate0 = z.read("gate0-summary.md").decode()
        assert "bfba072" not in gate0 and "Gate 0 OPEN" in gate0
        assert f"Sprint{m['sprint']:02d}" in gate0
        page = z.read("index.html").decode()
        assert "&quot;" in page and "&#39;" in page and "safeUrl" in page
        assert "javascript:" not in page
        assert f"Sprint{m['sprint']:02d}" in page
        assert "MISSING-EVIDENCE WARNING" in z.read("review-data.json").decode()
        rows = list(csv.DictReader(io.StringIO(
            z.read("decisions-template.csv").decode())))
        assert len(rows) == 500
        assert all(r["decision"] == "" and r["publication_allowed"] == "false"
                   for r in rows)
        assert any("MISSING-EVIDENCE WARNING" in r["missing_evidence_warning"]
                   for r in rows)
    # CSV formula-injection guard, incl. leading-space/tab forms.
    for evil in ("=1+1", "+x", "-x", "@x", " @x", "\t=x"):
        assert rp._csv_safe(evil).startswith("'"), evil
    # Sprint06 historical builder JS CSV guard (P2-3 residual).
    src06 = (ROOT / "lexagent/review_package_sprint06.py").read_text(encoding="utf-8")
    assert "csvCell" in src06
