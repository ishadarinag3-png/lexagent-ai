"""Gate 0 Sprint04 Lane A captures validation. Offline, stdlib only.

Validates data/gate0/sprint04_terms_captures.json and
data/gate0/sprint04_byte_hashes.json: hash format, publication stays
disallowed, no Level A claim, blocked entries carry evidence and no
hash, official domains only, short excerpts only.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
TERMS = json.loads((ROOT / "data/gate0/sprint04_terms_captures.json").read_text())
BYTES = json.loads((ROOT / "data/gate0/sprint04_byte_hashes.json").read_text())
HEX64 = re.compile(r"^[0-9a-f]{64}$")
OFFICIAL_SUFFIXES = (".gov.in", ".nic.in")
REQUIRED_SOURCES = {
    "G0-SRC-INDIACODE", "G0-SRC-EGAZETTE", "G0-SRC-SCI",
    "G0-SRC-PHHC", "G0-SRC-PUNJAB-GOV",
}


def _official(url: str) -> bool:
    host = urlparse(url).hostname or ""
    return url.startswith("https://") and host.endswith(OFFICIAL_SUFFIXES)


def test_gate0_open_publication_disallowed_no_level_a():
    for doc in (TERMS, BYTES):
        assert doc["gate0_status"] == "OPEN"
        assert doc["publication_allowed"] is False
        assert doc["level_a_count"] == 0
        assert doc["date"] == "2027-01-02"
    for capture in TERMS["captures"]:
        assert capture["publication_allowed"] is False
        assert capture["level_a_claim"] is False
        assert capture["gate0_status"] == "OPEN"
        assert capture["counsel_review_status"] == "pending"
    for entry in BYTES["entries"]:
        assert entry["publication_allowed"] is False
        assert entry["level_a_claim"] is False


def test_required_sources_captured_with_official_terms_urls():
    ids = {c["source_id"] for c in TERMS["captures"]}
    assert REQUIRED_SOURCES <= ids
    for capture in TERMS["captures"]:
        assert _official(capture["terms_url"]), capture["terms_url"]
        assert capture["retrieval_date"] == "2027-01-02"
        assert capture["reuse_position"].strip()
        assert "No permission asserted" in capture["permission_basis"]
        # Short terms excerpt only; no full-text storage.
        assert 0 < len(capture["terms_excerpt_short"]) <= 900
        assert capture["authenticity"].strip()


def test_blocked_captures_record_evidence():
    for capture in TERMS["captures"]:
        if "blocked" in capture["capture_status"]:
            assert capture["blocked_evidence"], capture["source_id"]
            assert len(capture["blocked_evidence"]) > 40


def test_byte_hash_format_and_counts():
    entries = BYTES["entries"]
    captured = [e for e in entries if e["status"] == "captured"]
    blocked = [e for e in entries if e["status"] == "blocked"]
    assert len(captured) + len(blocked) == len(entries)
    assert BYTES["summary"] == {
        "entries": len(entries),
        "captured": len(captured),
        "blocked": len(blocked),
    }
    assert captured and blocked  # both outcomes must be represented honestly
    for entry in entries:
        assert _official(entry["url"]), entry["url"]
        assert entry["retrieval_date"] == "2027-01-02"
        assert "excerpt" not in entry["hash_scope"] or "not excerpt" in entry["hash_scope"]
    for entry in captured:
        assert HEX64.match(entry["sha256_actual_bytes"]), entry["entry_id"]
        assert isinstance(entry["byte_count"], int) and 0 < entry["byte_count"] <= 5 * 1024 * 1024
        assert entry["content_type"].strip()
        assert entry["identity_note"].strip()
    for entry in blocked:
        assert entry["sha256_actual_bytes"] is None
        assert entry["byte_count"] is None
        assert len(entry["blocked_evidence"]) > 40, entry["entry_id"]


def test_constitution_byte_hash_present_and_distinct_from_excerpt_hashes():
    register = json.loads((ROOT / "data/gate0/source_register.json").read_text())
    excerpt_hashes = {d["sha256"] for d in register["documents"]}
    captured = [e for e in BYTES["entries"] if e["status"] == "captured"]
    assert any("G0-DOC-005" in e["register_doc"] for e in captured)
    for entry in captured:
        assert entry["sha256_actual_bytes"] not in excerpt_hashes


def test_no_permission_or_level_a_language():
    blob = json.dumps([TERMS, BYTES]).lower()
    for forbidden in ("level a verified", "publication_allowed\": true",
                      "permission granted", "licensed for commercial"):
        assert forbidden not in blob
