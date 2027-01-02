"""Authoritative Indian legal source registry and versioned ingestion pipeline.

Covers the 11 official judicial/legislative portals required for Civil and
Criminal Law Practice Academy verification. Preserves original bytes, hashes
exact untouched payloads, flags sparse/scanned PDFs honestly for OCR, and
strictly separates integrity checks from judicial authenticity.
Never circumvents CAPTCHAs, TLS verification, or access controls.
"""

from __future__ import annotations

import hashlib
import html
import io
import json
import os
import re
import shutil
import tempfile
from dataclasses import asdict, dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urljoin, urlsplit

import httpx
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from lexagent.config import Settings
from lexagent.db import Database, new_id, utc_now_iso
from lexagent.evidence_integrity import (
    DOC_KINDS, MAX_DOCUMENT_BYTES, bounded_text, check_hash, check_source, clean_payload, seal_document,
)
from lexagent.legal_research import CAPTCHA_MARKERS, _pdf_offset
from lexagent.pdf_signature import signature_report
from lexagent.security import (
    SecurityError,
    redact_secrets,
    scan_untrusted_text,
    sha256_bytes,
    validate_outbound_url,
)


@dataclass(frozen=True)
class AuthoritativeSource:
    code: str
    name: str
    portal_url: str
    canonical_hosts: Tuple[str, ...]
    category: str  # "legislation" | "gazette" | "apex_court" | "high_court" | "district_court" | "ecourts" | "state_gov" | "land_records"
    jurisdiction: str  # "India" | "Punjab" | "Sangrur"
    priority: int
    captcha_expected: bool = False
    notes: str = ""


AUTHORITATIVE_REGISTRY: Tuple[AuthoritativeSource, ...] = (
    AuthoritativeSource(
        code="INDIACODE",
        name="India Code (Central & State Acts)",
        portal_url="https://indiacode.gov.in/",
        canonical_hosts=("www.indiacode.nic.in", "indiacode.nic.in", "indiacode.gov.in", "www.indiacode.gov.in"),
        category="legislation",
        jurisdiction="India",
        priority=1,
        notes="Primary legislative source; legacy indiacode.nic.in redirects to indiacode.gov.in.",
    ),
    AuthoritativeSource(
        code="EGAZETTE",
        name="Gazette of India",
        portal_url="https://egazette.gov.in/",
        canonical_hosts=("egazette.gov.in", "www.egazette.gov.in"),
        category="gazette",
        jurisdiction="India",
        priority=2,
        notes="Official commencement notifications; TLS chain strictly verified (never bypassed).",
    ),
    AuthoritativeSource(
        code="SCI",
        name="Supreme Court of India",
        portal_url="https://www.sci.gov.in/",
        canonical_hosts=("sci.gov.in", "www.sci.gov.in", "api.sci.gov.in"),
        category="apex_court",
        jurisdiction="India",
        priority=3,
        notes="Primary apex-court portal for latest judgments (type=j) and vacation/daily orders (type=o).",
    ),
    AuthoritativeSource(
        code="SCR_SCI",
        name="Supreme Court Reports (SCR / eSCR)",
        portal_url="https://scr.sci.gov.in/",
        canonical_hosts=("scr.sci.gov.in", "escr.sci.gov.in"),
        category="apex_court",
        jurisdiction="India",
        priority=4,
        captcha_expected=True,
        notes="Official reported judgments; search forms may be CAPTCHA-gated (never bypassed).",
    ),
    AuthoritativeSource(
        code="PHHC",
        name="Punjab and Haryana High Court, Chandigarh",
        portal_url="https://highcourtchd.gov.in/",
        canonical_hosts=("highcourtchd.gov.in", "www.highcourtchd.gov.in", "phhc.gov.in", "www.phhc.gov.in"),
        category="high_court",
        jurisdiction="Punjab",
        priority=5,
        notes="Primary High Court for Punjab & Haryana; may refuse non-India cloud egress.",
    ),
    AuthoritativeSource(
        code="ECOURTS_SERVICES",
        name="eCourts Services",
        portal_url="https://services.ecourts.gov.in/",
        canonical_hosts=("services.ecourts.gov.in", "ecourts.gov.in"),
        category="ecourts",
        jurisdiction="India",
        priority=6,
        captcha_expected=True,
        notes="Case-status & orders portal; CAPTCHA-gated (never bypassed).",
    ),
    AuthoritativeSource(
        code="ECOURTS",
        name="eCourts Judgments Portal",
        portal_url="https://judgments.ecourts.gov.in/",
        canonical_hosts=("judgments.ecourts.gov.in",),
        category="ecourts",
        jurisdiction="India",
        priority=7,
        captcha_expected=True,
        notes="National judgment search; CAPTCHA-gated (never bypassed).",
    ),
    AuthoritativeSource(
        code="PUNJAB_GOV",
        name="Government of Punjab",
        portal_url="https://punjab.gov.in/",
        canonical_hosts=("punjab.gov.in", "www.punjab.gov.in"),
        category="state_gov",
        jurisdiction="Punjab",
        priority=8,
        notes="State notifications, rules, and official circulars.",
    ),
    AuthoritativeSource(
        code="REVENUE_PUNJAB",
        name="Punjab Revenue Department",
        portal_url="https://revenue.punjab.gov.in/",
        canonical_hosts=("revenue.punjab.gov.in", "www.revenue.punjab.gov.in"),
        category="land_records",
        jurisdiction="Punjab",
        priority=9,
        notes="Revenue manuals, court-fee notifications, and mutation/partition circulars.",
    ),
    AuthoritativeSource(
        code="JAMABANDI_PUNJAB",
        name="Punjab Land Records (Jamabandi)",
        portal_url="https://jamabandi.punjab.gov.in/",
        canonical_hosts=("jamabandi.punjab.gov.in", "www.jamabandi.punjab.gov.in"),
        category="land_records",
        jurisdiction="Punjab",
        priority=10,
        notes="Official Punjab Land Records Society portal (Fard, mutation, khasra/khatauni).",
    ),
    AuthoritativeSource(
        code="SANGRUR_DCOURTS",
        name="District Court Sangrur",
        portal_url="https://sangrur.dcourts.gov.in/",
        canonical_hosts=("sangrur.dcourts.gov.in", "districts.ecourts.gov.in"),
        category="district_court",
        jurisdiction="Sangrur",
        priority=11,
        notes="Local court roster, notifications, filing instructions, and cause lists for Sangrur.",
    ),
)

