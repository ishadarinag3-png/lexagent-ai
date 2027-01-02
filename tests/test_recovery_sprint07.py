import csv
import hashlib
import json
from collections import Counter
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT.parents[1]  # ~/workspace
DATA = ROOT / "data/recovery_sprint07"
INV = json.loads((DATA / "recovery_inventory.json").read_text(encoding="utf-8"))
MANIFEST = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
DOC = (ROOT / "docs/CIVIL-RECOVERY-INVENTORY-SPRINT07.md").read_text(encoding="utf-8")
CLASSES = {"completed_extraction", "incomplete", "outline_only", "missing"}


def test_schema_and_gates():
    assert INV["schema_version"] == 1 and INV["sprint"] == "07" and INV["lane"] == "A"
    assert INV["publication_allowed"] is False
    assert INV["gate0_status"] == "OPEN" and INV["level_a_count"] == 0
    assert INV["manuscripts_copied_into_repo"] is False
    assert "stopped 2027-01-01" in INV["civil_loop_status"]
    assert "no Gemini generation" in INV["civil_loop_status"]
    assert MANIFEST["publication_allowed"] is False
    assert {s["id"] for s in INV["sources"]} == {
        "local_civil", "local_legal_practice", "local_goals",
        "google_drive_extraction_folder", "google_drive_other_civil_folders",
        "github_civil_draft_branch"}
    assert all(s["access"].startswith("read-ok") for s in INV["sources"])


def test_denominators():
    d = INV["denominators"]
    assert d["phases"] == 14 and d["chapters"] == 118
    assert d["installments"] == 118 * 4 == 472
    assert len(d["confirmation"]) == 3
    phases = INV["planned_phases"]
    assert [p["phase"] for p in phases] == list(range(7, 21))
    assert sum(p["chapter_count"] for p in phases) == 118
    all_ch = [c for p in phases for c in p["chapters"]]
    assert len(all_ch) == len(set(all_ch)) == 118
    assert INV["eligible_unique_claims_sprint06"] == 1985
    assert INV["phases_fully_complete"] == 0


def test_classification_arithmetic():
    chapters = INV["chapters"]
    assert len(chapters) == 118
    assert {c["classification"] for c in chapters} <= CLASSES
    counts = Counter(c["classification"] for c in chapters)
    assert counts == {"completed_extraction": 5, "incomplete": 6,
                      "outline_only": 8, "missing": 99}
    assert dict(counts) == INV["classification_counts_chapters"]
    inst = INV["classification_counts_installments_chapter_level"]
    assert inst == {k: v * 4 for k, v in counts.items()}
    assert sum(inst.values()) == 472
    assert sum(c["installments_planned"] for c in chapters) == 472
    assert sum(c["installments_completed"] for c in chapters) == 20
    by_class = {k: sorted(c["chapter"] for c in chapters if c["classification"] == k)
                for k in CLASSES}
    assert by_class["completed_extraction"] == [65, 75, 76, 77, 78]
    assert by_class["incomplete"] == [79, 101, 102, 103, 104, 105]
    assert by_class["outline_only"] == [86, 87, 88, 89, 90, 95, 96, 99]
    assert INV["inaccessible_installments"] == [{
        "chapter": 79, "part": "A",
        "status": "submitted-once-2026-12-30-neon-high-sign-in-lost-unretrieved",
        "generated_credit": 0}]


def test_chapters_csv_matches_json():
    with open(DATA / "chapters.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 118
    assert Counter(r["classification"] for r in rows) == \
        Counter(INV["classification_counts_chapters"])
    assert [(int(r["phase"]), int(r["chapter"])) for r in rows] == \
        [(c["phase"], c["chapter"]) for c in INV["chapters"]]


def test_local_manifest_and_duplicates():
    files = INV["local_file_inventory"]
    assert len(files) == INV["local_totals"]["files"] == 210
    assert sum(r["bytes"] for r in files) == INV["local_totals"]["bytes"]
    assert all(len(r["sha256"]) == 64 for r in files)
    with open(DATA / "local_files_manifest.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 210
    assert {r["sha256"] for r in rows} == {r["sha256"] for r in files}
    groups = INV["duplicate_groups"]
    assert len(groups) == 5
    assert INV["duplicate_file_copies_extra"] == 5
    assert all(len(g["copies"]) == 2 for g in groups)
    # no other byte-identical duplicates among hashed local files
    sha_counts = Counter(r["sha256"] for r in files)
    assert sum(1 for v in sha_counts.values() if v > 1) == 5


def test_compiled_manuscripts_cross_source():
    ms = INV["compiled_manuscripts_local_canonical"]
    assert [m["chapter"] for m in ms] == [65, 75, 76, 77, 78]
    assert sum(m["bytes"] for m in ms) == 1573717
    assert sum(m["words_unicode_tokens"] for m in ms) == 136922
    assert MANIFEST["compiled_manuscript_sha256"] == \
        {str(m["chapter"]): m["sha256"] for m in ms}
    drive = next(s for s in INV["sources"]
                 if s["id"] == "google_drive_extraction_folder")
    assert drive["items"] == 58 and drive["compiled_size_match_local"] is True
    assert len(INV["drive_extraction_folder_items"]) == 58
    gh = next(s for s in INV["sources"] if s["id"] == "github_civil_draft_branch")
    assert gh["branch_head"].startswith("341aecdd")
    gh_sizes = {f["name"]: f["bytes"] for f in gh["files"]}
    for m in ms:
        assert gh_sizes[Path(m["path"]).name] == m["bytes"]


def test_manuscript_hashes_if_present():
    # Manuscripts are owner-local draft material, not committed to this repo
    # (Sprint 05 pattern): re-hash when present, skip cleanly in CI.
    checked = 0
    for m in INV["compiled_manuscripts_local_canonical"]:
        p = WS / m["path"]
        if not p.exists():
            continue
        assert hashlib.sha256(p.read_bytes()).hexdigest() == m["sha256"]
        assert p.stat().st_size == m["bytes"]
        checked += 1
    if checked == 0:
        assert len(MANIFEST["compiled_manuscript_sha256"]) == 5
        pytest.skip("manuscripts not present in this checkout (owner-local); "
                    "hashes pinned in manifest")


def test_doc_alignment():
    for needle in ("20", "118", "472", "0 / 14", "1,985", "never resubmit",
                   "Gate 0", "publication_allowed=false", "210 files",
                   "Ch79 Part A"):
        assert needle in DOC
