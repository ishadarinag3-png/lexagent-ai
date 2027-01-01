"""Regression tests for MISSION-2027-01-01-007:
1. Incorrect CPC Order and Rule matching (Order VII Rule 1 != Order XXX Rule 1, wrong body under right header)
2. Missing statutory provisos & absolutist claims
3. Exceptions, negative language, word-number periods ("three years" vs "12 years"), and Art 113 phrasing
4. Overruled judgments via citation_edges
5. Punjab-specific jurisdiction & competing-state/currency grounding
6. Bilingual English <-> Punjabi Gurmukhi digit/script translation parity
7. Misclassification of educational examples / UI headings / Q&A prompts
8. Outdated statutory provisions including dismissive mentions ("without mentioning BNSS")
9. Free-tier paid-fallback prohibition & execution_receipt recording
10. Verification Centre separated indicators (processing != legal accuracy)
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient

from lexagent.api import create_app
from lexagent.db import Database
from lexagent.legal_engine_api import build_router_proposer
from lexagent.legal_rag import HybridLegalRAG, _chunk_matches_sec_num, ensure_legal_engine_schema
from lexagent.legal_verification_centre import (
    classify_chapter_segment,
    record_canonical_snapshot,
    record_engine_review_status,
    verification_centre_snapshot,
)
from lexagent.legal_verifier import (
    IndependentLegalVerifier,
    _check_numeric_contradiction,
    check_bilingual_consistency,
    detect_outdated_statutes,
)


def _seed_mini_corpus(tmp_path: Path):
    db = Database(tmp_path / "m007.db")
    ensure_legal_engine_schema(db)
    rag = HybridLegalRAG(db)
    docs = [
        ("o7r1", "statute", "India", "1908-01-01", "Order VII Rule 1", "Order VII Rule 1 CPC: The plaint shall contain name of court, facts constituting cause of action, jurisdiction, relief claimed, and value."),
        ("o30r1", "statute", "India", "1908-01-01", "Order XXX Rule 1", "Order XXX Rule 1 CPC: Two or more persons liable as partners may sue or be sued in the name of the firm."),
        ("o7r11", "statute", "India", "1977-02-01", "Order VII Rule 11", "Order VII Rule 11 CPC: Plaint rejected if undervalued; provided that extension of time shall not be granted unless court records reasons of grave injustice."),
        ("art135", "statute", "India", "1964-01-01", "Article 135", "Limitation Act 1963 Article 135: For the enforcement of a decree granting a mandatory injunction the period of limitation is three years from the date of the decree."),
        ("cc12a", "statute", "India", "2018-05-03", "Section 12A", "Commercial Courts Act 2015 Section 12A: A suit which does not contemplate any urgent interim relief shall not be instituted unless plaintiff exhausts pre-institution mediation."),
        ("o9r5", "statute", "India", "1999-07-01", "Order IX Rule 5", "Order IX Rule 5 CPC: Where plaintiff fails for seven days to apply for fresh summons the suit shall be dismissed."),
        ("pb21", "rules", "Punjab", "2019-06-14", "Section 21", "Punjab Courts Act 1918 Section 21: Jurisdiction of Civil Judges and District Judges in Punjab follows High Court and State Government notifications."),
        ("dl99", "rules", "Delhi", "2020-01-01", "Rule 99", "Delhi High Court Practice Rule 99: Exclusive filing fee of INR 777 applies only in Delhi."),
        ("ovr1", "judgment", "India", "2001-01-01", "2001 INSC 123", "2001 INSC 123: Legacy rule on procedural limitation."),
    ]
    for key, kind, jur, eff, sref, txt in docs:
        rag.add_document_chunks(
            canonical_key=key,
            sha256=(f"m007-{key}".encode().hex() + "0" * 64)[:64],
            source_code="INDIACODE" if jur == "India" else ("PHHC_RULES_S3WAAS" if jur == "Punjab" else "DELHI_HC"),
            title=f"Doc {key}",
            doc_kind=kind,
            collection="authoritative_source",
            jurisdiction=jur,
            citation=sref if kind == "judgment" else "",
            effective_date=eff,
            hierarchy_rank=100,
            authenticity_confirmed=True,
            chunks=[{"chunk_type": "section", "section_ref": sref, "page_no": 1, "text": txt}],
        )
    rag.record_citation_edge("2025 INSC 500", "2001 INSC 123", "overrules", notes="Overruled test edge")
    return db, rag, IndependentLegalVerifier(rag, db)


def test_1_cpc_order_rule_strict_matching(tmp_path: Path):
    assert _chunk_matches_sec_num("oviir1", "Order VII Rule 1 | 1. Particulars", "") is True
    assert _chunk_matches_sec_num("oviir1", "Order XXX Rule 1 | 1. Suing of partners", "") is False
    assert _chunk_matches_sec_num("oviir1", "1. Suing of partners in name of firm", "") is False
    _, _, v = _seed_mini_corpus(tmp_path)
    # Wrong body text paired with Order VII Rule 1 header MUST NOT verify!
    r = v.verify_claim("Under Order VII Rule 1 CPC two or more persons liable as partners may sue or be sued in the name of the firm.", persist=False)
    assert r["status"] not in {"verified_primary_source", "verified_local_corpus_pending_authenticity"}


def test_2_missing_statutory_proviso_flagged(tmp_path: Path):
    _, _, v = _seed_mini_corpus(tmp_path)
    r = v.verify_claim("Under Order VII Rule 11 CPC the court can extend time for stamp paper automatically without restriction.", persist=False)
    assert r["status"] in {"discrepancy_detected", "rejected_contradicted"}


def test_3_word_numbers_month_day_and_negative_clauses(tmp_path: Path):
    assert _check_numeric_contradiction("mandatory injunction period is 12 years", "period of limitation is three years") is not None
    assert _check_numeric_contradiction("plaintiff has one month to apply", "plaintiff fails for seven days") is not None
    _, _, v = _seed_mini_corpus(tmp_path)
    bad = v.verify_claim("Under Article 135 Limitation Act 1963 mandatory injunction execution period is 12 years.", persist=False)
    assert bad["status"] == "rejected_contradicted"
    good = v.verify_claim("Under Section 12A Commercial Courts Act 2015 a suit not contemplating urgent interim relief requires pre-institution mediation.", persist=False)
    assert good["status"] == "verified_primary_source"


def test_4_overruled_judgment_rejected(tmp_path: Path):
    _, _, v = _seed_mini_corpus(tmp_path)
    r = v.verify_claim("Under 2001 INSC 123 the legacy rule on procedural limitation applies.", persist=False)
    assert r["status"] == "rejected_contradicted"


def test_5_punjab_jurisdiction_and_state_fee_isolation(tmp_path: Path):
    _, _, v = _seed_mini_corpus(tmp_path)
    r = v.verify_claim("Under Delhi High Court Practice Rule 99 filing fee of INR 777 applies to all Punjab district courts.", jurisdiction="Punjab", persist=False)
    assert r["status"] not in {"verified_primary_source", "verified_local_corpus_pending_authenticity"}


def test_6_bilingual_punjabi_gurmukhi_translation_parity():
    ok = check_bilingual_consistency("Section 318 BNS provides 7 years.", "ਧਾਰਾ ੩੧੮ ਬੀਐਨਐਸ ੭ ਸਾਲ ਦੀ ਸਜ਼ਾ ਦਿੰਦੀ ਹੈ।")
    assert ok["ok"] is True
    bad_num = check_bilingual_consistency("Order IX Rule 5 gives 7 days.", "ਆਰਡਰ 9 ਨਿਯਮ 5 ਵਿੱਚ 30 ਦਿਨ ਹਨ।")
    assert bad_num["ok"] is False
    bad_script = check_bilingual_consistency("Section 318 BNS provides 7 years.", "Section 318 BNS provides 7 years.")
    assert bad_script["ok"] is False


def test_7_educational_example_and_ui_heading_classification():
    assert classify_chapter_segment("Illustration: Suppose A trespasses on B's land in Sangrur.") == "educational_example"
    assert classify_chapter_segment("Practical Example: Tenant refuses eviction.") == "educational_example"
    assert classify_chapter_segment("Type of Injunction / Order") == "ui_heading_noise"
    assert classify_chapter_segment("Which section excludes wrong-court time? (Key: 14)") == "practice_prompt_qa"
    assert classify_chapter_segment("Under Section 14 Limitation Act 1963 time in wrong court is excluded.") == "substantive_legal_proposition"


def test_8_outdated_statutes_resist_dismissive_mentions():
    assert len(detect_outdated_statutes("Under Section 438 CrPC anticipatory bail applies exclusively today without mentioning BNSS.")) == 1
    assert len(detect_outdated_statutes("Under Section 65B Indian Evidence Act electronic records are governed without BSA transition.")) == 1
    assert detect_outdated_statutes("Section 420 IPC has been replaced by Section 318(4) BNS 2023 from 2024-07-01.") == []


def test_9_paid_fallback_blocked_and_receipt_recorded():
    class FakePaidRouter:
        def refresh_settings(self, *_a, **_k):
            pass

        async def complete(self, **_k):
            return SimpleNamespace(
                ok=True, inference_type="live_llm", provider="gemini",
                model="gemini-4-neon", model_version="gemini-4-neon",
                response_id="req_paid_1", text='{"verdict":"supported"}',
                tokens_in=10, tokens_out=10, latency_ms=10.0,
                estimated_cost_inr=0.25, routing_reason="test", error="", blocked_reason="",
            )

    class FakeFreeRouter:
        def refresh_settings(self, *_a, **_k):
            pass

        async def complete(self, **_k):
            return SimpleNamespace(
                ok=True, inference_type="live_llm", provider="gemini",
                model="gemini-2.5-flash", model_version="gemini-2.5-flash-001",
                response_id="req_free_abc", text='{"verdict":"abstain","rationale":"check","cited_chunk_ids":[]}',
                tokens_in=120, tokens_out=45, latency_ms=210.5,
                estimated_cost_inr=0.0, routing_reason="free_tier_verified", error="", blocked_reason="",
            )

    p_paid = build_router_proposer({"router": FakePaidRouter()})
    res_paid = asyncio.run(p_paid("test claim", []))
    assert res_paid["inference_type"] == "blocked_paid_guard"

    p_free = build_router_proposer({"router": FakeFreeRouter()})
    res_free = asyncio.run(p_free("test claim", []))
    assert res_free["inference_type"] == "live_llm"
    rc = res_free["execution_receipt"]
    assert rc["response_id"] == "req_free_abc"
    assert rc["model_version"] == "gemini-2.5-flash-001"
    assert rc["tokens_in"] == 120 and rc["tokens_out"] == 45
    assert rc["estimated_cost_inr"] == 0.0
    assert rc["free_tier_only"] is True
    assert rc["paid_fallback_blocked"] is True


def test_10_verification_centre_separates_all_indicators(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("LEXAGENT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LEXAGENT_OWNER_TOKEN", "vc007-owner-token-123456789")
    monkeypatch.setenv("LEXAGENT_ALLOW_PREVIEW", "false")
    app = create_app()
    db = app.state.rt["db"]
    record_canonical_snapshot(
        db, mission_id="MISSION-2027-01-01-006",
        repo="ishadarinag3-png/Consolidated-Version-1-Jan-Civil-Web",
        commit_sha="637de15e71471219f83315982a331fb398041154",
        planned_chapters=200, canonical_chapters=83, review_entries=58,
        overlap_entries=43, review_only_entries=15, any_material_chapters=98,
        no_material_chapters=102, partial_review_count=11, missing_through_phase10=[91, 94],
        is_live_production=False,
    )
    record_engine_review_status(
        db, engine="qwen-legal-verifier", package_id="MISSION-2027-01-01-004",
        reviewed_count=0, pending_count=80, status="pending_no_output", blocker="ollama missing",
    )
    snap = verification_centre_snapshot(db)
    assert snap["processing_is_not_legal_accuracy"] is True
    assert snap["legally_verified_claims"]["legal_accuracy_verified_pct"] is None
    assert snap["curriculum_availability"]["pct_canonical"] == 41.5
    assert snap["curriculum_availability"]["pct_any_material"] == 49.0
    assert snap["curriculum_availability"]["is_live_production"] is False
    assert snap["manuscript_completeness"]["partial_review_count"] == 11
    assert snap["manuscript_completeness"]["missing_through_phase10"] == [91, 94]
    assert snap["pending_independent_reviews"]["total_pending"] == 80
    assert snap["publication_allowed"] is False

    client = TestClient(app)
    r = client.get("/api/legal-engine/verification-centre", headers={"Authorization": "Bearer vc007-owner-token-123456789"})
    assert r.status_code == 200
    assert r.json()["processing_is_not_legal_accuracy"] is True