REGISTRY_BY_CODE: Dict[str, AuthoritativeSource] = {s.code: s for s in AUTHORITATIVE_REGISTRY}

AUTHORITATIVE_HOST_ALLOWLIST: Tuple[str, ...] = tuple(
    dict.fromkeys(h for src in AUTHORITATIVE_REGISTRY for h in src.canonical_hosts)
)


def approved_registry_hosts(settings: Settings) -> Tuple[str, ...]:
    """Combine runtime allowed hosts with the pinned official source registry."""
    return tuple(dict.fromkeys((*settings.allowed_hosts, *AUTHORITATIVE_HOST_ALLOWLIST)))


def probe_registry_source(source_code: str, settings: Settings, *, timeout_seconds: float = 10.0) -> Dict[str, Any]:
    """Strictly TLS-verified, SSRF-checked probe respecting redirects and CAPTCHAs."""
    code = source_code.strip().upper()
    if code == "GAZETTE":
        code = "EGAZETTE"
    src = REGISTRY_BY_CODE.get(code)
    if not src:
        raise ValueError(f"Unknown authoritative source code '{source_code}'.")
    allowed = approved_registry_hosts(settings)
    current = src.portal_url
    try:
        current = validate_outbound_url(current, allowed, resolve_dns=True)
        with httpx.Client(timeout=timeout_seconds, verify=True, follow_redirects=False) as client:
            for _ in range(4):
                with client.stream("GET", current, headers={"User-Agent": "LexAgent-AI/1.0 (Academic Legal Research)"}) as resp:
                    if resp.status_code in {301, 302, 303, 307, 308}:
                        loc = resp.headers.get("location", "")
                        if not loc:
                            return {
                                "code": code,
                                "name": src.name,
                                "url": current,
                                "reachable": False,
                                "status_code": resp.status_code,
                                "tls_verified": True,
                                "captcha_detected": None,
                                "manual_required": True,
                                "error": "Redirect missing Location header.",
                            }
                        current = validate_outbound_url(urljoin(current, loc), allowed, resolve_dns=True)
                        continue
                    sample = b""
                    for chunk in resp.iter_bytes():
                        sample += chunk
                        if len(sample) >= 80_000:
                            break
                    text = sample.decode("utf-8", errors="replace")
                    cap = bool(CAPTCHA_MARKERS.search(text))
                    ok = resp.status_code == 200
                    return {
                        "code": code,
                        "name": src.name,
                        "url": src.portal_url,
                        "final_url": current,
                        "jurisdiction": src.jurisdiction,
                        "category": src.category,
                        "reachable": ok,
                        "status_code": resp.status_code,
                        "tls_verified": True,
                        "captcha_detected": cap,
                        "manual_required": (not ok) or cap,
                        "error": None if ok else f"HTTP {resp.status_code}",
                        "checked_at": utc_now_iso(),
                    }
        return {
            "code": code,
            "name": src.name,
            "url": src.portal_url,
            "reachable": False,
            "status_code": None,
            "tls_verified": True,
            "captcha_detected": None,
            "manual_required": True,
            "error": "Too many redirects.",
            "checked_at": utc_now_iso(),
        }
    except Exception as exc:
        return {
            "code": code,
            "name": src.name,
            "url": src.portal_url,
            "jurisdiction": src.jurisdiction,
            "category": src.category,
            "reachable": False,
            "status_code": None,
            "tls_verified": False if "CERTIFICATE" in str(exc).upper() or "SSL" in str(exc).upper() else None,
            "captcha_detected": None,
            "manual_required": True,
            "error": redact_secrets(str(exc))[:240],
            "checked_at": utc_now_iso(),
        }


