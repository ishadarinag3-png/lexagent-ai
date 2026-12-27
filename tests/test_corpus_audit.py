"""Synthetic offline fixtures only. Never import these into a legal corpus."""
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx

from lexagent.config import Settings
from lexagent.db import Database
from lexagent.legal_research import LegalResearchEngine
from lexagent.corpus_audit import audit_db, audit_row, audit_rows, digest, make_source_receipt, permitted_source

URL = "https://api.sci.gov.in/supremecourt/2020/999999/fixture_Judgement_14-Feb-2020.pdf"
TEXT = ("SUPREME COURT OF INDIA - Test Fixture Alpha v. Test Fixture Beta - "
        "Criminal Appeal No. 999999 of 2020 - 14 February 2020 - "
        "Synthetic evidence test only. This fictional text is not a real judgment.")


def synthetic_pdf():
    payload = f"BT /F1 12 Tf 40 720 Td ({TEXT}) Tj ET".encode("ascii")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /MediaBox [0 0 612 792] /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(payload)} >> stream\n".encode() + payload + b"\nendstream endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref = len(out)
    out.extend(b"xref\n0 6\n0000000000 65535 f \n")
    for offset in offsets:
        out.extend(f"{offset:010d} 00000 n \n".encode())
    out.extend(f"trailer << /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(out)


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.settings = Settings(data_dir=self.root)
        self.settings.ensure_dirs()
        self.db = Database(self.settings.db_path)
        self.engine = LegalResearchEngine(self.settings, self.db)
        self.raw = synthetic_pdf()

    def row(self, **overrides):
        sha = digest(self.raw)
        (self.settings.downloads_dir / f"{sha}.pdf").write_bytes(self.raw)
        receipt = make_source_receipt(court="SCI", requested_url=URL, final_url=URL,
                                      data=self.raw, fetched_at="2026-01-01T00:00:00Z")
        checks = dict.fromkeys(("official_https_origin", "pdf_magic_bytes", "sha256_match",
                               "text_extracted", "case_title_present", "injection_safe"), True)
        return dict(dict(id="fixture", court_code="SCI", content_hash=sha, pdf_url=URL,
                         official_source_url=URL, case_title="Test Fixture Alpha v. Test Fixture Beta",
                         decision_date="14 February 2020", case_numbers_json='["Criminal Appeal No. 999999 of 2020"]',
                         citation="", lifecycle_status="verified", verified_by_agent="fixture-verifier",
                         is_sample=0, verification_json=json.dumps({"corpus_source_receipt": receipt,
                                                                    "independent_checks": checks})),
                    **overrides)

    def test_exact_host_and_receipt_identity(self):
        for u in ("https://api.sci.gov.in.evil.test/doc.pdf", "http://api.sci.gov.in/doc.pdf",
                  "https://github.com/repo/doc.pdf", "https://user@api.sci.gov.in/doc.pdf",
                  "https://api.sci.gov.in:444/doc.pdf",
                  "https://api.sci.gov.in/fake.pdf",
                  "https://api.sci.gov.in/supremecourt/2020/999999/../fake.pdf",
                  "https://api.sci.gov.in/supremecourt/2020/999999/%2e%2e.pdf"):
            self.assertFalse(permitted_source("SCI", u))
        self.assertFalse(permitted_source("PHHC", URL))
        self.assertTrue(permitted_source("ESCR", URL))

    def test_full_evidence_and_milestone_deduplication(self):
        row = self.row()
        out = audit_row(row, self.settings.downloads_dir)
        self.assertEqual(out["verification_status"], "fully_verified", out["issues"])
        p = out["paragraphs"][0]
        self.assertEqual(p["page"], 1)
        self.assertEqual(p["paragraph_id"], f"p:{row['content_hash']}:1:{p['start_char']}:{p['end_char']}")
        manifest = io.StringIO()
        report = audit_rows([row, dict(row, id="fixture-copy"), dict(row, is_sample=1)],
                            self.settings.downloads_dir, manifest=manifest)
        self.assertEqual(report["authenticated_unique"], 1)
        self.assertEqual(report["metrics"]["duplicate"], 1)
        self.assertEqual(report["metrics"]["excluded_educational"], 1)
        self.assertEqual(report["metrics"]["indexed"], 0)
        self.assertEqual(report["milestones"]["10000"]["remaining"], 9999)
        records = [json.loads(line) for line in manifest.getvalue().splitlines()]
        self.assertEqual(records[0]["schema_version"], "1")
        self.assertEqual(records[0]["document_class"], "judgment")
        self.assertEqual(records[0]["page_count"], 1)
        self.assertTrue(records[0]["extractor_version"].startswith("pypdf"))
        self.assertEqual(records[0]["extraction_status"], "text_extracted")
        self.assertEqual(records[0]["source_id"], "sci-daily-judgments")
        self.assertNotIn(TEXT, manifest.getvalue())

    def test_receipt_missing_not_counted_despite_verified_lifecycle(self):
        out = audit_row(self.row(verification_json='{}'), self.settings.downloads_dir)
        self.assertEqual(out["verification_status"], "candidate")
        self.assertIn("missing_official_fetch_receipt", out["issues"])

    def test_hash_mismatch_quarantines(self):
        row = self.row()
        (self.settings.downloads_dir / f"{row['content_hash']}.pdf").write_bytes(self.raw + b"tampered")
        out = audit_row(row, self.settings.downloads_dir)
        self.assertEqual(out["verification_status"], "quarantined")

    def test_missing_identity_not_fully_verified(self):
        out = audit_row(self.row(decision_date="01 January 2000"), self.settings.downloads_dir)
        self.assertEqual(out["verification_status"], "source_matched")
        self.assertIn("decision_date_not_grounded", out["issues"])

    def test_direct_byte_ingestion_and_education_have_zero_count(self):
        res = self.engine.ingest_pdf_bytes(self.raw, pdf_url=URL, court_code="SCI")
        self.assertTrue(res["ok"])
        self.assertTrue(self.engine.verify_judgment(res["judgment"]["id"])["ok"])
        self.engine.register_sample_judgment(case_title="[Sample] Offline fixture",
                                            citation="[Sample] not real", court_name="Fictional",
                                            summary="Educational only", statutes=[])
        report = audit_db(self.settings.db_path, self.settings.downloads_dir)
        self.assertEqual(report["metrics"]["candidate"], 1)
        self.assertEqual(report["metrics"]["excluded_educational"], 1)
        self.assertEqual(report["authenticated_unique"], 0)
        self.assertNotIn("corpus_source_receipt", self.engine.get_judgment(res["judgment"]["id"])["verification"])

    def test_live_fetch_entry_point_uses_mock_network_only(self):
        # MockTransport never reaches the Internet. Receipt exercises wiring only.
        client = httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=self.raw)), follow_redirects=False)
        with patch("lexagent.legal_research.httpx.Client", return_value=client), \
             patch("lexagent.legal_research.validate_outbound_url", side_effect=lambda u, *a, **kw: u):
            res = self.engine.fetch_pdf_and_stage(URL, court_code="SCI")
        receipt = self.engine.get_judgment(res["judgment"]["id"])["verification"]["corpus_source_receipt"]
        self.assertEqual(receipt["sha256"], digest(self.raw))
        self.assertEqual(receipt["final_url"], URL)
        self.assertEqual(audit_db(self.settings.db_path, self.settings.downloads_dir)["metrics"]["source_matched"], 1)

    def test_cross_court_fetch_does_not_add_receipt(self):
        client = httpx.Client(transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=self.raw)), follow_redirects=False)
        with patch("lexagent.legal_research.httpx.Client", return_value=client), \
             patch("lexagent.legal_research.validate_outbound_url", side_effect=lambda u, *a, **kw: u):
            res = self.engine.fetch_pdf_and_stage(URL, court_code="PHHC")
        self.assertNotIn("corpus_source_receipt", self.engine.get_judgment(res["judgment"]["id"])["verification"])


if __name__ == "__main__":
    unittest.main()
