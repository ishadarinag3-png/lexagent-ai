"""Sprint07 offline review package tests (Lane E). Offline, Rs0."""
import csv
import importlib.util
import io
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location(
    "review_package_sprint07", ROOT / "scripts/review_package_sprint07.py")
pkg = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pkg)


def _payload():
    return pkg.build_payload(pkg.load_review_claims())


def test_batches_of_25_cover_500_once():
    p = _payload()
    assert p["total"] == 500
    assert len(p["batches"]) == 20
    assert all(b["size"] == 25 for b in p["batches"])
    ids = [i["claim_id"] for b in p["batches"] for i in b["items"]]
    assert len(ids) == len(set(ids)) == 500
    assert [i["position"] for b in p["batches"] for i in b["items"]] == list(range(1, 501))


def test_priority_urgent_corrections_awaiting_partial_supported():
    items = [i for b in _payload()["batches"] for i in b["items"]]
    # urgent first, contradicted before outdated
    assert [i["claim_id"] for i in items[:3]] == [
        "P500-CH76-18", "P500-CH78-04", "P500-CH78-08"]
    # remaining draft corrections next (7 partial-with-correction)
    assert all(i["proposed_correction"] for i in items[:10])
    assert not any(i["proposed_correction"] for i in items[10:])
    # then awaiting by chapter, then partial, then supported
    rest = [i["classification"] for i in items[10:]]
    order = {"awaiting-human-review": 0, "partially-supported": 1, "supported": 2}
    assert [order[c] for c in rest] == sorted(order[c] for c in rest)
    awaiting = [i for i in items if i["classification"] == "awaiting-human-review"]
    assert [i["chapter"] for i in awaiting] == sorted(i["chapter"] for i in awaiting)


def test_queue_counts_snapshot():
    assert _payload()["queues"] == {"urgent": 3, "awaiting": 340,
                                    "partial": 143, "supported": 14}


def test_every_item_fields_blank_decisions_no_publish():
    for b in _payload()["batches"]:
        for i in b["items"]:
            assert i["original_text"]
            assert i["uncertainty_label_en"] and i["uncertainty_label_pa"]
            assert i["explanation_pa"]
            assert "pending Sim sign-off" in i["explanation_pa_source"]
            assert i["decision"] == i["reviewer"] == i["decision_note"] == ""
            assert i["publication_allowed"] is False
            assert i["approve_is_not_publish"] is True
            # evidence present or gap explicitly stated, never silent
            assert i["primary_evidence"] or i["evidence_gap"]


def test_gate0_summary_unsent_and_decisions_owed():
    g = pkg.GATE0
    assert g["status"] == "OPEN" and g["level_a"] == 0
    assert g["publication_allowed"] is False
    assert len(g["permission_drafts"]) == 5
    assert all(d["status"] == "DRAFT — UNSENT" for d in g["permission_drafts"])
    assert len(g["counsel_questions"]) == 14
    assert g["counsel_questions"][0].startswith("Q01")
    assert g["counsel_questions"][-1].startswith("Q14")
    assert g["decisions_owed_en"] and g["summary_en"] and g["summary_pa"]
    md = pkg.gate0_markdown()
    assert "UNSENT" in md and "approve != publish" in md and "Gate 0 OPEN" in md


def test_zip_contents_standalone_no_external_calls(tmp_path):
    out = tmp_path / "pkg.zip"
    m = pkg.build_package(out, tmp_path / "data")
    assert m["total"] == 500 and m["zip_bytes"] > 0
    with zipfile.ZipFile(out) as z:
        names = z.namelist()
        for required in ("index.html", "review-data.json", "manifest.json",
                         "gate0-summary.md", "README.md",
                         "decisions-template.csv",
                         "batches/batch-01.json", "batches/batch-01.csv",
                         "batches/batch-20.json", "batches/batch-20.csv"):
            assert required in names, required
        assert len([n for n in names if n.startswith("batches/")]) == 40
        index = z.read("index.html").decode("utf-8")
        data = json.loads(z.read("review-data.json"))
        rows = list(csv.DictReader(io.StringIO(
            z.read("decisions-template.csv").decode("utf-8"))))
    assert data["publication_allowed"] is False
    assert data["snapshot_head"] == "bfba072"
    assert len(rows) == 500
    assert all(r["decision"] == "" and r["publication_allowed"] == "false"
               for r in rows)
    # standalone / offline: no external assets or network calls in the page
    for forbidden in ("<script src", "<link", "fetch(", "XMLHttpRequest",
                      "@import", "url(http"):
        assert forbidden not in index, forbidden
    assert "375px" in index and "Large font" in index
    assert "Approve != publish" in index
    assert "UNSENT" in index
    # no secrets embedded
    for secret in ("GEMINI_API_KEY", "api_key", "Bearer ", "password"):
        assert secret not in index
    assert (tmp_path / "data/manifest.json").is_file()