def probe_all_sources(settings: Settings, *, timeout_seconds: float = 10.0) -> List[Dict[str, Any]]:
    return [probe_registry_source(src.code, settings, timeout_seconds=timeout_seconds) for src in AUTHORITATIVE_REGISTRY]


class _SCIPublicListingParser(HTMLParser):
    """Parse both official judgments (type=j) and vacation/daily orders (type=o)."""

    def __init__(self, *, include_orders: bool = True) -> None:
        super().__init__(convert_charrefs=True)
        self.allowed_types = {"j", "o"} if include_orders else {"j"}
        self.candidates: List[Dict[str, str]] = []
        self.active: Optional[Dict[str, str]] = None
        self.parts: List[str] = []

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        if tag != "a":
            return
        self.active = None
        self.parts = []
        url = urljoin("https://www.sci.gov.in/", dict(attrs).get("href") or "")
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc != "www.sci.gov.in" or parsed.path != "/view-pdf/":
            return
        q = parse_qs(parsed.query)
        ptype = (q.get("type") or [""])[0]
        if ptype not in self.allowed_types or q.get("from") != ["latest_judgements_order"]:
            return
        diary = (q.get("diary_no") or [""])[0]
        order_date = (q.get("order_date") or [""])[0]
        if not re.fullmatch(r"\d{5,16}", diary):
            return
        try:
            date.fromisoformat(order_date)
        except ValueError:
            return
        self.active = {
            "official_viewer_url": url,
            "official_pdf_url": url.replace("/view-pdf/?", "/sci-get-pdf/?"),
            "decision_date": order_date,
            "diary_no": diary,
            "doc_kind": "order" if ptype == "o" else "judgment",
            "type_code": ptype,
        }

    def handle_data(self, data: str) -> None:
        if self.active is not None:
            self.parts.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self.active is not None:
            listing = " ".join(" ".join(self.parts).split())
            if listing and len(listing) <= 1200:
                self.candidates.append(
                    {
                        **self.active,
                        "listing": listing,
                        "court": "SCI",
                        "is_criminal": bool(re.search(r"\b(crl|criminal|slp\(crl\)|bail)\b", listing, re.I)),
                        "status": "discovered_manual_review",
                    }
                )
            self.active = None
            self.parts = []


def parse_sci_public_listings(
    html: str,
    *,
    limit: int = 20,
    month: Optional[str] = None,
    include_orders: bool = True,
) -> Dict[str, Any]:
    """Extract bounded public SCI judgment and order listings with honest coverage flags."""
    if month is not None:
        date.fromisoformat(month + "-01")
    parser = _SCIPublicListingParser(include_orders=include_orders)
    parser.feed(html)
    seen = set()
    out: List[Dict[str, str]] = []
    for item in parser.candidates:
        if month is not None and not item["decision_date"].startswith(month + "-"):
            continue
        key = (item["diary_no"], item["decision_date"], item["type_code"])
        if key not in seen:
            seen.add(key)
            out.append(item)
        if len(out) >= max(1, min(limit, 40)):
            break
    return {
        "candidates": out,
        "count": len(out),
        "requested_month": month,
        "include_orders": include_orders,
        "coverage": "bounded_public_latest_listing",
        "month_complete": False,
        "publication_status": "manual_review_required",
    }


def extract_pdf_pages(raw_bytes: bytes) -> Dict[str, Any]:
    """Extract per-page text from raw PDF bytes without modifying the original payload."""
    offset = _pdf_offset(raw_bytes)
    if offset is None:
        raise ValueError("Payload is not a valid PDF (missing %PDF- header within 1024 bytes).")
    reader = PdfReader(io.BytesIO(raw_bytes[offset:]))
    pages: List[Tuple[int, str]] = []
    for idx, page in enumerate(reader.pages, start=1):
        pages.append((idx, (page.extract_text() or "").strip()))
    full_text = "\n\n".join(txt for _, txt in pages if txt)
    page_count = max(1, len(pages))
    chars_per_page = len(full_text) / page_count
    ocr_required = chars_per_page < 40.0
    return {
        "pages": pages,
        "page_count": len(pages),
        "full_text": full_text,
        "chars_per_page": round(chars_per_page, 1),
        "leading_whitespace_bytes": offset,
        "ocr_required": ocr_required,
        "ocr_engine_available": bool(shutil.which("tesseract")),
    }


_SECTION_HEAD_RE = re.compile(
    r"(?m)^[ \t]*((?:Section|Sec\.|Article|Art\.|Order|Rule)\s+[0-9IVXLC]+[A-Z]?(?:\s*Rule\s+[0-9]+[A-Z]?)?(?:\s*\([0-9a-z]+\))?|\d+[A-Z]?\.\s+[A-Z][^\n]{3,90})"
)
_PARA_HEAD_RE = re.compile(r"(?m)^[ \t]*(?:¶\s*)?(?:\[(\d{1,4})\]|(\d{1,4})\.)[ \t]+")


