"""Autonomous Indian Legal Research & Judgment Authenticity Verification Engine."""

from __future__ import annotations

import json
import io
import math
import re
import shutil
from collections import Counter
from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlsplit, parse_qs

import httpx
from pypdf import PdfReader

from lexagent.config import Settings
from lexagent.db import Database, new_id, utc_now_iso
from lexagent.pdf_signature import signature_report
from lexagent.security import (
    SecurityError,
    redact_secrets,
    scan_untrusted_text,
    sha256_bytes,
    sha256_text,
    validate_outbound_url,
)

# Authority is deliberately fail-closed until independent verification has
# been recorded. Status alone is not evidence; no existing row is promoted.
AUTHORITY_SQL = """is_sample = 0
    AND lifecycle_status IN ('verified','approved_for_publication','published')
    AND CASE WHEN json_valid(verification_json) THEN
        json_type(verification_json, '$.authenticity_confirmed') = 'true'
        AND json_type(verification_json, '$.injection_safe') = 'true'
    ELSE 0 END"""


# Official authorized repositories prioritized per Master Directive §7.
@dataclass(frozen=True)
class CourtSource:
    code: str
    name: str
    portal_url: str
    discovery_url: str
    priority: int
    notes: str


OFFICIAL_SOURCES: Tuple[CourtSource, ...] = (
    CourtSource(
        code="SCI",
        name="Supreme Court of India",
        portal_url="https://www.sci.gov.in/",
        discovery_url="https://api.sci.gov.in/",
        priority=1,
        notes="Primary official repository for Supreme Court judgments and api.sci.gov.in PDFs.",
    ),
    CourtSource(
        code="ESCR",
        name="Electronic Supreme Court Reports (eSCR)",
        portal_url="https://escr.sci.gov.in/",
        discovery_url="https://escr.sci.gov.in/",
        priority=2,
        notes="Official digital Supreme Court Reports; may timeout outside India.",
    ),
    CourtSource(
        code="PHHC",
        name="Punjab and Haryana High Court, Chandigarh",
        portal_url="https://highcourtchd.gov.in/",
        discovery_url="https://highcourtchd.gov.in/?trs=judgements",
        priority=3,
        notes="Primary High Court for Punjab; often restricts non-India egress or requires CAPTCHA.",
    ),
    CourtSource(
        code="ECOURTS",
        name="eCourts Judgments Portal",
        portal_url="https://judgments.ecourts.gov.in/",
        discovery_url="https://judgments.ecourts.gov.in/",
        priority=4,
        notes="National High Court / District Court judgment search (uses CAPTCHA; never bypassed).",
    ),
    CourtSource(
        code="INDIACODE",
        name="India Code (Consolidated Acts)",
        portal_url="https://www.indiacode.nic.in/",
        discovery_url="https://www.indiacode.nic.in/",
        priority=5,
        notes="Official central legislation repository (BNS, BNSS, BSA, NDPS, NI Act, SC/ST Act).",
    ),
    CourtSource(
        code="EGAZETTE",
        name="Gazette of India",
        portal_url="https://egazette.gov.in/",
        discovery_url="https://egazette.gov.in/",
        priority=6,
        notes="Official commencement notifications; TLS verified strictly (never bypassed if cert chain fails).",
    ),
)

CAPTCHA_MARKERS = re.compile(r"(captcha|recaptcha|hcaptcha|enter\s+the\s+code\s+shown|are\s+you\s+a\s+robot|cf-turnstile)", re.I)

PDF_LINK_RE = re.compile(r"""https://api\.sci\.gov\.in/supremecourt/[^\s"'<>\\]+\.pdf""", re.I)
REL_PDF_RE = re.compile(r"""href=["']([^"']+\.pdf(?:\?[^"']*)?)["']""", re.I)

# Valid judgment lifecycle transitions.
VALID_TRANSITIONS: Dict[str, Tuple[str, ...]] = {
    "discovered": ("downloaded", "rejected"),
    "downloaded": ("pending_verification", "rejected"),
    "pending_verification": ("verified", "rejected"),
    "verified": ("approved_for_publication", "rejected"),
    "rejected": ("pending_verification",),
    "approved_for_publication": ("published", "rejected"),
    "published": (),
}

