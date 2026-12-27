"""Read-only evidence gate for Indian Legal Intelligence Database milestone counts.

This deliberately does not change LexAgent's existing judgment lifecycle, search,
publication state, or Firestore. Legacy lifecycle verification is not source proof.
Use python -m lexagent.corpus_audit --db PATH --pdf-dir PATH.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from typing import Any, Iterable
from urllib.parse import urlsplit

HASH_RE = re.compile(r"^[0-9a-f]{64}$")
SOURCE_HOSTS = {
    "SCI": {"sci.gov.in", "www.sci.gov.in", "api.sci.gov.in", "escr.sci.gov.in"},
    "PHHC": {"highcourtchd.gov.in", "www.highcourtchd.gov.in", "phhc.gov.in", "www.phhc.gov.in"},
}
COURT_TEXT = {
    "SCI": re.compile(r"\bsupreme court of india\b", re.I),
    "PHHC": re.compile(r"\b(?:high court of punjab (?:and|&) haryana|punjab (?:and|&) haryana high court)\b", re.I),
}
TARGETS = (10_000, 35_000, 100_000, 250_000, 500_000, 1_000_000)
VERIFIED_STATES = {"verified", "approved_for_publication", "published"}
MAX_PDF_BYTES = 25 * 1024 * 1024
MAX_PDF_PAGES = 1000


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def normalize_court(court: str) -> str:
    return "SCI" if court.upper() == "ESCR" else court.upper()


def permitted_source(court: str, url: str) -> bool:
    """Exact, court-specific HTTPS host, not just a generic app allowlist."""
    if not isinstance(url, str) or any(ord(ch) <= 32 or ord(ch) == 127 for ch in url):
        return False
    try:
        p = urlsplit(url)
        path = p.path
        # Block path traversal and ambiguous encodings. SCI's dedicated PDF API
        # has a known /supremecourt/<year>/<case>/<document>.pdf shape.
        if not path or path == "/" or p.fragment or "\\" in path:
            return False
        if re.search(r"%(?:2e|2f|5c)", path, re.I) or any(x in {".", ".."} for x in path.split("/")):
            return False
        if p.hostname == "api.sci.gov.in" and not re.fullmatch(
            r"/supremecourt/\d{4}/\d+/[^/]+\.pdf", path, re.I
        ):
            return False
        return (
            p.scheme == "https"
            and p.hostname in SOURCE_HOSTS.get(normalize_court(court), set())
            and p.username is None and p.password is None
            and p.port in (None, 443)
        )
    except (ValueError, AttributeError):
        return False


def make_source_receipt(*, court: str, requested_url: str, final_url: str,
                        data: bytes, fetched_at: str) -> dict[str, Any] | None:
    """Call only after the existing TLS-verified live HTTP 200 download path.

    Raw-byte ingestion does not call this. This is an internal process receipt,
    not a signed court certificate. It records the observed origin and byte hash.
    """
    court = normalize_court(court)
    if not permitted_source(court, requested_url) or not permitted_source(court, final_url):
        return None
    if not data.startswith(b"%PDF-") or len(data) > MAX_PDF_BYTES:
        return None
    return {
        "version": 1, "method": "official_https_fetch", "court": court,
        "requested_url": requested_url, "final_url": final_url,
        "http_status": 200, "tls_verified": True, "sha256": digest(data),
        "byte_count": len(data), "fetched_at": fetched_at,
    }


def _json(value: Any, default: Any) -> Any:
    try:
        return json.loads(value) if isinstance(value, str) else value if value is not None else default
    except (ValueError, TypeError):
        return default


def _receipt_valid(receipt: Any, court: str, row: dict[str, Any], raw: bytes) -> bool:
    if not isinstance(receipt, dict):
        return False
    try:
        timestamp = datetime.fromisoformat(str(receipt["fetched_at"]).replace("Z", "+00:00"))
        if timestamp.tzinfo is None:
            return False
    except (KeyError, ValueError, TypeError):
        return False
    return (
        receipt.get("version") == 1 and receipt.get("method") == "official_https_fetch"
        and receipt.get("court") == court and receipt.get("http_status") == 200
        and receipt.get("tls_verified") is True
        and receipt.get("sha256") == row.get("content_hash") == digest(raw)
        and receipt.get("byte_count") == len(raw)
        and receipt.get("requested_url") == row.get("pdf_url")
        and permitted_source(court, receipt.get("requested_url", ""))
        and permitted_source(court, receipt.get("final_url", ""))
        and permitted_source(court, row.get("official_source_url", ""))
    )


def _pdf_bytes(pdf_dir: Path, sha256: str) -> bytes | None:
    # Never trust a database's arbitrary local_pdf_path.
    if not isinstance(sha256, str) or not HASH_RE.fullmatch(sha256):
        return None
    root = pdf_dir.resolve()
    path = root / f"{sha256}.pdf"
    try:
        if path.is_symlink() or path.resolve().parent != root or not path.is_file():
            return None
        if path.stat().st_size > MAX_PDF_BYTES:
            return None
        with path.open("rb") as src:
            raw = src.read(MAX_PDF_BYTES + 1)
        return raw if len(raw) <= MAX_PDF_BYTES else None
    except OSError:
        return None


def paragraph_evidence(raw: bytes) -> tuple[list[dict[str, Any]], str, list[int], int]:
    """Independent full-page extraction and reproducible page-local text offsets.

    Blank-line-separated blocks are extraction units, not presumed official
    judgment paragraph numbers. Offset units are Unicode codepoints of pypdf's
    extracted page text. OCR is intentionally not guessed when extraction fails.
    """
    from io import BytesIO
    from pypdf import PdfReader

    reader = PdfReader(BytesIO(raw), strict=True)
    count = len(reader.pages)
    if not count or count > MAX_PDF_PAGES:
        raise ValueError("Unsupported page count; needs review")
    sha = digest(raw)
    evidence: list[dict[str, Any]] = []
    texts: list[str] = []
    empty: list[int] = []
    for page_no, page in enumerate(reader.pages, 1):
        page_text = page.extract_text() or ""
        texts.append(page_text)
        if not page_text.strip():
            empty.append(page_no)
            continue
        # Split on blank lines without altering byte/character provenance.
        cursor = 0
        for sep in re.finditer(r"\n[ \t\r]*\n", page_text):
            block = page_text[cursor:sep.start()]
            if block.strip():
                block_sha = digest(block.encode("utf-8"))
                evidence.append(_block(sha, page_no, cursor, sep.start(), block_sha))
            cursor = sep.end()
        block = page_text[cursor:]
        if block.strip():
            evidence.append(_block(sha, page_no, cursor, len(page_text), digest(block.encode("utf-8"))))
    return evidence, "\n\n".join(texts), empty, count


def _block(sha: str, page: int, start: int, end: int, text_sha: str) -> dict[str, Any]:
    return {"paragraph_id": f"p:{sha}:{page}:{start}:{end}", "page": page,
            "start_char": start, "end_char": end, "text_sha256": text_sha}


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip().casefold()


def audit_row(row: dict[str, Any], pdf_dir: Path) -> dict[str, Any]:
    court = normalize_court(str(row.get("court_code", "")))
    sha = row.get("content_hash")
    result: dict[str, Any] = {
        "schema_version": "1", "document_class": "judgment",
        "record_id": str(row.get("id", "")), "court": court,
        "source_id": {"SCI": "sci-daily-judgments", "PHHC": "phhc-orders-judgments"}.get(court, "legacy-unclassified"),
        "source_url": str(row.get("pdf_url") or row.get("official_source_url") or ""),
        "sha256": sha, "dataset_type": "candidate", "verification_status": "candidate",
        "legacy_lifecycle": row.get("lifecycle_status"), "paragraphs": [],
        "pages": None, "page_count": None, "extractor_version": None,
        "extraction_status": "not_audited", "issues": [], "publication_rights_status": "unreviewed",
        "indexed": False,
    }
    if row.get("is_sample") or court == "SAMPLE":
        result.update(dataset_type="educational", verification_status="candidate",
                      source_id="lexagent-educational")
        return result
    if row.get("lifecycle_status") == "rejected":
        result.update(dataset_type="quarantined", verification_status="quarantined",
                      issues=["legacy_rejected"])
        return result
    ver = _json(row.get("verification_json", row.get("verification")), {})
    if not isinstance(ver, dict):
        result["issues"].append("invalid_verification_metadata")
        return result
    # A legacy verified flag or user-supplied bytes are not independent source proof.
    receipt = ver.get("corpus_source_receipt")
    if not receipt:
        result["issues"].append("missing_official_fetch_receipt")
        return result
    if not permitted_source(court, result["source_url"]):
        result.update(dataset_type="quarantined", verification_status="quarantined",
                      issues=["court_source_url_not_allowlisted"])
        return result
    raw = _pdf_bytes(pdf_dir, sha)
    if raw is None:
        result["issues"].append("local_pdf_missing_or_outside_limits")
        return result
    if not raw.startswith(b"%PDF-") or digest(raw) != sha:
        result.update(dataset_type="quarantined", verification_status="quarantined",
                      issues=["pdf_hash_or_magic_mismatch"])
        return result
    if not _receipt_valid(receipt, court, row, raw):
        result.update(dataset_type="quarantined", verification_status="quarantined",
                      issues=["invalid_official_fetch_receipt"])
        return result
    result["verification_status"] = "source_matched"
    result["source_url"] = receipt["final_url"]
    result["source_receipt"] = receipt
    if row.get("lifecycle_status") not in VERIFIED_STATES or not row.get("verified_by_agent"):
        result["issues"].append("independent_lifecycle_review_pending")
        return result
    checks = ver.get("independent_checks")
    required = {"official_https_origin", "pdf_magic_bytes", "sha256_match",
                "text_extracted", "case_title_present", "injection_safe"}
    if not isinstance(checks, dict) or not all(checks.get(key) is True for key in required):
        result["issues"].append("independent_checks_missing_or_failed")
        return result
    try:
        paragraphs, text, empty_pages, pages = paragraph_evidence(raw)
    except Exception:
        result["issues"].append("full_pdf_extraction_failed")
        return result
    from pypdf import __version__ as pypdf_version
    result.update(pages=pages, page_count=pages,
                  extractor_version=f"pypdf {pypdf_version}; strict full-page extract_text",
                  extraction_status="needs_ocr" if empty_pages else "text_extracted")
    if empty_pages:
        result["issues"].append("empty_pages_require_ocr_or_review")
        result["empty_pages"] = empty_pages
        return result
    from lexagent.security import scan_untrusted_text
    if not scan_untrusted_text(text, source=result["source_url"]).safe:
        result.update(dataset_type="quarantined", verification_status="quarantined",
                      issues=["full_text_injection_quarantine"])
        return result
    ntext = _norm(text)
    if not COURT_TEXT[court].search(ntext[:16000]):
        result["issues"].append("court_identity_not_grounded")
    title = _norm(row.get("case_title"))
    if len(title) < 8 or title not in ntext or not re.search(r"\b(?:v\.|vs\.?|versus)\s", title):
        result["issues"].append("case_title_not_grounded")
    date = _norm(row.get("decision_date"))
    if not date or date not in ntext:
        result["issues"].append("decision_date_not_grounded")
    citation = _norm(row.get("citation"))
    cases = _json(row.get("case_numbers_json", row.get("case_numbers")), [])
    case_grounded = isinstance(cases, list) and any(_norm(c) and _norm(c) in ntext for c in cases)
    if not ((citation and citation in ntext) or case_grounded):
        result["issues"].append("citation_or_case_number_not_grounded")
    if len(ntext) < 80 or not paragraphs:
        result["issues"].append("insufficient_text_evidence")
    # Full evidence requires complete extraction and all conservative gates;
    # it does not imply a grant to republish or accuracy of every legal proposition.
    if not result["issues"]:
        result.update(dataset_type="authentic", verification_status="fully_verified",
                      paragraphs=paragraphs)
    return result


def audit_rows(rows: Iterable[dict[str, Any]], pdf_dir: Path,
               *, manifest: Any = None) -> dict[str, Any]:
    metrics: Counter[str] = Counter({
        "candidate": 0, "source_matched": 0, "fully_verified": 0,
        "indexed": 0, "quarantined": 0, "excluded_educational": 0,
        "duplicate": 0, "total_rows": 0,
    })
    issues: Counter[str] = Counter()
    verified_by_court: Counter[str] = Counter()
    seen_hashes: set[str] = set()
    for row in rows:
        record = audit_row(row, pdf_dir)
        state = "excluded_educational" if record["dataset_type"] == "educational" else record["verification_status"]
        if state in {"source_matched", "fully_verified"}:
            sha = record["sha256"]
            if sha in seen_hashes:
                record.update(verification_status="candidate", dataset_type="candidate", paragraphs=[])
                record["issues"].append("duplicate_content_hash")
                state = "duplicate"
            else:
                seen_hashes.add(sha)
        metrics["total_rows"] += 1
        metrics[state] += 1
        issues.update(record["issues"])
        if state == "fully_verified":
            verified_by_court[record["court"]] += 1
        if manifest is not None:
            manifest.write(json.dumps(record, ensure_ascii=False) + "\n")
    # These workflow buckets are mutually exclusive. Source-matched total includes
    # the fully verified subset, for dashboard funnel use.
    authenticated = metrics["fully_verified"]
    return {
        "schema_version": "1", "metrics": dict(metrics),
        "source_matched_total": metrics["source_matched"] + authenticated,
        "authenticated_unique": authenticated,
        "verified_by_court": dict(sorted(verified_by_court.items())),
        "discrepancies": dict(sorted(issues.items())),
        "milestones": {str(target): {"reached": authenticated >= target,
                                     "remaining": max(0, target - authenticated)} for target in TARGETS},
        "notes": ["No network calls, LLMs, publication, or database writes.",
                  "Existing FTS indexes are not certified by this audit; indexed=0 means not measured.",
                  "Full verification is automated source and evidence gating, not legal analysis or republication approval."],
    }


def audit_db(db_path: Path, pdf_dir: Path, *, manifest: Any = None) -> dict[str, Any]:
    uri = db_path.resolve().as_uri() + "?mode=ro"
    with sqlite3.connect(uri, uri=True) as conn:
        conn.execute("PRAGMA query_only = ON")
        conn.row_factory = sqlite3.Row
        # Cursor streams rows; skip extracted text and arbitrary local path.
        rows = conn.execute("SELECT id,content_hash,court_code,case_title,citation,"
                            "case_numbers_json,decision_date,official_source_url,pdf_url,"
                            "lifecycle_status,is_sample,verification_json,verified_by_agent "
                            "FROM judgments ORDER BY id")
        return audit_rows((dict(row) for row in rows), pdf_dir, manifest=manifest)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path, help="LexAgent SQLite judgment snapshot")
    parser.add_argument("--pdf-dir", required=True, type=Path, help="Directory of SHA256.pdf originals")
    parser.add_argument("--manifest", type=Path, help="Optional NEW JSONL evidence manifest (no text or case names)")
    args = parser.parse_args(argv)
    if args.manifest:
        with args.manifest.open("x", encoding="utf-8") as fp:
            report = audit_db(args.db, args.pdf_dir, manifest=fp)
    else:
        report = audit_db(args.db, args.pdf_dir)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