def chunk_by_sections(page_texts: List[Tuple[int, str]], *, max_chars: int = 2400) -> List[Dict[str, Any]]:
    """Statutory section-level chunking preserving page and section identifiers."""
    chunks: List[Dict[str, Any]] = []
    for page_no, txt in page_texts:
        if not txt.strip():
            continue
        matches = list(_SECTION_HEAD_RE.finditer(txt))
        if not matches:
            for start in range(0, len(txt), max_chars):
                piece = txt[start : start + max_chars].strip()
                if piece:
                    chunks.append({"chunk_type": "section", "section_ref": "", "paragraph_no": None, "page_no": page_no, "text": piece})
            continue
        if matches[0].start() > 40:
            preamble = txt[: matches[0].start()].strip()
            if preamble:
                chunks.append({"chunk_type": "section", "section_ref": "preamble", "paragraph_no": None, "page_no": page_no, "text": preamble[:max_chars]})
        for i, m in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(txt)
            body = txt[m.start() : end].strip()
            ref = " ".join(m.group(1).split())[:80]
            for start in range(0, len(body), max_chars):
                piece = body[start : start + max_chars].strip()
                if piece:
                    chunks.append({"chunk_type": "section", "section_ref": ref, "paragraph_no": None, "page_no": page_no, "text": piece})
    return chunks


def chunk_by_paragraphs(page_texts: List[Tuple[int, str]], *, max_chars: int = 1800) -> List[Dict[str, Any]]:
    """Judgment paragraph-level chunking; never invents paragraph numbers when absent."""
    chunks: List[Dict[str, Any]] = []
    for page_no, txt in page_texts:
        if not txt.strip():
            continue
        matches = list(_PARA_HEAD_RE.finditer(txt))
        if not matches:
            blocks = [b.strip() for b in re.split(r"\n{2,}", txt) if b.strip()]
            for b in blocks:
                for start in range(0, len(b), max_chars):
                    piece = b[start : start + max_chars].strip()
                    if piece:
                        chunks.append({"chunk_type": "paragraph", "section_ref": "", "paragraph_no": None, "page_no": page_no, "text": piece})
            continue
        if matches[0].start() > 20:
            head = txt[: matches[0].start()].strip()
            if head:
                chunks.append({"chunk_type": "paragraph", "section_ref": "header", "paragraph_no": None, "page_no": page_no, "text": head[:max_chars]})
        for i, m in enumerate(matches):
            end = matches[i + 1].start() if i + 1 < len(matches) else len(txt)
            body = txt[m.start() : end].strip()
            para_str = m.group(1) or m.group(2)
            para_no = int(para_str) if para_str and para_str.isdigit() else None
            for start in range(0, len(body), max_chars):
                piece = body[start : start + max_chars].strip()
                if piece:
                    chunks.append({"chunk_type": "paragraph", "section_ref": "", "paragraph_no": para_no, "page_no": page_no, "text": piece})
    return chunks


_NON_ENACTED_DOC_KINDS = frozenset({"bill", "proposed_bill", "draft_bill", "draft_rules"})
_BILL_TITLE_RE = re.compile(r"\b(?:amendment\s+)?bill\s*(?:,|\s+no\.|\s+20\d{2}|\s*$)", re.I)


def is_bill_or_draft(doc_kind: str, title: str = "") -> bool:
    """Return True for legislative Bills or draft rules that are NOT enacted law."""
    dk = (doc_kind or "").strip().lower()
    if dk in _NON_ENACTED_DOC_KINDS:
        return True
    t = (title or "").strip()
    if dk in {"statute", "gazette", "rules", ""} and _BILL_TITLE_RE.search(t) and not re.search(r"\bact\s+(?:no\.\s*)?\d+\s+of\s+\d{4}\b", t, re.I):
        return True
    return False


def _infer_hierarchy_rank(source_code: str, text: str, doc_kind: str, title: str = "") -> int:
    """Higher integer = stronger legal authority. Used only for reranking."""
    if is_bill_or_draft(doc_kind, title):
        return 15
    if doc_kind in {"statute", "constitution", "gazette"} or source_code in {"INDIACODE", "EGAZETTE"}:
        return 100
    if doc_kind == "rules":
        return 80
    if source_code in {"SCI", "SCR_SCI"}:
        head = text[:2000]
        if re.search(r"\bconstitution\s+bench\b", head, re.I):
            return 95
        if re.search(r"\bthree[- ]judge|\b3[- ]judge", head, re.I):
            return 90
        return 85 if doc_kind == "judgment" else 75
    if source_code == "PHHC":
        return 70
    if source_code in {"ECOURTS", "ECOURTS_SERVICES"}:
        return 60
    if source_code in {"PUNJAB_GOV", "REVENUE_PUNJAB", "JAMABANDI_PUNJAB"}:
        return 55
    if source_code == "SANGRUR_DCOURTS":
        return 45
    return 10


