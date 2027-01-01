"""Unit & API tests for Priority Sprint (2027-01-01):
- Blind Mission 004 sanitizer (strips ALL Gemini/proposer conclusion fields)
- Chapter-33 segment classifier (UI headings vs examples vs Q&A vs substantive propositions)
- Append-only versioned evidence ledger (v1 preserved immutably alongside v2)
- Evidence-backed multi-engine disagreement adjudicator (never majority-votes without evidence)
- Operational Verification Centre authenticated API endpoint & blind package import API
"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.db import Database
from lexagent.legal_verification_centre import (
    adjudicate_multi_engine_reviews,
    classify_chapter_segment,
    ensure_ledger_schema,
    record_ledger_entry,
    sanitize_blind_claim_record,
)


def test_blind_sanitizer_strips_all_proposer_conclusions():
    raw = {
        "claim_id": "CLM-CH90-001",
        "original_legal_claim": "Under Order VII Rule 11 CPC plaint shall be rejected if barred by law.",
        "chapter_and_phase": "Ch 90 / Phase 09",
        "gemini_verdict": "supported",
        "gemini_conclusion": "Looks accurate",
        "verdict": "verified",
        "rationale": "Leaked rationale",
        "confidence": 0.99,
        "proposed_english": "Should never pass through",
        "expected_verdict": "supported",
        "status": "approved",
    }
    clean = sanitize_blind_claim_record(raw, package_id="MISSION-2027-01-01-004")
    assert clean["blind_to_proposer"] is True
    assert clean["claim_id"] == "CLM-CH90-001"
    assert "Order VII Rule 11" in clean["claim_text"]
    assert "gemini_verdict" in clean["stripped_conclusion_fields"]
    assert "verdict" in clean["stripped_conclusion_fields"]
    assert "rationale" in clean["stripped_conclusion_fields"]
    assert "gemini_verdict" not in clean
    assert "confidence" not in clean
    assert "proposed_english" not in clean


def test_chapter_segment_classification():
    assert classify_chapter_segment("Type of Injunction / Order", "paragraph") == "ui_heading_noise"
    assert classify_chapter_segment("Practical Punjab Example", "paragraph") == "ui_heading_noise"
    assert classify_chapter_segment("Limitation Analysis ( ਕਾਨੂੰਨੀ ਮਿਆਦ ) ☆", "list_item") == "ui_heading_noise"
    assert classify_chapter_segment("Section 41 SRA ਦੇ ਕੋਈ 4 ਆਧਾਰ ਦੱਸੋ? (Key: 41(h))", "paragraph") == "practice_prompt_qa"
    assert classify_chapter_segment("Illustration: Suppose A trespasses on B's land.", "paragraph") == "educational_example"
    assert classify_chapter_segment("Under Article 135 Limitation Act 1963 a mandatory injunction decree must be enforced within 3 years.", "paragraph") == "substantive_legal_proposition"


def test_immutable_versioned_ledger_preserves_v1_and_v2(tmp_path: Path):
    db = Database(tmp_path / "led.db")
    ensure_ledger_schema(db)
    record_ledger_entry(
        db,
        claim_hash="abc123",
        ledger_version=1,
        chapter_id="Chapter-33",
        element_kind="paragraph",
        claim_class="unclassified_v1",
        claim_text="Type of Injunction / Order",
        status="discrepancy_detected",
        change_reason="v1 audit",
    )
    record_ledger_entry(
        db,
        claim_hash="abc123",
        ledger_version=2,
        chapter_id="Chapter-33",
        element_kind="paragraph",
        claim_class="ui_heading_noise",
        claim_text="Type of Injunction / Order",
        status="excluded_ui_heading_noise",
        prior_status="discrepancy_detected",
        change_reason="Excluded short table heading",
    )
    rows = db.query_all("SELECT ledger_version, status, prior_status FROM legal_ledger_entries WHERE claim_hash='abc123' ORDER BY ledger_version")
    assert len(rows) == 2
    assert rows[0]["status"] == "discrepancy_detected"
    assert rows[1]["status"] == "excluded_ui_heading_noise"
    assert rows[1]["prior_status"] == "discrepancy_detected"


def test_multi_engine_adjudicator_quarantines_disagreement_and_checks_sha():
    sha = "a" * 64
    # Disagreement MUST quarantine (no majority voting!)
    dis = adjudicate_multi_engine_reviews(
        "Section 73 claim",
        [
            {"engine": "lexagent-ai", "engine_connected": True, "verdict": "supported", "evidence_sha256s": [sha]},
            {"engine": "lexverify-indian-law", "engine_connected": True, "verdict": "contradicted", "evidence_sha256s": [sha]},
            {"engine": "qwen-legal-verifier", "engine_connected": True, "verdict": "supported", "evidence_sha256s": [sha]},
        ],
    )
    assert dis["final_status"] == "quarantined_disagreement"
    assert dis["publication_allowed"] is False

    # Corroboration requires >= 2 engines WITH overlapping SHA-256 evidence
    cor = adjudicate_multi_engine_reviews(
        "Section 41 SRA claim",
        [
            {"engine": "lexagent-ai", "engine_connected": True, "verdict": "supported", "evidence_sha256s": [sha]},
            {"engine": "qwen-legal-verifier", "engine_connected": True, "verdict": "supported", "evidence_sha256s": [sha]},
            {"engine": "lexverify-indian-law", "engine_connected": False, "status": "not_configured"},
        ],
    )
    assert cor["final_status"] == "corroborated_pending_owner_approval"
    assert cor["evidence_overlap"] == [sha]
    assert cor["disconnected_engines"] == ["lexverify-indian-law"]
    assert cor["publication_allowed"] is False


def test_verification_centre_and_blind_import_api(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("LEXAGENT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LEXAGENT_OWNER_TOKEN", "vc-owner-token-1234567890")
    monkeypatch.setenv("LEXAGENT_ALLOW_PREVIEW", "false")
    app = create_app()
    client = TestClient(app)
    h = {"Authorization": "Bearer vc-owner-token-1234567890"}

    assert client.get("/api/legal-engine/verification-centre").status_code == 401
    vc = client.get("/api/legal-engine/verification-centre", headers=h)
    assert vc.status_code == 200
    body = vc.json()
    assert body["inference_mode"] == "deterministic_only"
    assert body["genuine_model_calls"] == 0
    assert body["estimated_cost_inr"] == 0.0
    assert body["publication_allowed"] is False

    imp = client.post(
        "/api/legal-engine/blind-package/import",
        headers=h,
        json={
            "package_id": "MISSION-2027-01-01-004",
            "claims": [
                {"claim_id": "C1", "claim_text": "Under Section 11 CPC res judicata applies.", "gemini_verdict": "supported"},
                {"claim_id": "C2", "claim_text": "Under Section 11 CPC res judicata applies."},
            ],
        },
    )
    assert imp.status_code == 200
    j = imp.json()
    assert j["blind_to_proposer"] is True
    assert j["claims_imported"] == 1
    assert j["duplicates_skipped"] == 1
    assert "gemini_verdict" not in j["claims"][0]

    # Verify real agent_messages & usage_ledger counts (never swallowed to 0 by schema mismatch)
    db = app.state.rt["db"]
    db.execute(
        "INSERT INTO agent_messages (id, task_id, from_agent, to_agent, msg_type, payload_json, provenance, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("m1", "t1", "chief-supervisor", "independent-auditor", "review_request", "{}", "test", "2027-01-01T00:00:00Z"),
    )
    db.execute(
        "INSERT INTO usage_ledger (provider, model, agent_id, task_id, tokens_in, tokens_out, estimated_cost_inr, tier, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("deterministic", "rules", "chief-supervisor", "t1", 0, 0, 0.0, "free", "ok", "2027-01-01T00:00:00Z"),
    )
    db.execute(
        "INSERT INTO usage_ledger (provider, model, agent_id, task_id, tokens_in, tokens_out, estimated_cost_inr, tier, status, created_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        ("gemini", "gemini-2.5-flash", "independent-auditor", "t1", 100, 50, 0.0025, "free", "ok", "2027-01-01T00:00:00Z"),
    )
    vc2 = client.get("/api/legal-engine/verification-centre", headers=h).json()
    assert vc2["agents_participating"] == 2
    assert vc2["genuine_model_calls"] == 1
    assert vc2["inference_mode"] == "live_llm_recorded"
    assert vc2["estimated_cost_inr"] == 0.0025
