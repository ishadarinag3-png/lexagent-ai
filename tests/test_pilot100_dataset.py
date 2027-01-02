"""Validation for the Civil Pilot-100 claims dataset (Sprint 03, Lane B).

The dataset is an extraction of EXISTING manuscript claims only.  It carries
no verdicts: every record must keep ``draft_correction is None``,
``adjudication == "abstain"`` and ``publication_allowed is False`` until the
coordinator / Lane A evidence adjudicates a subset.

Manuscripts live outside this repo (``~/workspace/civil-law-practice-academy``),
so the verbatim check resolves them relative to the workspace root and can be
pointed elsewhere with ``PILOT100_WORKSPACE_ROOT``.  If the manuscripts are not
present (e.g. a bare CI checkout of this repo alone) that one check skips;
all structural/distribution checks still run.
"""

import collections
import json
import os
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASET = Path(
    os.environ.get("PILOT100_DATASET", REPO_ROOT / "data" / "pilot100" / "claims.jsonl")
)
WORKSPACE_ROOT = Path(
    os.environ.get("PILOT100_WORKSPACE_ROOT", REPO_ROOT.parents[1])
)

CHAPTERS = (65, 75, 76, 77, 78)
CLAIM_TYPES = {"statutory", "citation", "procedure", "fee", "temporal"}
VERIFICATION_STATUSES = {
    "pending_primary_evidence",
    "ledger_evidenced",
    "ledger_partially_evidenced",
}
REQUIRED_FIELDS = {
    "claim_id",
    "chapter",
    "language",
    "source_file",
    "line_number",
    "line_end",
    "section_location",
    "verbatim_text",
    "claim_type",
    "cited_authority_in_manuscript",
    "source_ledger_entries",
    "verification_status",
    "draft_correction",
    "adjudication",
    "known_flag",
    "publication_allowed",
}


def load_records():
    lines = DATASET.read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


@pytest.fixture(scope="module")
def records():
    return load_records()


def test_exactly_100_records_with_unique_ids(records):
    assert len(records) == 100
    ids = [r["claim_id"] for r in records]
    assert len(set(ids)) == 100


def test_chapter_and_language_distribution(records):
    by_chapter = collections.Counter(r["chapter"] for r in records)
    assert by_chapter == {chapter: 20 for chapter in CHAPTERS}
    for chapter in CHAPTERS:
        languages = collections.Counter(
            r["language"] for r in records if r["chapter"] == chapter
        )
        # Punjabi-principal manuscripts: 14 pa + 6 en per chapter.
        assert languages == {"pa": 14, "en": 6}, (chapter, languages)
    overall = collections.Counter(r["language"] for r in records)
    assert overall == {"pa": 70, "en": 30}


def test_record_schema_and_no_verdicts(records):
    for record in records:
        assert REQUIRED_FIELDS <= set(record), record["claim_id"]
        assert record["claim_type"] in CLAIM_TYPES, record["claim_id"]
        assert record["verification_status"] in VERIFICATION_STATUSES, record[
            "claim_id"
        ]
        assert record["language"] in {"en", "pa"}, record["claim_id"]
        assert record["line_end"] >= record["line_number"] >= 1, record["claim_id"]
        assert record["verbatim_text"].strip(), record["claim_id"]
        # No invented verdicts and nothing publishable at pilot stage.
        assert record["draft_correction"] is None, record["claim_id"]
        assert record["adjudication"] == "abstain", record["claim_id"]
        assert record["publication_allowed"] is False, record["claim_id"]
        authority = record["cited_authority_in_manuscript"]
        assert set(authority) == {"source_ids", "statutory_refs"}, record["claim_id"]


def test_language_labels_match_script(records):
    for record in records:
        gurmukhi = sum(
            1 for char in record["verbatim_text"] if "\u0a00" <= char < "\u0a80"
        )
        if record["language"] == "pa":
            assert gurmukhi >= 25, record["claim_id"]
        else:
            assert gurmukhi < 25, record["claim_id"]


def test_known_flagged_claims_present(records):
    flags = {r["known_flag"] for r in records if r["known_flag"]}
    assert "known_flagged_ch65_s148a_caveat_fee_local_confirmation" in flags
    assert "known_flagged_ch75_rbd_amendment_s13_ladder" in flags


def test_verbatim_text_present_in_source_manuscript(records):
    missing = [
        str(WORKSPACE_ROOT / r["source_file"])
        for r in records
        if not (WORKSPACE_ROOT / r["source_file"]).is_file()
    ]
    if missing:
        pytest.skip(f"source manuscripts not present: {sorted(set(missing))}")
    cache = {}
    for record in records:
        path = WORKSPACE_ROOT / record["source_file"]
        if path not in cache:
            cache[path] = path.read_text(encoding="utf-8")
        text = cache[path]
        assert record["verbatim_text"] in text, record["claim_id"]
        lines = text.splitlines()
        span = "\n".join(
            lines[record["line_number"] - 1 : record["line_end"]]
        )
        assert record["verbatim_text"] in span, record["claim_id"]