def _collection_for_ingest(
    *,
    injection_safe: bool,
    ocr_required: bool,
    verified_origin: bool,
    requested: str,
    is_non_enacted: bool = False,
) -> str:
    if not injection_safe or requested == "quarantined":
        return "quarantined"
    if requested == "academy_content":
        return "academy_content"
    # Bills and draft rules MUST NEVER enter authoritative_source as enacted law.
    if is_non_enacted or ocr_required or not verified_origin:
        return "unverified_discovery"
    return requested if requested in {"authoritative_source", "unverified_discovery", "quarantined"} else "unverified_discovery"


def _store_original(corpus_dir: Path, raw_bytes: bytes, ext: str) -> Tuple[Path, str]:
    corpus_dir.mkdir(parents=True, exist_ok=True)
    digest = sha256_bytes(raw_bytes)
    target = corpus_dir / f"{digest}.{ext}"
    # Publish a complete file atomically, including under concurrent uploads.
    if not target.exists():
        fd, name = tempfile.mkstemp(prefix=".ingest-", dir=corpus_dir)
        try:
            with os.fdopen(fd, "wb") as dest:
                dest.write(raw_bytes)
                dest.flush()
                os.fsync(dest.fileno())
            try:
                os.link(name, target)
            except FileExistsError:
                pass
        finally:
            Path(name).unlink()
    if target.is_symlink() or not target.is_file() or target.stat().st_size != len(raw_bytes):
        raise ValueError("Stored original does not match incoming bytes.")
    if sha256_bytes(target.read_bytes()) != digest:
        raise ValueError("Stored original does not match incoming bytes.")
    return target, digest


def run_safe_local_ocr(
    raw_bytes: bytes,
    *,
    max_pages: int = 10,
    dpi: int = 200,
    languages: str = "eng+pan+hin",
    timeout_per_page: int = 25,
) -> Dict[str, Any]:
    """Safe, sandboxed local Tesseract OCR (shell=False, page-capped, timeout-bounded)."""
    import subprocess
    import tempfile

    if not shutil.which("tesseract") or not shutil.which("pdftoppm"):
        return {"ok": False, "ocr_engine": "unavailable", "pages": [], "error": "tesseract and/or pdftoppm not installed."}
    offset = _pdf_offset(raw_bytes)
    if offset is None:
        return {"ok": False, "ocr_engine": "tesseract", "pages": [], "error": "Invalid PDF payload."}
    allowed_langs = set(re.findall(r"[a-z]+", languages.lower()))
    safe_langs = "+".join(sorted(allowed_langs & {"eng", "pan", "hin", "osd"})) or "eng"
    capped_pages = max(1, min(int(max_pages), 40))
    capped_dpi = max(100, min(int(dpi), 300))

    pages_out: List[Tuple[int, str]] = []
    errors: List[str] = []
    with tempfile.TemporaryDirectory(prefix="lexagent_ocr_") as td:
        pdf_path = Path(td) / "input.pdf"
        pdf_path.write_bytes(raw_bytes[offset:])
        img_prefix = str(Path(td) / "pg")
        try:
            subprocess.run(
                ["pdftoppm", "-png", "-r", str(capped_dpi), "-f", "1", "-l", str(capped_pages), str(pdf_path), img_prefix],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=max(30, capped_pages * 10),
                shell=False,
            )
        except Exception as exc:
            return {"ok": False, "ocr_engine": "tesseract", "pages": [], "error": redact_secrets(str(exc))[:240]}
        img_files = sorted(Path(td).glob("pg-*.png"))
        for idx, img in enumerate(img_files, start=1):
            try:
                cp = subprocess.run(
                    ["tesseract", str(img), "stdout", "-l", safe_langs, "--psm", "6"],
                    check=True,
                    capture_output=True,
                    text=True,
                    timeout=timeout_per_page,
                    shell=False,
                )
                pages_out.append((idx, (cp.stdout or "").strip()))
            except Exception as exc:
                errors.append(f"p.{idx}: {redact_secrets(str(exc))[:120]}")
                pages_out.append((idx, ""))
    full_text = "\n\n".join(t for _, t in pages_out if t)
    return {
        "ok": bool(full_text.strip()),
        "ocr_engine": f"tesseract:{safe_langs}",
        "pages_processed": len(pages_out),
        "pages": pages_out,
        "full_text": full_text,
        "chars_extracted": len(full_text),
        "errors": errors,
    }


