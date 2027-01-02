import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INV = json.loads((ROOT / "data/coverage_sprint06/coverage_inventory.json").read_text(encoding="utf-8"))
DOC = (ROOT / "docs/CIVIL-COVERAGE-INVENTORY-SPRINT06.md").read_text(encoding="utf-8")


def test_schema_and_gates():
    assert INV["schema_version"] == 1 and INV["sprint"] == "06" and INV["lane"] == "D"
    assert INV["publication_allowed"] is False
    assert INV["gate0_status"] == "OPEN"
    assert INV["level_a_count"] == 0
    assert INV["human_approved_corrections"] == 0
    assert INV["extrapolation_pilot_to_website"] is False
    assert {s["id"] for s in INV["sources"]} == {
        "local_civil", "local_legal_practice_academy", "google_drive",
        "github_civil_repo", "queue_plan"}
    assert all(s["access"].startswith("read-ok") for s in INV["sources"])


def test_planned_and_extraction_arithmetic():
    phases = INV["planned_phases"]
    assert [p["phase"] for p in phases] == list(range(7, 21))
    assert sum(p["chapter_count"] for p in phases) == 118
    assert all(p["chapter_count"] == len(p["chapters"]) for p in phases)
    all_ch = [c for p in phases for c in p["chapters"]]
    assert len(all_ch) == len(set(all_ch)) == 118
    ex = INV["extraction_coverage"]
    assert ex["planned_chapters"] == 118
    assert ex["planned_installments"] == 118 * 4 == 472
    assert ex["extracted_installments"] == 20
    assert ex["extracted_chapters"] == 5
    assert ex["extracted_chapter_numbers"] == [65, 75, 76, 77, 78]
    assert set(ex["extracted_chapter_numbers"]) <= set(all_ch)
    assert ex["installment_percent"] == round(20 / 472 * 100, 2)
    assert ex["chapter_percent"] == round(5 / 118 * 100, 2)
    assert ex["phases_fully_complete"] == 0 and ex["phases_planned"] == 14


def test_manuscripts_and_claim_pool_consistency():
    ms = INV["manuscripts"]
    assert [m["chapter"] for m in ms] == [65, 75, 76, 77, 78]
    assert all(m["parts_extracted"] == 4 for m in ms)
    assert all(m["source_verified_parts"] == 0 and m["language_signed_parts"] == 0 for m in ms)
    pool = INV["claim_pool"]
    assert pool["kind"] == "counted-eligible-lines" and "COUNTED" in pool["method"]
    assert [r["chapter"] for r in pool["per_chapter"]] == [65, 75, 76, 77, 78]
    assert sum(r["eligible_lines"] for r in pool["per_chapter"]) == pool["total_eligible_lines"]
    assert sum(r["unique_eligible"] for r in pool["per_chapter"]) == pool["total_unique_eligible"] == 1985
    assert all(r["unique_eligible"] <= r["eligible_lines"] for r in pool["per_chapter"])
    assert sum(r["pilot500_sampled"] for r in pool["per_chapter"]) == 500
    assert sum(m["words_unicode_tokens"] for m in ms) == pool["total_manuscript_words"]
    assert sum(m["bytes"] for m in ms) == pool["total_manuscript_bytes"]


def test_verification_and_discrepancy_consistency():
    v = INV["verification_coverage"]
    assert v["sampled_claims"] == 500
    assert sum(v["by_classification"].values()) == 500
    assert sum(v["by_evidence_tier"].values()) == 500
    assert v["awaiting_human_review"] == v["by_classification"]["awaiting-human-review"] == 340
    assert v["adjudicated_claims"] == 500 - 340 == 160
    assert v["sampled_percent_of_unique_eligible_pool"] == round(500 / 1985 * 100, 2)
    assert v["adjudicated_percent_of_unique_eligible_pool"] == round(160 / 1985 * 100, 2)
    for row in v["per_chapter_classification"]:
        total = sum(row[k] for k in
                    ("supported", "partially-supported", "contradicted", "outdated",
                     "awaiting-human-review"))
        assert total == 100
    for key in ("supported", "partially-supported", "contradicted", "outdated",
                "awaiting-human-review"):
        assert sum(r[key] for r in v["per_chapter_classification"]) == v["by_classification"][key]
    d = INV["discrepancies"]
    assert d["contradicted"] == v["by_classification"]["contradicted"] == 1
    assert d["outdated"] == v["by_classification"]["outdated"] == 2
    assert d["human_approved_corrections"] == 0
    rc = d["draft_corrections_rechecked_sprint05"]
    assert rc["confirm"] + rc["revise"] + rc["withdraw"] == d["draft_corrections_in_pilot500"] == 10


def test_exclusions_and_doc_alignment():
    raw = INV["pre_sequential_phase11_raw"]
    assert raw["counted_in_extraction_coverage"] is False
    assert sum(c["files"] for c in raw["chapters"]) == raw["total_files"] == 42
    assert sum(c["bytes"] for c in raw["chapters"]) == raw["total_bytes"]
    assert sum(c["flagged_files"] for c in raw["chapters"]) == raw["total_flagged_files"] == 7
    assert INV["drive_outline_docs_not_counted"]["chapters_named"] == [86, 87, 88, 89, 90, 95, 96, 99]
    for needle in ("20 / 472", "5 / 118", "1,985", "340", "Human-approved corrections: 0",
                   "not retrieved", "Gate 0"):
        assert needle in DOC