STATUTE_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("Bharatiya Nyaya Sanhita, 2023 (BNS)", re.compile(r"\b(?:BNS|Bharatiya\s+Nyaya\s+Sanhita)\b", re.I)),
    ("Bharatiya Nagarik Suraksha Sanhita, 2023 (BNSS)", re.compile(r"\b(?:BNSS|Bharatiya\s+Nagarik\s+Suraksha\s+Sanhita)\b", re.I)),
    ("Bharatiya Sakshya Adhiniyam, 2023 (BSA)", re.compile(r"\b(?:BSA|Bharatiya\s+Sakshya\s+Adhiniyam)\b", re.I)),
    ("Indian Penal Code, 1860 (IPC)", re.compile(r"\b(?:IPC|Indian\s+Penal\s+Code)\b", re.I)),
    ("Code of Criminal Procedure, 1973 (CrPC)", re.compile(r"\b(?:Cr\.?\s*P\.?\s*C\.?|Code\s+of\s+Criminal\s+Procedure)\b", re.I)),
    ("Indian Evidence Act, 1872 (IEA)", re.compile(r"\b(?:IEA|Indian\s+Evidence\s+Act|Evidence\s+Act,?\s*1872)\b", re.I)),
    ("Constitution of India", re.compile(r"\b(?:Constitution\s+of\s+India|Article\s+(?:14|19|20|21|22|32|136|142|226))\b", re.I)),
    ("NDPS Act, 1985", re.compile(r"\bNDPS\b|\bNarcotic\s+Drugs\s+and\s+Psychotropic\s+Substances\b", re.I)),
    ("Negotiable Instruments Act, 1881", re.compile(r"\b(?:NI\s+Act|Negotiable\s+Instruments\s+Act|Section\s+138)\b", re.I)),
    ("POCSO Act, 2012", re.compile(r"\bPOCSO\b", re.I)),
    ("Juvenile Justice Act, 2015", re.compile(r"\bJuvenile\s+Justice\b", re.I)),
    ("SC/ST (PoA) Act, 1989", re.compile(r"\b(?:SC/ST|Prevention\s+of\s+Atrocities)\b", re.I)),
    ("Arms Act, 1959", re.compile(r"\bArms\s+Act\b", re.I)),
    ("PMLA, 2002", re.compile(r"\b(?:PMLA|Prevention\s+of\s+Money\s+Laundering)\b", re.I)),
)

SECTION_RE = re.compile(r"\b(?:Section|Sec\.?|s\.|Article|Art\.)\s*(\d+[A-Z]?(?:\s*\(\d+\))?)", re.I)
INSC_RE = re.compile(r"\b(20\d{2})\s+INSC\s+(\d+)\b")
CASE_NO_RE = re.compile(
    r"\b((?:Criminal|Civil|Writ|SLP|CRL\.?A\.?|CRA-S|CRM-M|CRWP|W\.?P\.?)\s*(?:\([^)]+\))?\s*(?:No\.?|Nos\.?)?\s*[\d,\s/\-]+(?:of\s+20\d{2}|\d{4}))",
    re.I,
)
DATE_RE = re.compile(
    r"\b(\d{1,2}(?:st|nd|rd|th)?\s+(?:January|February|March|April|May|June|July|August|September|October|November|December),?\s+20\d{2}|\d{2}[./-]\d{2}[./-]20\d{2})\b",
    re.I,
)
SIGNATURE_DATE_RE = re.compile(
    r"NEW\s+DELHI\s*[;,:]?\s*((?:January|February|March|April|May|June|July|August|September|October|November|December)"
    r"\s+\d{1,2}(?:st|nd|rd|th)?\s*,?\s*20\d{2}|\d{1,2}(?:st|nd|rd|th)?\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s*,?\s*20\d{2})", re.I)
VS_TITLE_RE = re.compile(r"([A-Z][A-Za-z0-9 .,'&()-]{2,80}\s+(?:v\.|vs\.?|versus)\s+[A-Z][A-Za-z0-9 .,'&()-]{2,80})", re.I)
OVERRULE_RE = re.compile(r"\b(overrul(?:ed|es|ing)|distinguish(?:ed|es|ing)|per\s+incuriam|set\s+aside)\b", re.I)

SUBJECT_KEYWORDS: Dict[str, Tuple[str, ...]] = {
    "bail_and_custody": ("bail", "anticipatory", "custody", "remand", "arrest", "default bail", "439", "438", "482", "483"),
    "ndps_narcotics": ("ndps", "narcotic", "contraband", "commercial quantity", "52a", "section 50", "section 37"),
    "quashing_and_writs": ("quash", "fir", "inherent powers", "article 226", "habeas corpus", "482 crpc", "528 bnss"),
    "evidence_and_trial": ("evidence", "witness", "cross-examination", "bsa", "section 65b", "section 63", "circumstantial", "confession"),
    "appeals_and_sentencing": ("conviction", "acquittal", "sentence", "appeal", "murder", "302", "103 bns", "culpable homicide"),
    "economic_and_ni": ("138", "cheque", "negotiable instruments", "cheating", "forgery", "pmla", "fraud"),
    "special_statutes": ("pocso", "juvenile", "sc/st", "arms act", "excise", "domestic violence"),
}


SIGN_IN_PATH = re.compile(r"log[-_]?in|sign[-_]?in|/auth|/sso|//accounts\.", re.IGNORECASE)


def _pdf_offset(raw: bytes) -> Optional[int]:
    """Accept bounded ASCII whitespace before PDF header; hash the untouched bytes."""
    prefix = raw[:1029]
    offset = len(prefix) - len(prefix.lstrip(b" \t\r\n"))
    return offset if offset <= 1024 and raw[offset:offset + 5] == b"%PDF-" else None


class _SCILatestParser(HTMLParser):
    """Read only public official latest-judgment anchors, not search forms."""
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.candidates: List[Dict[str, str]] = []
        self.active: Optional[Dict[str, str]] = None
        self.parts: List[str] = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        self.active = None
        self.parts = []
        url = urljoin("https://www.sci.gov.in/", dict(attrs).get("href") or "")
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc != "www.sci.gov.in" or parsed.path != "/view-pdf/":
            return
        q = parse_qs(parsed.query)
        if q.get("type") != ["j"] or q.get("from") != ["latest_judgements_order"]:
            return
        diary = q.get("diary_no", [""])[0]
        order_date = q.get("order_date", [""])[0]
        if not re.fullmatch(r"\d{5,16}", diary):
            return
        try:
            date.fromisoformat(order_date)
        except ValueError:
            return
        self.active = {"official_viewer_url": url, "decision_date": order_date, "diary_no": diary}

    def handle_data(self, data):
        if self.active is not None:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self.active is not None:
            listing = " ".join(" ".join(self.parts).split())
            if listing and len(listing) <= 1200:
                self.candidates.append({**self.active, "listing": listing, "court": "SCI",
                                        "status": "discovered_manual_review"})
            self.active = None
            self.parts = []