def extract_pdf_pages_bounded(
    raw_bytes: bytes,
    *,
    page_offset: int = 0,
    max_pages: Optional[int] = None,
) -> Dict[str, Any]:
    """Extract a bounded page window from large statutory PDFs without blowing RAM."""
    offset = _pdf_offset(raw_bytes)
    if offset is None:
        raise ValueError("Payload is not a valid PDF (missing %PDF- header within 1024 bytes).")
    reader = PdfReader(io.BytesIO(raw_bytes[offset:]))
    total_pages = len(reader.pages)
    start = max(0, min(int(page_offset), total_pages))
    end = total_pages if max_pages is None else min(total_pages, start + max(1, int(max_pages)))
    pages: List[Tuple[int, str]] = []
    for idx in range(start, end):
        pages.append((idx + 1, (reader.pages[idx].extract_text() or "").strip()))
    full_text = "\n\n".join(txt for _, txt in pages if txt)
    processed = max(1, len(pages))
    chars_per_page = len(full_text) / processed
    return {
        "pages": pages,
        "page_count": total_pages,
        "page_window": {"start": start + 1 if pages else 0, "end": end, "truncated": end < total_pages},
        "full_text": full_text,
        "chars_per_page": round(chars_per_page, 1),
        "leading_whitespace_bytes": offset,
        "ocr_required": chars_per_page < 40.0,
        "ocr_engine_available": bool(shutil.which("tesseract") and shutil.which("pdftoppm")),
    }


def _strict_json_pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON property.")
        result[key] = value
    return result


def _reject_json_constant(value):
    raise ValueError("Non-finite JSON value.")


