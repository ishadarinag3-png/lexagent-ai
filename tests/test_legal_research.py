from __future__ import annotations

import pytest

from lexagent.legal_research import LegalResearchEngine, extract_metadata_from_text, parse_sci_latest
from lexagent.security import SecurityError


def _make_minimal_pdf_bytes() -> bytes:
    # Build a valid minimal PDF containing real extractable text (pure Python, no external deps).
    content = (
        b"BT /F1 12 Tf 40 720 Td "
        b"(SUPREME COURT OF INDIA - State of Punjab v. Harjeet Singh - 2025 INSC 412 - "
        b"Criminal Appeal No. 1234 of 2025 - Decided on 14 February 2025 - "
        b"Section 50 NDPS Act and Section 531 BNSS 2023 bail compliance upheld.) Tj ET"
    )
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /MediaBox [0 0 612 792] /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(content)} >> stream\n".encode("ascii") + content + b"\nendstream endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for o in objs:
        offsets.append(len(out))
        out.extend(o)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    out.extend(f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(out)


def test_legal_research_ingest_dedupe_verify_and_hybrid_search(tmp_settings, tmp_db):
    eng = LegalResearchEngine(tmp_settings, tmp_db)

    # Preserve fictional sample judgment.
    smp = eng.register_sample_judgment(
        case_title="[Sample] Fictional v. State",
        citation="[Sample Citation - Replace via Admin]",
        court_name="Hypothetical Court",
        summary="Sample academic illustration for bail hearings.",
        statutes=["BNSS"],
    )
    assert smp["is_sample"] is True

    # Ingest authentic-format PDF bytes and test dedupe.
    pdf = _make_minimal_pdf_bytes()
    res1 = eng.ingest_pdf_bytes(
        pdf,
        pdf_url="https://api.sci.gov.in/supremecourt/2025/1234/order.pdf",
        court_code="SCI",
    )
    assert res1["ok"] is True
    assert res1["duplicate"] is False
    jdg = res1["judgment"]
    assert jdg["lifecycle_status"] == "pending_verification"
    assert "2025 INSC 412" in jdg["citation"]
    assert "NDPS Act, 1985" in jdg["statutes"]

    # Re-ingest same PDF -> duplicate prevented by SHA-256!
    res2 = eng.ingest_pdf_bytes(
        pdf,
        pdf_url="https://api.sci.gov.in/supremecourt/2025/1234/order_copy.pdf",
        court_code="SCI",
    )
    assert res2["ok"] is True
    assert res2["duplicate"] is True

    # Integrity can pass, but a fabricated fixture must NEVER become an authentic judgment.
    ver = eng.verify_judgment(jdg["id"])
    assert ver["ok"] is False
    assert ver["integrity_ok"] is True
    assert ver["status"] == "pending_verification"

    # Cannot approve/publish without explicit owner approval!
    with pytest.raises((SecurityError, ValueError)):
        eng.transition_status(jdg["id"], "approved_for_publication", actor="sci-research", owner_approved=False)

    with pytest.raises(ValueError):
        eng.transition_status(jdg["id"], "approved_for_publication", actor="owner", owner_approved=True)

    # Hybrid FTS5 + TF-IDF search locates the judgment and keeps sample intact.
    assert eng.hybrid_search("NDPS Section 50 Harjeet") == []
    hits = eng.hybrid_search("NDPS Section 50 Harjeet", scope="review")
    assert any(h["id"] == jdg["id"] for h in hits)
    assert len(eng.list_judgments(include_samples=True)) == 2


def test_metadata_extraction_handles_injection_without_fabrication():
    meta = extract_metadata_from_text("Short plain note with no citation.")
    assert meta["citation"] == ""
    assert meta["bench"] == ""


def test_bounded_prefix_pdf_hash_and_duplicate(tmp_settings, tmp_db):
    from hashlib import sha256
    pdf = b"\n" * 24 + _make_minimal_pdf_bytes()
    engine = LegalResearchEngine(tmp_settings, tmp_db)
    kwargs = dict(pdf_url="https://www.sci.gov.in/sci-get-pdf/", court_code="SCI")
    result = engine.ingest_pdf_bytes(pdf, **kwargs)
    assert result["ok"] and result["content_hash"] == sha256(pdf).hexdigest()
    assert result["judgment"]["verification"]["pdf_header_offset"] == 24
    assert engine.ingest_pdf_bytes(pdf, **kwargs)["duplicate"]
    assert engine.verify_judgment(result["judgment"]["id"])["integrity_ok"]
    assert not engine.ingest_pdf_bytes(b"x" + pdf, **kwargs)["ok"]


def test_public_discovery_parser_excludes_other_links():
    href = "/view-pdf/?diary_no=123452026&amp;type=j&amp;order_date=2026-12-18&amp;from=latest_judgements_order"
    html = f'<a href="{href}">Example test listing <span>18-Dec-2026</span></a>' * 2
    html += f'<a href="https://example.org{href}">Foreign link</a>'
    html += f'<a href="{href.replace("type=j", "type=o")}">Order link</a>'
    result = parse_sci_latest(html)
    assert len(result) == 1 and result[0]["decision_date"] == "2026-12-18"
    assert result[0]["status"] == "discovered_manual_review"


def test_month_filter_before_limit_and_excludes_other_months():
    def link(diary, day):
        return f'<a href="/view-pdf/?diary_no={diary}&amp;type=j&amp;order_date={day}&amp;from=latest_judgements_order">Court listing</a>'
    html = link("123452026", "2026-11-30") + link("223452026", "2026-12-01") + link("323452026", "2026-12-31") + link("423452026", "2027-01-01")
    assert [x["decision_date"] for x in parse_sci_latest(html, 1, month="2026-12")] == ["2026-12-01"]
    assert [x["decision_date"] for x in parse_sci_latest(html, 20, month="2026-12")] == ["2026-12-01", "2026-12-31"]
    with pytest.raises(ValueError):
        parse_sci_latest(html, month="2026-13")


def test_chief_monthly_discovery_and_verification_scoped():
    from datetime import datetime, timedelta, timezone
    from lexagent.chief import ChiefSupervisor
    chief = object.__new__(ChiefSupervisor)
    month = datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime("%Y-%m")
    tasks = {t["key"]: t for t in chief.plan_instruction("Discover judgments this month")["tasks"]}
    assert tasks["sci"]["input"]["month"] == month
    assert tasks["jver"]["input"]["month"] == month
    recent = {t["key"]: t for t in chief.plan_instruction("Discover recent judgments")["tasks"]}
    assert "month" not in recent["sci"]["input"]