def parse_sci_latest(html: str, limit: int = 10, *, month: Optional[str] = None) -> List[Dict[str, str]]:
    # Filter before the candidate cap; this public listing is not a complete monthly archive.
    if month is not None:
        date.fromisoformat(month + '-01')
    parser = _SCILatestParser()
    parser.feed(html)
    seen = set()
    out = []
    for candidate in parser.candidates:
        if month is not None and not candidate["decision_date"].startswith(month + "-"):
            continue
        key = (candidate["diary_no"], candidate["decision_date"])
        if key not in seen:
            seen.add(key)
            out.append(candidate)
        if len(out) >= max(1, min(limit, 20)):
            break
    return out


def make_canonical_key(court_code: str, citation: str, case_title: str, decision_date: str) -> str:
    norm = re.sub(r"[^a-z0-9]+", "-", f"{court_code}-{citation or case_title}-{decision_date}".lower()).strip("-")
    return norm[:120] or sha256_text(f"{court_code}:{case_title}:{decision_date}")[:32]


def classify_subject(text: str) -> str:
    lower = text.lower()
    best_subject = "criminal_general"
    best_score = 0
    for subj, kws in SUBJECT_KEYWORDS.items():
        score = sum(lower.count(kw) for kw in kws)
        if score > best_score:
            best_score = score
            best_subject = subj
    return best_subject


def extract_metadata_from_text(text: str, *, fallback_url: str = "") -> Dict[str, Any]:
    """Extract grounded metadata strictly from actual judgment text (zero fabrication)."""
    head = text[:8000]
    insc_match = INSC_RE.search(head)
    citation = f"{insc_match.group(1)} INSC {insc_match.group(2)}" if insc_match else ""

    case_numbers = list(dict.fromkeys(m.group(1).strip() for m in CASE_NO_RE.finditer(head)))[:6]

    # The first date in a judgment is usually the order under appeal; the signature block is at the end.
    signed = SIGNATURE_DATE_RE.findall(text[-1500:])
    dates = [m.group(1).strip() for m in DATE_RE.finditer(head)]
    decision_date = " ".join(signed[-1].split()) if signed else (dates[0] if dates else "")

    vs_match = VS_TITLE_RE.search(head.replace("\n", " "))
    case_title = re.sub(r"\s+", " ", vs_match.group(1)).strip() if vs_match else ""
    if not case_title and fallback_url:
        case_title = Path(fallback_url.split("?")[0]).stem.replace("_", " ")

    # Extract judge/bench lines heuristically from actual text.
    bench_hits = re.findall(r"(?:[A-Z][A-Za-z.\s]{2,40},\s*J\.|CJI\b|HON'BLE\s+(?:MR|MRS|MS)\.?\s+JUSTICE\s+[A-Z .]+)", head)
    bench = ", ".join(dict.fromkeys(b.strip() for b in bench_hits[:4]))

    statutes: List[str] = []
    for label, rx in STATUTE_PATTERNS:
        if rx.search(text):
            statutes.append(label)

    sections = list(dict.fromkeys(f"{m.group(0).strip()}" for m in SECTION_RE.finditer(text)))[:12]

    precedent_flags = sorted(set(m.group(1).lower() for m in OVERRULE_RE.finditer(text)))
    precedent_note = (
        f"Text contains precedent-treatment terms: {', '.join(precedent_flags)}. Requires independent legal review before citing as overruling authority."
        if precedent_flags
        else ""
    )

    # Evidence-supported extractive summary (first 3 substantive sentences from actual text).
    clean_body = re.sub(r"\s+", " ", text).strip()
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", clean_body) if len(s.strip()) > 60]
    summary = " ".join(sentences[:3])[:1200] if sentences else clean_body[:800]

    return {
        "case_title": case_title[:240],
        "citation": citation[:160],
        "case_numbers": case_numbers,
        "bench": bench[:200],
        "decision_date": decision_date[:60],
        "statutes": statutes,
        "sections_mentioned": sections,
        "legal_subject": classify_subject(text),
        "summary": summary,
        "precedent_notes": precedent_note,
    }


def _tokenize(text: str) -> List[str]:
    return [t for t in re.findall(r"[a-z0-9\u0a00-\u0a7f\u0900-\u097f]{2,}", text.lower()) if t not in {"the", "and", "for", "that", "with", "from", "this", "are", "was", "has"}]


def _tfidf_cosine(query_tokens: List[str], doc_tokens: List[str], idf: Dict[str, float]) -> float:
    if not query_tokens or not doc_tokens:
        return 0.0
    q_cnt = Counter(query_tokens)
    d_cnt = Counter(doc_tokens)
    dot = 0.0
    q_norm = 0.0
    d_norm = 0.0
    for term, cnt in q_cnt.items():
        w = (1 + math.log(cnt)) * idf.get(term, 1.0)
        q_norm += w * w
        if term in d_cnt:
            dw = (1 + math.log(d_cnt[term])) * idf.get(term, 1.0)
            dot += w * dw
    for term, cnt in d_cnt.items():
        dw = (1 + math.log(cnt)) * idf.get(term, 1.0)
        d_norm += dw * dw
    denom = math.sqrt(q_norm) * math.sqrt(d_norm)
    return round(dot / denom, 4) if denom > 0 else 0.0