def ingest_primary_bytes(
    db: Database,
    corpus_dir: Path,
    raw_bytes: bytes,
    *,
    source_code: str,
    official_url: str,
    title: str,
    doc_kind: str,
    jurisdiction: str = "India",
    citation: str = "",
    case_number: str = "",
    publication_date: str = "",
    effective_date: str = "",
    file_ext: str = "pdf",
    collection: str = "authoritative_source",
    verified_official_origin: bool = False,
    rag: Any = None,
    enable_ocr: bool = False,
    ocr_languages: str = "eng+pan+hin",
    ocr_max_pages: int = 10,
    max_pdf_pages: Optional[int] = None,
    pdf_page_offset: int = 0,
    expected_sha256: str | None = None,
) -> Dict[str, Any]:
    """Ingest untouched primary bytes into the Legal RAG store with deduplication & versioning."""
    from lexagent.legal_rag import ensure_legal_engine_schema

    from lexagent.legal_rag import COLLECTIONS

    if type(raw_bytes) is not bytes or not 0 < len(raw_bytes) <= MAX_DOCUMENT_BYTES:
        raise ValueError("Invalid document size.")
    if type(verified_official_origin) is not bool:
        raise ValueError("Invalid origin flag.")
    check_source(source_code, official_url, require_url=verified_official_origin)
    verified_official_origin = verified_official_origin and source_code in REGISTRY_BY_CODE
    for value, size, required in (
        (title, 300, True), (jurisdiction, 40, True), (citation, 120, False),
        (case_number, 120, False), (publication_date, 32, False), (effective_date, 32, False),
    ):
        bounded_text(value, size, required=required)
    if doc_kind not in DOC_KINDS or collection not in COLLECTIONS:
        raise ValueError("Invalid document kind or collection.")
    ext = file_ext.lower().lstrip(".")
    if ext not in {"pdf", "html", "txt", "json"}:
        raise ValueError("Unsupported document format.")
    digest = sha256_bytes(raw_bytes)
    if expected_sha256 is not None:
        check_hash(expected_sha256)
        if expected_sha256 != digest:
            raise ValueError("Document SHA-256 does not match.")
    decoded = ""
    if ext == "pdf":
        if not raw_bytes.lstrip().startswith(b"%PDF-"):
            raise ValueError("Invalid PDF header.")
    else:
        try:
            decoded = raw_bytes.decode("utf-8-sig").strip()
            bounded_text(decoded, MAX_DOCUMENT_BYTES, required=True)
            if ext == "json":
                data = json.loads(decoded, object_pairs_hook=_strict_json_pairs, parse_constant=_reject_json_constant)
                if not isinstance(data, (dict, list)):
                    raise ValueError("JSON document requires an object or array.")
            if ext == "html" and not re.match(r"<(?:!doctype\s+html\b|[a-z])", decoded, re.I):
                raise ValueError("Invalid HTML document.")
        except (UnicodeError, RecursionError):
            raise ValueError("Invalid document encoding or nesting.") from None
    ensure_legal_engine_schema(db)
    existing_exact = db.query_one("SELECT id, collection FROM legal_documents WHERE sha256 = ?", (digest,))
    if existing_exact and (not verified_official_origin or expected_sha256 is None):
        return {"ok": True, "duplicate": True, "duplicate_reason": "exact_sha256", "doc_id": existing_exact["id"],
                "sha256": digest, "collection": existing_exact["collection"]}

    trimmed_digest = ""
    page_texts: List[Tuple[int, str]] = []
    ocr_required = False
    ocr_engine_used = ""
    page_window_meta: Dict[str, Any] = {}
    ocr_available = bool(shutil.which("tesseract"))
    sig: Dict[str, Any] = {}
    leading_ws = 0
    if ext == "pdf":
        try:
            parsed = extract_pdf_pages_bounded(raw_bytes, page_offset=pdf_page_offset, max_pages=max_pdf_pages)
        except (PdfReadError, ValueError, RecursionError) as exc:
            raise ValueError("Malformed or unsupported PDF.") from exc
        if not parsed["pages"]:
            raise ValueError("PDF has no pages in the requested extraction window.")
        page_texts = parsed["pages"]
        full_text = parsed["full_text"]
        ocr_required = parsed["ocr_required"]
        page_window_meta = parsed.get("page_window", {})
        leading_ws = parsed["leading_whitespace_bytes"]
        if leading_ws > 0:
            trimmed_digest = sha256_bytes(raw_bytes[leading_ws:])
        if ocr_required and enable_ocr:
            ocr_res = run_safe_local_ocr(raw_bytes, max_pages=ocr_max_pages, languages=ocr_languages)
            if ocr_res["ok"]:
                page_texts = ocr_res["pages"]
                full_text = ocr_res["full_text"]
                ocr_engine_used = ocr_res["ocr_engine"]
                ocr_required = False
        sig = signature_report(raw_bytes)
    else:
        full_text = decoded
        page_texts = [(1, full_text)]

    raw_path, _ = _store_original(corpus_dir.resolve(), raw_bytes, ext)
    scan = scan_untrusted_text(full_text)
    active_html = ext == "html" and re.search(r"<\s*(?:script|iframe|object|embed|svg)\b", full_text, re.I)
    scan_text = html.unescape(full_text) if ext == "html" else full_text
    if ext == "json":
        scan_text = json.dumps(data, ensure_ascii=False)
    injection_safe = scan.safe and not active_html and clean_payload(title, citation, scan_text)
    non_enacted = is_bill_or_draft(doc_kind, title)
    final_collection = _collection_for_ingest(
        injection_safe=injection_safe,
        ocr_required=ocr_required,
        verified_origin=verified_official_origin,
        requested=collection,
        is_non_enacted=non_enacted,
    )

    canonical_key = re.sub(r"[^a-z0-9]+", "-", f"{source_code}-{citation or title}-{publication_date}".lower()).strip("-")[:140]
    if doc_kind in {"statute", "constitution", "gazette", "manual", "rules", "bill", "proposed_bill", "draft_bill", "draft_rules"}:
        chunks = chunk_by_sections(page_texts)
    else:
        chunks = chunk_by_paragraphs(page_texts)

    hierarchy = _infer_hierarchy_rank(source_code, full_text, doc_kind, title)
    doc_id = new_id("ldoc")
    now = utc_now_iso()
    leg_status = "bill_or_draft_not_enacted" if non_enacted else ("judicial_record" if doc_kind in {"judgment", "order"} else "enacted_or_notified")
    meta = {
        "integrity_only_not_authenticity": True,
        "leading_whitespace_bytes": leading_ws,
        "page_count": len(page_texts),
        "page_window": page_window_meta,
        "ocr_engine_available": ocr_available,
        "ocr_engine": ocr_engine_used,
        "legislative_status": leg_status,
        "enacted": not non_enacted if doc_kind not in {"judgment", "order"} else None,
        "injection_findings": list(scan.findings) if not injection_safe else [],
        "chunk_count": len(chunks),
    }

    with db.transaction() as conn:
        existing = conn.execute(
            "SELECT d.*, m.doc_id AS sealed, q.doc_id AS quarantined FROM legal_documents d "
            "LEFT JOIN legal_evidence_manifests m ON m.doc_id = d.id "
            "LEFT JOIN legal_evidence_quarantine q ON q.doc_id = d.id WHERE d.sha256 = ?", (digest,),
        ).fetchone()
        if existing:
            # An explicitly checksum-pinned, registered-source re-extraction can
            # replace discovery or a matching legacy row. It never trusts old indexed text.
            replace_existing = (
                expected_sha256 == digest and final_collection == "authoritative_source" and
                not existing["quarantined"] and existing["injection_safe"] and existing["integrity_ok"] and
                (existing["collection"] == "unverified_discovery" or
                 (existing["collection"] == "authoritative_source" and not existing["sealed"] and
                  existing["source_code"] == source_code and existing["official_url"] == official_url and
                  existing["canonical_key"] == canonical_key))
            )
            if not replace_existing:
                return {"ok": True, "duplicate": True, "duplicate_reason": "exact_sha256", "doc_id": existing["id"],
                        "sha256": digest, "collection": existing["collection"]}
            doc_id = existing["id"]
            conn.execute("DELETE FROM legal_chunks_fts WHERE doc_id = ?", (doc_id,))
            conn.execute("DELETE FROM legal_chunks WHERE doc_id = ?", (doc_id,))
            conn.execute("DELETE FROM legal_evidence_manifests WHERE doc_id = ?", (doc_id,))
        prev = conn.execute(
            "SELECT id, version FROM legal_documents WHERE canonical_key = ? AND collection = ? AND id != ? "
            "ORDER BY version DESC LIMIT 1", (canonical_key, final_collection, doc_id),
        ).fetchone()
        version = int(prev["version"]) + 1 if prev else 1
        supersedes_id = prev["id"] if prev and not existing else ""
        if existing and existing["collection"] == "authoritative_source":
            # Re-extracting older bytes must not rewrite the timeline.
            version = existing["version"]
            historical_parent = conn.execute(
                "SELECT id FROM legal_documents WHERE id = ? AND canonical_key = ? "
                "AND collection = 'authoritative_source' AND version < ?",
                (existing["supersedes_id"], canonical_key, version),
            ).fetchone()
            supersedes_id = historical_parent["id"] if historical_parent else ""
        fields = (
            "id", "canonical_key", "sha256", "trimmed_sha256", "source_code", "official_url", "title", "doc_kind",
            "collection", "jurisdiction", "citation", "case_number", "publication_date", "effective_date",
            "retrieved_at", "version", "supersedes_id", "raw_path", "integrity_ok", "authenticity_confirmed",
            "injection_safe", "ocr_required", "hierarchy_rank", "treatment_status", "signature_json", "meta_json",
        )
        updates = ", ".join(f"{field}=excluded.{field}" for field in fields if field not in {"id", "sha256"})
        conn.execute(
            f"INSERT INTO legal_documents ({', '.join(fields)}) VALUES ({', '.join('?' for _ in fields)}) "
            f"ON CONFLICT(id) DO UPDATE SET {updates}",
            (
                doc_id, canonical_key, digest, trimmed_digest, source_code, official_url,
                redact_secrets(title), doc_kind, final_collection, jurisdiction,
                citation, case_number, publication_date, effective_date, now, version, supersedes_id,
                str(raw_path), 1, 0, int(injection_safe), int(ocr_required), hierarchy,
                "unknown_incomplete", json.dumps(sig), json.dumps(meta),
            ),
        )
        from lexagent.legal_embeddings import EMBEDDINGS_SCHEMA_SQL, SubwordDenseEmbedder, pack_vector

        conn.execute(EMBEDDINGS_SCHEMA_SQL)
        if existing:
            conn.execute("DELETE FROM legal_chunk_embeddings WHERE doc_id = ?", (doc_id,))
        embedder = rag.embedder if (rag is not None and hasattr(rag, "embedder")) else SubwordDenseEmbedder()
        vec_texts = [f"{citation} {ch['section_ref']} {redact_secrets(ch['text'])}".strip() for ch in chunks]
        if final_collection == "quarantined":
            vecs = [None] * len(chunks)
        elif hasattr(embedder, "embed_batch"):
            vecs = embedder.embed_batch(vec_texts)
        else:
            vecs = [embedder.embed(vt) for vt in vec_texts]
        for idx, (ch, vec) in enumerate(zip(chunks, vecs), start=1):
            cid = f"{doc_id}_c{idx:04d}"
            safe_txt = redact_secrets(ch["text"])
            conn.execute(
                "INSERT INTO legal_chunks (id, doc_id, collection, chunk_type, section_ref, paragraph_no, page_no, jurisdiction, effective_date, hierarchy_rank, text) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (cid, doc_id, final_collection, ch["chunk_type"], ch["section_ref"], ch.get("paragraph_no"), ch["page_no"], jurisdiction, effective_date[:32], hierarchy, safe_txt),
            )
            if final_collection != "quarantined":
                conn.execute(
                    "INSERT INTO legal_chunks_fts (id, doc_id, collection, jurisdiction, section_ref, text) VALUES (?,?,?,?,?,?)",
                    (cid, doc_id, final_collection, jurisdiction, f"{citation} {ch['section_ref']}".strip(), safe_txt),
                )
                conn.execute(
                    "INSERT OR REPLACE INTO legal_chunk_embeddings (chunk_id, doc_id, collection, model_name, dims, neural_transformer, vec_blob, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (cid, doc_id, final_collection, embedder.model_name, len(vec), 1 if embedder.neural_transformer else 0, pack_vector(vec), now),
                )
        seal_document(db, conn, doc_id, "approved_source_pipeline" if verified_official_origin else "owner_upload")
    if rag is not None and not existing and supersedes_id and final_collection == "authoritative_source":
        rag.record_citation_edge(doc_id, supersedes_id, "supersedes", verified_by="ingestion_pipeline")
    return {
        "ok": True,
        "duplicate": False,
        "doc_id": doc_id,
        "canonical_key": canonical_key,
        "version": version,
        "supersedes_id": supersedes_id,
        "sha256": digest,
        "trimmed_sha256": trimmed_digest,
        "collection": final_collection,
        "chunks_indexed": len(chunks),
        "ocr_required": ocr_required,
        "ocr_engine": ocr_engine_used,
        "page_window": page_window_meta,
        "injection_safe": injection_safe,
        "integrity_only_not_authenticity": True,
        "authenticity_confirmed": False,
        "signature": sig,
        "raw_path": str(raw_path),
    }


def source_registry_view() -> List[Dict[str, Any]]:
    return [asdict(src) for src in AUTHORITATIVE_REGISTRY]
