import csv
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/recovery_sprint08"
DELTA = json.loads((DATA / "recovery_delta.json").read_text(encoding="utf-8"))
MANIFEST = json.loads((DATA / "manifest.json").read_text(encoding="utf-8"))
DOC = (ROOT / "docs/CIVIL-RECOVERY-SPRINT08.md").read_text(encoding="utf-8")
CH79 = (ROOT / "docs/CH79-RETRIEVAL-INSTRUCTIONS-OWNER.md").read_text(encoding="utf-8")
SPRINT07 = json.loads(
    (ROOT / "data/recovery_sprint07/recovery_inventory.json").read_text(encoding="utf-8"))


def test_gates_and_loop_state():
    assert DELTA["sprint"] == "08" and DELTA["lane"] == "D"
    assert DELTA["publication_allowed"] is False
    assert DELTA["gate0_status"] == "OPEN" and DELTA["level_a_count"] == 0
    assert DELTA["manuscripts_copied_into_repo"] is False
    assert "NOT resumed" in DELTA["civil_loop_status"]
    assert "never resubmitted" in DELTA["civil_loop_status"]
    assert MANIFEST["publication_allowed"] is False


def test_denominators_and_classification_unchanged():
    d = DELTA["denominators"]
    assert (d["phases"], d["chapters"], d["installments"]) == (14, 118, 472)
    assert DELTA["phases_fully_complete"] == 0
    assert DELTA["classification_counts_chapters"] == {
        "completed_extraction": 5, "incomplete": 6,
        "outline_only": 8, "missing": 99}
    assert DELTA["classification_counts_chapters"] == \
        SPRINT07["classification_counts_chapters"]
    inst = DELTA["classification_counts_installments_chapter_level"]
    assert inst == {k: v * 4 for k, v in
                    DELTA["classification_counts_chapters"].items()}
    assert sum(inst.values()) == 472
    assert DELTA["completed_chapters"] == [65, 75, 76, 77, 78]
    assert DELTA["incomplete_chapters"] == [79, 101, 102, 103, 104, 105]
    assert DELTA["outline_only_chapters"] == [86, 87, 88, 89, 90, 95, 96, 99]
    assert DELTA["missing_chapters_count"] == 99
    chapters = DELTA["chapters"]
    assert len(chapters) == 118
    assert Counter(c["classification"] for c in chapters) == \
        Counter(DELTA["classification_counts_chapters"])
    assert sum(c["installments_completed"] for c in chapters) == 20
    assert DELTA["inaccessible_installments"] == SPRINT07["inaccessible_installments"]
    assert DELTA["inaccessible_installments"][0]["chapter"] == 79
    assert DELTA["inaccessible_installments"][0]["generated_credit"] == 0


def test_zero_delta_evidence():
    delta = DELTA["delta_since_sprint07"]
    assert delta["new_accessible_material_found"] is False
    assert delta["reclassifications"] == []
    local = delta["local"]
    assert local["files_sprint07"] == local["files_sprint08"] == 210
    assert local["new_paths"] == local["removed_paths"] == 0
    assert local["changed_size_or_sha256"] == 0
    drive = delta["google_drive_extraction_folder"]
    assert drive["items_sprint07"] == drive["items_sprint08"] == 58
    assert drive["added_or_changed"] == drive["removed_or_changed"] == 0
    gh = delta["github_draft_branch"]
    assert gh["changed"] is False
    assert gh["head_sprint08"] == gh["head_sprint07"]
    assert gh["head_sprint08"].startswith("341aecdd")
    assert MANIFEST["delta_new_accessible_material"] is False
    assert MANIFEST["reclassifications"] == 0


def test_chapters_csv_matches_json_and_sprint07():
    with open(DATA / "chapters.csv", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 118
    assert [(int(r["phase"]), int(r["chapter"]), r["classification"])
            for r in rows] == \
        [(c["phase"], c["chapter"], c["classification"])
         for c in DELTA["chapters"]]


def test_docs_carry_required_instructions():
    for needle in ("delta is zero", "0/14", "341aecdd", "58/58",
                   "resubmit", "Gate 0"):
        assert needle in DOC
    for needle in ("Secure Vault", "phone approval", "Never type the password in chat",
                   "Babbu Shergill", "Pro", "Neon", "High",
                   "submitted **exactly once**", "Do not resubmit",
                   "Fallback if the history chat is absent",
                   "What to report back"):
        assert needle in CH79