class LegalResearchEngine:
    """Authorized discovery, TLS-verified retrieval, SHA-256 verification, deduplication, and hybrid RAG search."""

    def __init__(self, settings: Settings, db: Database):
        self.settings = settings
        self.db = db
        self.ocr_available = bool(shutil.which("tesseract"))

    def list_sources(self) -> List[Dict[str, Any]]:
        return [
            {
                "code": s.code,
                "name": s.name,
                "portal_url": s.portal_url,
                "discovery_url": s.discovery_url,
                "priority": s.priority,
                "notes": s.notes,
            }
            for s in OFFICIAL_SOURCES
        ]

    def probe_source(self, source_code: str) -> Dict[str, Any]:
        src = next((s for s in OFFICIAL_SOURCES if s.code.upper() == source_code.upper()), None)
        if not src:
            raise ValueError(f"Unknown source code '{source_code}'")
        validate_outbound_url(src.portal_url, self.settings.allowed_hosts, resolve_dns=True)
        try:
            with httpx.Client(timeout=10.0, verify=True, follow_redirects=False) as client:
                url = src.portal_url
                for _ in range(4):
                    resp = client.get(url, headers={"User-Agent": "LexAgent-AI/0.1 (Academic Legal Research)"})
                    if not 300 <= resp.status_code < 400:
                        break
                    target = urljoin(url, resp.headers.get("location", ""))
                    if target == url or SIGN_IN_PATH.search(target):
                        break
                    try:
                        validate_outbound_url(target, self.settings.allowed_hosts, resolve_dns=True)
                    except SecurityError:
                        break
                    url = target
            captcha_hit = bool(CAPTCHA_MARKERS.search(resp.text[:20_000]))
            redirected = 300 <= resp.status_code < 400  # sign-in wall, unapproved host or loop
            return {
                "code": src.code,
                "url": src.portal_url,
                "reachable": resp.status_code < 500 and not redirected,
                "status_code": resp.status_code,
                "tls_verified": True,
                "captcha_detected": captcha_hit,
                "manual_required": captcha_hit or redirected or resp.status_code in {401, 403, 429},
                "ocr_available": self.ocr_available,
            }
        except httpx.ConnectError as exc:
            msg = str(exc)
            tls_err = "certificate" in msg.lower() or "ssl" in msg.lower()
            return {
                "code": src.code,
                "url": src.portal_url,
                "reachable": False,
                "tls_verified": not tls_err,
                "error": redact_secrets(msg)[:300],
                "manual_required": True,
            }
        except Exception as exc:
            return {
                "code": src.code,
                "url": src.portal_url,
                "reachable": False,
                "error": redact_secrets(str(exc))[:300],
                "manual_required": True,
            }

    def discover_sci_recent(self, limit: int = 10, *, month: Optional[str] = None) -> Dict[str, Any]:
        """Fetch a bounded public list. No access to protected search forms."""
        url = "https://www.sci.gov.in/"
        try:
            validate_outbound_url(url, self.settings.allowed_hosts, resolve_dns=True)
            with httpx.Client(timeout=self.settings.http_timeout_seconds, verify=True, follow_redirects=False) as client:
                with client.stream("GET", url, headers={"User-Agent": "LexAgent-AI/0.1 (Academic Legal Research)"}) as response:
                    if response.status_code != 200:
                        return {"ok": False, "error": f"SCI listing HTTP {response.status_code}", "retryable": response.status_code >= 500}
                    chunks, size = [], 0
                    for chunk in response.iter_bytes():
                        size += len(chunk)
                        if size > 2_000_000:
                            return {"ok": False, "error": "SCI public listing exceeded response budget.", "retryable": False}
                        chunks.append(chunk)
            candidates = parse_sci_latest(b"".join(chunks).decode("utf-8", errors="replace"), limit, month=month)
            if not candidates:
                return {"ok": False, "error": "No matching public judgment anchors found; manual review required.", "retryable": False,
                        "requested_month": month, "coverage": "bounded_public_latest_listing", "month_complete": False}
            return {"ok": True, "source_url": url, "candidates": candidates, "count": len(candidates),
                    "publication_status": "manual_review_required", "requested_month": month,
                    "coverage": "bounded_public_latest_listing", "month_complete": False}
        except Exception as exc:
            return {"ok": False, "error": redact_secrets(str(exc))[:300], "retryable": False}

    def stage_listed(self, candidates: List[Dict[str, str]], limit: int, criminal_only: bool) -> List[Dict[str, Any]]:
        """Download the newest listed judgments through the URL the official viewer page itself embeds."""
        out: List[Dict[str, Any]] = []
        for c in [c for c in candidates if not criminal_only or "Crl" in c["listing"]][:max(1, min(limit, 5))]:
            item: Dict[str, Any] = {"listing": c["listing"][:200], "decision_date": c["decision_date"],
                                    "official_url": c["official_viewer_url"]}
            try:
                got = self.fetch_pdf_and_stage(
                    c["official_viewer_url"].replace("/view-pdf/?", "/sci-get-pdf/?"),
                    official_source_url=c["official_viewer_url"], listing=c)
                judgment = got.get("judgment") or {}
                item.update(ok=bool(got.get("ok")), duplicate=bool(got.get("duplicate")),
                            id=judgment.get("id", ""), sha256=got.get("content_hash", ""), error=got.get("error", ""))
                if judgment.get("id"):
                    text = (self.get_judgment(judgment["id"]) or {}).get("extracted_text", "")
                    item["mentions_bail"] = bool(re.search(r"\bbail\b", text, re.I))
            except (SecurityError, httpx.HTTPError, OSError, ValueError) as exc:
                item.update(ok=False, error=redact_secrets(str(exc))[:200])
            out.append(item)
        return out

    def provenance(self, judgment_id: str) -> Dict[str, Any]:
        row = self.get_judgment(judgment_id) or {}
        signature = (row.get("verification") or {}).get("signature") or {}
        stripped = signature.get("diagnostic_without_leading_whitespace") or {}
        return {"citation": row.get("citation", ""), "decision_date": row.get("decision_date", ""),
                "official_url": row.get("official_source_url", ""), "sha256": row.get("content_hash", ""),
                "signature_as_served": (signature.get("as_served") or {}).get("detail", "not checked"),
                "signature_without_leading_blank_lines": stripped.get("detail", ""),
                "authenticity_confirmed": False}

    def fetch_pdf_and_stage(
        self,
        pdf_url: str,
        *,
        court_code: str = "SCI",
        official_source_url: str = "",
        created_by_agent: str = "sci-research",
        listing: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Download a permitted official judgment PDF (TLS verified, SSRF checked), extract text, hash, and deduplicate."""
        safe_pdf_url = validate_outbound_url(pdf_url, self.settings.allowed_hosts, resolve_dns=True)
        src_url = official_source_url or safe_pdf_url
        validate_outbound_url(src_url, self.settings.allowed_hosts, resolve_dns=False)

        with httpx.Client(timeout=self.settings.http_timeout_seconds, verify=True, follow_redirects=False) as client:
            current_url = safe_pdf_url
            for _ in range(4):
                with client.stream("GET", current_url, headers={"User-Agent": "LexAgent-AI/0.1 (Academic Legal Research)"}) as resp:
                    if resp.status_code in {301, 302, 303, 307, 308}:
                        loc = resp.headers.get("location", "")
                        if not loc:
                            raise SecurityError("Redirect missing Location header.", code="ssrf_blocked")
                        current_url = validate_outbound_url(urljoin(current_url, loc), self.settings.allowed_hosts, resolve_dns=True)
                        continue
                    if resp.status_code != 200:
                        return {"ok": False, "error": f"HTTP {resp.status_code} fetching PDF", "url": current_url}
                    chunks: List[bytes] = []
                    total = 0
                    for chunk in resp.iter_bytes():
                        total += len(chunk)
                        if total > self.settings.max_pdf_bytes:
                            raise SecurityError("PDF exceeds maximum allowed size (25 MB).", code="size_limit")
                        chunks.append(chunk)
                    pdf_bytes = b"".join(chunks)
                    break
            else:
                raise SecurityError("Too many redirects.", code="ssrf_blocked")

        if _pdf_offset(pdf_bytes) is None:
            is_captcha = bool(CAPTCHA_MARKERS.search(pdf_bytes[:20_000].decode("utf-8", errors="ignore")))
            return {
                "ok": False,
                "error": "CAPTCHA wall detected — not bypassed." if is_captcha else "Downloaded payload is not a valid PDF (missing %PDF- magic header).",
                "captcha_detected": is_captcha,
                "url": safe_pdf_url,
            }

        return self.ingest_pdf_bytes(
            pdf_bytes,
            pdf_url=safe_pdf_url,
            official_source_url=src_url,
            court_code=court_code,
            created_by_agent=created_by_agent,
            _fetched_via_tls=True,
            listing=listing,
        )

    def ingest_pdf_bytes(
        self,
        pdf_bytes: bytes,
        *,
        pdf_url: str,
        official_source_url: str = "",
        court_code: str = "SCI",
        created_by_agent: str = "sci-research",
        _fetched_via_tls: bool = False,
        is_owner_upload: bool = False,
        listing: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        if len(pdf_bytes) > self.settings.max_pdf_bytes:
            max_mb = self.settings.max_pdf_bytes // (1024 * 1024)
            return {"ok": False, "error": f"PDF exceeds maximum allowed size ({max_mb} MB).", "error_code": "too_large"}
        offset = _pdf_offset(pdf_bytes)
        if offset is None:
            return {"ok": False, "error": "Invalid PDF bytes (missing %PDF- header).", "error_code": "invalid_pdf"}
        content_hash = sha256_bytes(pdf_bytes)

        # Duplicate check by SHA-256 content hash first!
        dup = self.db.query_one("SELECT id, case_title, lifecycle_status, content_hash FROM judgments WHERE content_hash = ?", (content_hash,))
        if dup:
            self.db.append_event(created_by_agent, "judgment_duplicate_skipped", f"Skipped duplicate PDF hash {content_hash[:12]}", {"existing_id": dup["id"]})
            return {"ok": True, "duplicate": True, "judgment": dup, "content_hash": content_hash}

        self.settings.ensure_dirs()
        local_path = self.settings.downloads_dir / f"{content_hash}.pdf"
        local_path.write_bytes(pdf_bytes)

        # Extract text via pypdf; note OCR fallback status honestly.
        text_parts: List[str] = []
        pages = 0
        try:
            reader = PdfReader(io.BytesIO(pdf_bytes[offset:]))
            pages = len(reader.pages)
            for page in reader.pages[:40]:
                t = page.extract_text() or ""
                if t.strip():
                    text_parts.append(t)
        except Exception as exc:
            return {"ok": False, "error": f"PDF text extraction failed: {exc}", "content_hash": content_hash}

        extracted_text = "\n\n".join(text_parts).strip()
        ocr_note = ""
        if len(extracted_text) < 80:
            ocr_note = (
                "Scanned/image PDF detected with minimal embedded text; tesseract OCR unavailable in this environment."
                if not self.ocr_available
                else "Scanned PDF detected; OCR recommended."
            )

        scan = scan_untrusted_text(extracted_text, source=pdf_url)
        meta = extract_metadata_from_text(extracted_text, fallback_url=pdf_url)
        if listing:  # the court's own listing outranks anything guessed from the PDF text
            meta["decision_date"] = listing["decision_date"]
            meta["case_title"] = listing["listing"].split(" - ")[0].strip()[:240]
        canonical_key = make_canonical_key(court_code, meta["citation"], meta["case_title"], meta["decision_date"])

        # Duplicate check by canonical key.
        dup_key = self.db.query_one("SELECT id, case_title, lifecycle_status FROM judgments WHERE canonical_key = ?", (canonical_key,))
        if dup_key:
            return {"ok": True, "duplicate": True, "judgment": dup_key, "content_hash": content_hash}

        court_name = next((s.name for s in OFFICIAL_SOURCES if s.code == court_code), "Owner Uploaded PDF" if is_owner_upload and court_code == "UPLOADED" else court_code)
        jid = new_id("jdg")
        now = utc_now_iso()
        retrieval = (
            "tls_download" if _fetched_via_tls
            else ("owner_upload_with_source_url" if (is_owner_upload and official_source_url) else ("owner_upload" if is_owner_upload else "provided_bytes_unconfirmed"))
        )
        verification = {
            "pages": pages,
            "pdf_bytes": len(pdf_bytes),
            "pdf_header_offset": offset,
            "retrieval": retrieval,
            "signature_status": "not_checked",
            "publication_status": "manual_review_required",
            "extraction_truncated": pages > 40 or len(extracted_text) > 60_000,
            "ocr_available": self.ocr_available,
            "ocr_note": ocr_note,
            "injection_safe": scan.safe,
            "injection_findings": scan.findings,
            "sections_mentioned": meta["sections_mentioned"],
            "stage_history": [
                {"status": "discovered", "at": now, "by": created_by_agent},
                {"status": "downloaded", "at": now, "by": created_by_agent},
                {"status": "pending_verification", "at": now, "by": created_by_agent},
            ],
        }
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO judgments ("
                "id, canonical_key, content_hash, court_code, court_name, case_title, citation, case_numbers_json, "
                "bench, decision_date, statutes_json, legal_subject, summary, extracted_text, official_source_url, "
                "pdf_url, local_pdf_path, lifecycle_status, is_sample, precedent_notes, verification_json, "
                "created_by_agent, created_at, updated_at"
                ") VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending_verification', 0, ?, ?, ?, ?, ?)",
                (
                    jid,
                    canonical_key,
                    content_hash,
                    court_code,
                    court_name,
                    meta["case_title"] or f"Unparsed {court_code} Judgment ({content_hash[:8]})",
                    meta["citation"],
                    json.dumps(meta["case_numbers"]),
                    meta["bench"],
                    meta["decision_date"],
                    json.dumps(meta["statutes"]),
                    meta["legal_subject"],
                    redact_secrets(meta["summary"]),
                    redact_secrets(extracted_text[:60_000]),
                    official_source_url or pdf_url,
                    pdf_url,
                    str(local_path),
                    meta["precedent_notes"],
                    json.dumps(verification),
                    created_by_agent,
                    now,
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO judgments_fts (id, case_title, citation, court_name, statutes_text, summary, extracted_text) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    jid,
                    meta["case_title"],
                    meta["citation"],
                    court_name,
                    " ".join(meta["statutes"]),
                    meta["summary"],
                    extracted_text[:30_000],
                ),
            )

        self.db.append_event(
            created_by_agent,
            "judgment_staged",
            f"Staged PDF for verification: {meta['case_title']} ({content_hash[:12]})",
            {"judgment_id": jid, "pages": pages, "bytes": len(pdf_bytes)},
        )
        return {"ok": True, "duplicate": False, "judgment": self.get_judgment(jid), "content_hash": content_hash}

    def register_sample_judgment(self, *, case_title: str, citation: str, court_name: str, summary: str, statutes: List[str]) -> Dict[str, Any]:
        """Register preserved fictional/educational sample records distinctly (is_sample=1)."""
        key = make_canonical_key("SAMPLE", citation, case_title, "educational")
        existing = self.db.query_one("SELECT id FROM judgments WHERE canonical_key = ?", (key,))
        if existing:
            return self.get_judgment(existing["id"]) or {}
        jid = new_id("smp")
        now = utc_now_iso()
        with self.db.transaction() as conn:
            conn.execute(
                "INSERT INTO judgments ("
                "id, canonical_key, content_hash, court_code, court_name, case_title, citation, case_numbers_json, "
                "bench, decision_date, statutes_json, legal_subject, summary, extracted_text, official_source_url, "
                "pdf_url, local_pdf_path, lifecycle_status, is_sample, precedent_notes, verification_json, "
                "created_by_agent, created_at, updated_at"
                ") VALUES (?, ?, NULL, 'SAMPLE', ?, ?, ?, '[]', 'Fictional Educational Bench', 'Sample', ?, ?, ?, ?, '', '', '', 'published', 1, 'Preserved educational sample record.', '{\"preserved_sample\":true}', 'seed', ?, ?)",
                (jid, key, court_name, case_title, citation, json.dumps(statutes), classify_subject(summary), summary, summary, now, now),
            )
            conn.execute(
                "INSERT INTO judgments_fts (id, case_title, citation, court_name, statutes_text, summary, extracted_text) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (jid, case_title, citation, court_name, " ".join(statutes), summary, summary),
            )
        return self.get_judgment(jid) or {}

    def verify_judgment(self, judgment_id: str, verifier_agent: str = "judgment-verifier") -> Dict[str, Any]:
        """Check local integrity only; authenticity and publication clearance require independent evidence."""
        row = self.get_judgment(judgment_id)
        if not row:
            return {"ok": False, "error": "Judgment not found."}
        if row["is_sample"]:
            return {"ok": True, "judgment": row, "note": "Preserved sample educational record — not an authentic court filing."}

        if row["lifecycle_status"] in {"approved_for_publication", "published"}:
            return {"ok": False, "error": "Published/approved records require a separate review; no lifecycle change made.", "judgment": row}

        checks: Dict[str, bool] = {}
        issues: List[str] = []

        # 1. Official HTTPS origin check
        ver = row.get("verification", {})
        is_upload_no_url = ver.get("retrieval") == "owner_upload"
        try:
            validate_outbound_url(row["official_source_url"] if is_upload_no_url else (row["pdf_url"] or row["official_source_url"]), self.settings.allowed_hosts, resolve_dns=False)
            checks["official_https_origin"] = True
        except SecurityError as exc:
            checks["official_https_origin"] = False
            if is_upload_no_url:
                issues.append("Uploaded PDF has no confirmed official court URL yet — manual source verification required before approval or publication.")
            else:
                issues.append(str(exc))

        # 2. Local PDF integrity & SHA-256 recomputation
        lp = Path(row["local_pdf_path"]) if row["local_pdf_path"] else None
        if lp and lp.is_file():
            raw = lp.read_bytes()
            checks["pdf_magic_bytes"] = _pdf_offset(raw) is not None
            recomputed = sha256_bytes(raw)
            checks["sha256_match"] = recomputed == row["content_hash"]
            signature = signature_report(raw)
            if not checks["sha256_match"]:
                issues.append(f"SHA-256 mismatch: stored {row['content_hash']} vs recomputed {recomputed}")
        else:
            checks["pdf_magic_bytes"] = False
            checks["sha256_match"] = False
            signature = None
            issues.append("Local PDF artifact missing for hash verification.")

        # 3. Grounded metadata check (extracted text present & non-empty title)
        checks["text_extracted"] = len(row.get("extracted_text", "")) >= 40
        checks["case_title_present"] = len(row.get("case_title", "")) >= 4
        if not checks["text_extracted"]:
            issues.append("Insufficient extracted text from PDF (may require OCR review).")

        # 4. Prompt-injection safety flag
        checks["injection_safe"] = bool(ver.get("injection_safe", True))
        if not checks["injection_safe"]:
            issues.append("Prompt-injection pattern detected in extracted PDF text — quarantined for manual inspection.")

        local_integrity_ok = (
            checks["pdf_magic_bytes"]
            and checks["sha256_match"]
            and checks["text_extracted"]
            and checks["case_title_present"]
            and checks["injection_safe"]
        )
        all_ok = all(checks.values())
        new_status = "pending_verification" if (all_ok or (is_upload_no_url and local_integrity_ok)) else "rejected"
        issues.append("Integrity checks are not proof of authenticity; source, signature and publication restrictions require independent review.")
        ver["integrity_passed"] = all_ok
        ver["local_integrity_passed"] = local_integrity_ok
        ver["authenticity_confirmed"] = False
        ver["signature"] = signature  # evidence only; never sets authenticity_confirmed
        if signature:
            served = signature["as_served"]
            ver["signature_status"] = "valid" if served["valid"] else "failed" if served["present"] else "unsigned"
        ver["publication_status"] = "manual_review_required"
        ver["independent_checks"] = checks
        ver["issues"] = issues
        ver.setdefault("stage_history", []).append({"status": new_status, "at": utc_now_iso(), "by": verifier_agent})

        self.db.execute(
            "UPDATE judgments SET lifecycle_status = ?, verification_json = ?, verified_by_agent = ?, updated_at = ? WHERE id = ?",
            (new_status, json.dumps(ver), verifier_agent, utc_now_iso(), judgment_id),
        )
        self.db.append_event(
            verifier_agent,
            f"judgment_{new_status}",
            f"Verification {new_status} for {judgment_id}",
            {"checks": checks, "issues": issues},
        )
        return {"ok": False, "integrity_ok": all_ok, "local_integrity_ok": local_integrity_ok, "status": new_status, "checks": checks, "issues": issues, "judgment": self.get_judgment(judgment_id)}

    def transition_status(self, judgment_id: str, new_status: str, actor: str, *, owner_approved: bool = False) -> Dict[str, Any]:
        row = self.get_judgment(judgment_id)
        if not row:
            raise ValueError("Judgment not found.")
        cur = row["lifecycle_status"]
        if new_status not in VALID_TRANSITIONS.get(cur, ()):
            raise ValueError(f"Invalid lifecycle transition: {cur} -> {new_status}")
        if new_status in {"approved_for_publication", "published"} and not owner_approved:
            raise SecurityError("Explicit Owner approval is required to approve/publish judgments.", code="approval_required")
        ver = row.get("verification", {})
        if new_status in {"verified", "approved_for_publication", "published"} and (
            row["is_sample"] or ver.get("authenticity_confirmed") is not True
            or ver.get("injection_safe") is not True
        ):
            raise ValueError("Independent authenticity and injection-safety evidence required.")
        ver.setdefault("stage_history", []).append({"status": new_status, "at": utc_now_iso(), "by": actor})
        approved_by = actor if new_status in {"approved_for_publication", "published"} else row.get("approved_by", "")
        self.db.execute(
            "UPDATE judgments SET lifecycle_status = ?, verification_json = ?, approved_by = ?, updated_at = ? WHERE id = ?",
            (new_status, json.dumps(ver), approved_by, utc_now_iso(), judgment_id),
        )
        self.db.append_event(actor, f"judgment_{new_status}", f"Judgment {judgment_id}: {cur} -> {new_status}")
        return self.get_judgment(judgment_id) or {}

    def get_judgment(self, judgment_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM judgments WHERE id = ?", (judgment_id,))
        if not row:
            return None
        return self._hydrate(row)

    def _hydrate(self, row: Dict[str, Any]) -> Dict[str, Any]:
        d = dict(row)
        d["case_numbers"] = json.loads(d.pop("case_numbers_json", "[]") or "[]")
        d["statutes"] = json.loads(d.pop("statutes_json", "[]") or "[]")
        try:
            d["verification"] = json.loads(d.pop("verification_json", "{}") or "{}")
        except (ValueError, TypeError):
            d["verification"] = {}
        if not isinstance(d["verification"], dict):
            d["verification"] = {}
        d["is_sample"] = bool(d.get("is_sample"))
        return d

    def list_judgments(self, *, status: Optional[str] = None, include_samples: bool = True, limit: int = 50, authority_only: bool = False) -> List[Dict[str, Any]]:
        sql = "SELECT * FROM judgments WHERE 1=1"
        params: List[Any] = []
        if status:
            sql += " AND lifecycle_status = ?"
            params.append(status)
        if authority_only:
            sql += " AND " + AUTHORITY_SQL
        if not include_samples:
            sql += " AND is_sample = 0"
        sql += " ORDER BY updated_at DESC LIMIT ?"
        params.append(limit)
        return [self._hydrate(r) for r in self.db.query_all(sql, tuple(params))]

    def hybrid_search(self, query: str, limit: int = 15, *, scope: str = "authority") -> List[Dict[str, Any]]:
        """Zero-cost hybrid legal search: SQLite FTS5 BM25 + local TF-IDF cosine semantic similarity."""
        predicates = {"authority": AUTHORITY_SQL, "education": "is_sample = 1", "review": "1=1"}
        if scope not in predicates:
            raise ValueError("Unknown judgment search scope")
        predicate = predicates[scope]
        all_rows = [self._hydrate(r) for r in self.db.query_all(
            "SELECT * FROM judgments WHERE " + predicate)]

        if not query.strip():
            return all_rows[:limit]

        q_tokens = _tokenize(query)
        fts_ranks: Dict[str, float] = {}
        if q_tokens:
            match_expr = " OR ".join(f"{t}*" for t in q_tokens[:8])
            try:
                for idx, r in enumerate(
                    self.db.query_all(
                        "SELECT id FROM judgments_fts WHERE judgments_fts MATCH ? "
                        "AND id IN (SELECT id FROM judgments WHERE " + predicate + ") "
                        "ORDER BY bm25(judgments_fts) LIMIT 50",
                        (match_expr,),
                    )
                ):
                    fts_ranks[r["id"]] = round(1.0 / (1.0 + idx * 0.2), 4)
            except Exception:
                pass

        # Build corpus IDF for semantic cosine similarity.
        docs_tokens = {r["id"]: _tokenize(f"{r['case_title']} {r['citation']} {' '.join(r['statutes'])} {r['summary']} {r['extracted_text'][:4000]}") for r in all_rows}
        n_docs = max(1, len(all_rows))
        df: Counter[str] = Counter()
        for toks in docs_tokens.values():
            for t in set(toks):
                df[t] += 1
        idf = {t: math.log((n_docs + 1) / (c + 1)) + 1.0 for t, c in df.items()}

        scored = []
        for r in all_rows:
            sem = _tfidf_cosine(q_tokens, docs_tokens[r["id"]], idf)
            kw = fts_ranks.get(r["id"], 0.0)
            combined = round(0.55 * kw + 0.45 * sem, 4)
            if combined > 0:
                item = dict(r)
                item["extracted_text"] = item["extracted_text"][:600]
                item["scores"] = {"fts_bm25": kw, "semantic_tfidf": sem, "hybrid": combined}
                scored.append(item)
        scored.sort(key=lambda x: -x["scores"]["hybrid"])
        return scored[:limit]
