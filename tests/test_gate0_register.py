"""Gate 0 register validation tests (Sprint 03, Lane A). Offline, stdlib only."""
from __future__ import annotations

import copy

from lexagent.gate0_register import (
    excerpt_sha256,
    load_graph,
    load_register,
    summary,
    validate_entry,
    validate_graph,
    validate_register,
)


def _entry():
    return copy.deepcopy(load_register()["documents"][1])  # Registration Act, official-primary


def test_committed_register_is_valid_and_gate0_open():
    register = load_register()
    assert validate_register(register) == []
    s = summary(register)
    assert s["gate0_status"] == "OPEN"
    assert s["publication_allowed"] is False
    assert s["level_a_claims"] == 0
    assert s["counsel_approved"] == 0
    assert 8 <= s["documents"] <= 12
    assert s["official_primary"] + s["pending"] + s["candidate"] == s["documents"]


def test_graph_candidates_valid_and_provenanced():
    register, graph = load_register(), load_graph()
    assert validate_graph(graph, register) == []
    statuses = {e["status"] for e in graph["edges"]}
    assert statuses <= {"candidate", "verified"}
    assert "candidate" in statuses  # unverified edges stay labelled candidate


def test_hash_format_and_excerpt_match():
    entry = _entry()
    assert entry["sha256"] == excerpt_sha256(entry["excerpt"])
    bad = _entry(); bad["sha256"] = "XYZ"
    assert any("64 lowercase hex" in e for e in validate_entry(bad))
    stale = _entry(); stale["excerpt"] += " tampered"
    assert any("does not match" in e for e in validate_entry(stale))


def test_required_fields_enforced():
    for field in ("publisher", "url", "permission_licence_basis", "anchors",
                  "counsel_review_status", "gate0_status"):
        entry = _entry(); del entry[field]
        assert any(field in e for e in validate_entry(entry)), field


def test_no_level_a_claim_without_counsel_and_authenticity():
    entry = _entry(); entry["level_a_claim"] = True
    errors = validate_entry(entry)
    assert any("counsel" in e for e in errors)
    assert any("not cleared" in e for e in errors)
    pending = _entry()
    pending.update(level_a_claim=True, authenticity_status="pending",
                   counsel_review_status="approved", gate0_status="cleared")
    assert any("official-primary" in e for e in validate_entry(pending))


def test_publication_must_stay_disallowed():
    entry = _entry(); entry["publication_allowed"] = True
    assert any("publication_allowed" in e for e in validate_entry(entry))
    register = load_register(); register["level_a_count"] = 1
    assert any("level_a_count" in e for e in validate_register(register))
