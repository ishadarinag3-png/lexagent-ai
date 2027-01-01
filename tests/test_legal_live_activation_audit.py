"""Unit tests for Bill-vs-Act isolation, bilingual legal terminology expansion,
and blind cross-engine interop adapter (LexVerify / Qwen).
"""

from __future__ import annotations

from pathlib import Path

from lexagent.db import Database
from lexagent.legal_interop import SCHEMA_VERSION, dispatch_cross_engine_verification
from lexagent.legal_rag import HybridLegalRAG, ensure_legal_engine_schema
from lexagent.legal_sources import ingest_primary_bytes, is_bill_or_draft
from lexagent.legal_terminology import expand_multilingual_query
from lexagent.pdf_signature import signature_report


def test_bill_never_enters_authoritative_source(tmp_path: Path):
    assert is_bill_or_draft("bill", "Punjab Land Revenue (Amendment) Bill, 2025") is True
    assert is_bill_or_draft("gazette", "The Punjab Land Revenue (Amendment) Bill, 2025 (Bill No. 29-PLA-2025)") is True
    assert is_bill_or_draft("statute", "The Punjab Land Revenue Act, 1887 (Punjab Act No. 17 of 1887)") is False
    assert is_bill_or_draft("gazette", "Punjab Land Revenue (Amendment) Act, 2011 (Punjab Act No. 15 of 2011)") is False

    db = Database(tmp_path / "bill.db")
    ensure_legal_engine_schema(db)
    rag = HybridLegalRAG(db)
    res = ingest_primary_bytes(
        db,
        tmp_path / "corpus",
        b"A Bill further to amend the Punjab Land Revenue Act, 1887.",
        source_code="NEVA_PUNJAB_GOV",
        official_url="https://neva.punjab.gov.in/bills/29-PLA-2025.pdf",
        title="The Punjab Land Revenue (Amendment) Bill, 2025 (Bill No. 29-PLA-2025)",
        doc_kind="gazette",
        jurisdiction="Punjab",
        file_ext="txt",
        collection="authoritative_source",
        verified_official_origin=True,
        rag=rag,
    )
    assert res["collection"] == "unverified_discovery"
    row = db.query_one("SELECT collection, hierarchy_rank, meta_json FROM legal_documents WHERE id=?", (res["doc_id"],))
    assert row["collection"] == "unverified_discovery"
    assert row["hierarchy_rank"] == 15
    assert "bill_or_draft_not_enacted" in row["meta_json"]
    # Must NOT be retrievable as independent evidence of law
    assert rag.search("Punjab Land Revenue Bill 2025", evidence_only=True) == []


def test_bilingual_legal_terminology_expansion():
    pa = expand_multilingual_query("ਅਰਜ਼ੀ-ਦਾਵਾ ਖਾਰਜ ਕਰਨਾ ਘੱਟ ਕੀਮਤ ਅਤੇ ਸਟੈਂਪ ਪੇਪਰ")
    assert pa["script"] == "pa"
    assert "plaint" in pa["expanded"].lower()
    assert "rejection" in pa["expanded"].lower()
    assert "Order VII Rule 11 CPC" in pa["statute_hints"]

    hi = expand_multilingual_query("हत्या के लिए मृत्युदंड या आजीवन कारावास की सजा")
    assert hi["script"] == "hi"
    assert "murder" in hi["expanded"].lower()
    assert "Section 103 BNS" in hi["statute_hints"]

    en = expand_multilingual_query("Order VII Rule 11 CPC rejection of plaint")
    assert en["script"] == "en"
    assert en["expanded"] == en["original"]


def test_cross_engine_adapter_reports_not_configured_honestly():
    res = dispatch_cross_engine_verification(
        "Under Section 41 SRA an injunction cannot be granted to restrain judicial proceedings.",
        jurisdiction="Punjab",
        lexverify_url="",
        qwen_url="",
    )
    assert res["schema_version"] == SCHEMA_VERSION
    assert res["blind_to_proposer"] is True
    assert res["connected_engines"] == 0
    assert res["engines"]["lexverify-indian-law"]["engine_connected"] is False
    assert res["engines"]["lexverify-indian-law"]["status"] == "not_configured"
    assert res["engines"]["qwen-legal-verifier"]["engine_connected"] is False
    assert res["engines"]["qwen-legal-verifier"]["status"] == "not_configured"
    assert res["publication_allowed"] is False


def test_signature_report_honest_on_unsigned():
    rep = signature_report(b"%PDF-1.4\n%%EOF\n")
    assert rep["as_served"]["present"] is False
    assert rep["as_served"]["valid"] is False
    assert rep["revocation_checked"] is False
