"""Claim extraction, blind independent double-verification, adjudication & corrections.

Hard invariants:
- Stage 2 (Independent Auditor) NEVER receives Stage 1's conclusion or evidence.
- Even if two models agree, missing authoritative primary-source evidence ALWAYS
  produces 'abstained_insufficient_evidence', never 'verified'.
- Original Academy text is preserved immutably; corrections emit unified diffs
  for reviewable draft PRs and never auto-publish.
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lexagent.db import Database, new_id, utc_now_iso
from lexagent.legal_rag import HybridLegalRAG, ensure_legal_engine_schema, lookup_transition
from lexagent.security import redact_secrets

CLAIM_CATEGORIES = (
    "statutory_statement",
    "case_citation",
    "procedural_rule",
    "limitation_period",
    "court_fee",
    "punjab_amendment",
    "pleading_clause",
    "evidence_rule",
    "mcq_answer",
    "bilingual_pa_hi",
    "illustration",
)

PROVISO_MARKERS = re.compile(r"\b(provided\s+that|except\s+(?:in|where|when)|notwithstanding|subject\s+to|save\s+as|unless\s+otherwise)\b", re.I)
CITATION_RE = re.compile(r"\b(20\d{2}\s+INSC\s+\d+|AIR\s+(?:19|20)\d{2}\s+SC\s+\d+|\(\d{4}\)\s+\d+\s+SCC\s+\d+)\b", re.I)
LEGACY_ACT_RE = re.compile(
    r"\b(?:Section|Sec\.?|s\.)\s*(\d+[A-Z]?(?:\(\d+\))?)\s+(?:of\s+(?:the\s+)?)?(IPC|Cr\.?\s*P\.?\s*C\.?|IEA|Indian\s+Penal\s+Code|Code\s+of\s+Criminal\s+Procedure|Indian\s+Evidence\s+Act)\b",
    re.I,
)
LEGACY_PREFIX_RE = re.compile(
    r"\b(IPC|Cr\.?\s*P\.?\s*C\.?|IEA)\s+(?:Section|Sec\.?|s\.)?\s*(\d+[A-Z]?(?:\(\d+\))?)\b",
    re.I,
)
TRANSITION_NOTE_RE = re.compile(r"\b(BNS|BNSS|BSA|repealed|replaced|formerly|old\s+law|prior\s+to\s+1\s*july\s*2024|2024-07-01|transitional|correspond(?:s|ing))\b", re.I)
NEW_ACT_REF_RE = re.compile(
    r"\b(?:Section|Sec\.?|s\.)\s*(\d+[A-Z]?(?:\(\d+\))?)\s+(?:of\s+(?:the\s+)?)?(BNS|BNSS|BSA|NI\s+Act|CPC|Specific\s+Relief|Limitation\s+Act|Court[- ]Fees\s+Act|Punjab\s+Land\s+Revenue\s+Act)\b"
    r"|\b(BNS|BNSS|BSA|CPC|NI\s+Act)\s+(?:Section|Sec\.?|s\.)\s*(\d+[A-Z]?(?:\(\d+\))?)\b"
    r"|\b(Order\s+[IVXLC0-9]+\s+Rule\s+[0-9]+[A-Z]?)\b",
    re.I,
)
GURMUKHI_RE = re.compile(r"[\u0A00-\u0A7F]")
DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
ASCII_NUM_RE = re.compile(r"\b\d+[A-Z]?\b")
# Map Gurmukhi digits (੦-੯) to ASCII for cross-script numeric drift detection.
_PA_DIGIT_TRANS = str.maketrans("੦੧੨੩੪੫੬੭੮੯", "0123456789")
_HI_DIGIT_TRANS = str.maketrans("०१२३४५६७८९", "0123456789")


def _norm_legacy_act(raw: str) -> str:
    low = re.sub(r"[^a-z]", "", raw.lower())
    if low in {"ipc", "indianpenalcode"}:
        return "IPC"
    if low in {"crpc", "codeofcriminalprocedure"}:
        return "CrPC"
    if low in {"iea", "indianevidenceact"}:
        return "IEA"
    return raw.upper()


def _normalize_digits(text: str) -> str:
    return (text or "").translate(_PA_DIGIT_TRANS).translate(_HI_DIGIT_TRANS)


def _classify_claim(sentence: str) -> str:
    low = sentence.lower()
    if CITATION_RE.search(sentence):
        return "case_citation"
    if re.search(r"\b(limitation|days\s+from|years\s+from|article\s+\d+\s+of\s+the\s+limitation|section\s+5\s+limitation)\b", low):
        return "limitation_period"
    if re.search(r"\b(court\s+fee|ad\s+valorem|stamp\s+duty|schedule\s+i|fixed\s+fee)\b", low):
        return "court_fee"
    if re.search(r"\b(punjab|jamabandi|fard|mutation|khasra|khatauni|sangrur|phhc)\b", low):
        return "punjab_amendment"
    if re.search(r"\b(plaint|written\s+statement|prayer|verification\s+clause|affidavit|memo\s+of\s+parties)\b", low):
        return "pleading_clause"
    if re.search(r"\b(admissib|electronic\s+record|certificate|presumption|burden\s+of\s+proof|bsa|evidence\s+act)\b", low):
        return "evidence_rule"
    if re.search(r"\b(mcq|correct\s+answer|option\s+[a-d]\))\b", low):
        return "mcq_answer"
    if GURMUKHI_RE.search(sentence) or DEVANAGARI_RE.search(sentence):
        return "bilingual_pa_hi"
    if re.search(r"\b(illustration|for\s+example|suppose\s+a)\b", low):
        return "illustration"
    if re.search(r"\b(must\s+file|shall\s+be\s+filed|procedure|notice|summons|order\s+[ivxlc0-9]+)\b", low):
        return "procedural_rule"
    return "statutory_statement"


def extract_claims(
    text: str,
    *,
    repo: str = "",
    file_path: str = "",
    chapter_id: str = "",
    section_id: str = "",
) -> List[Dict[str, Any]]:
    """Extract independently verifiable legal claims from study/manuscript text."""
    parts = re.split(r"(?<=[.?!])\s+(?=[A-Z0-9(\u0A00-\u0A7F\u0900-\u097F])|\n+", text or "")
    out: List[Dict[str, Any]] = []
    for raw in parts:
        sent = " ".join(raw.split()).strip()
        if len(sent) < 20:
            continue
        if not (
            CITATION_RE.search(sent)
            or LEGACY_ACT_RE.search(sent)
            or LEGACY_PREFIX_RE.search(sent)
            or NEW_ACT_REF_RE.search(sent)
            or re.search(r"\b(section|article|order|rule|days|years|limitation|court\s+fee|bail|appeal|decreed|mutation|jamabandi|punjab|affidavit)\b", sent, re.I)
        ):
            continue
        out.append(
            {
                "repo": repo,
                "file_path": file_path,
                "chapter_id": chapter_id,
                "section_id": section_id,
                "category": _classify_claim(sent),
                "claim_text": sent[:1200],
            }
        )
    return out


def detect_fabricated_or_unverified_citations(text: str, rag: HybridLegalRAG) -> Dict[str, Any]:
    """Cross-check every citation string against collection='authoritative_source' ONLY."""
    found = list(dict.fromkeys(" ".join(c.split()) for c in CITATION_RE.findall(text or "")))
    verified: List[Dict[str, Any]] = []
    unverified: List[str] = []
    suspicious: List[str] = []
    for cite in found:
        # Impossible future or implausible INSC numbers flagged immediately.
        m_insc = re.fullmatch(r"(20\d{2})\s+INSC\s+(\d+)", cite, re.I)
        if m_insc and (int(m_insc.group(1)) > 2027 or int(m_insc.group(2)) > 5000 or int(m_insc.group(2)) == 0):
            suspicious.append(cite)
            continue
        hits = rag.search(cite, evidence_only=True, limit=5)
        norm_c = re.sub(r"\s+", " ", cite).lower()
        exact = next(
            (h for h in hits if norm_c in re.sub(r"\s+", " ", f"{h['citation']} {h['text']}").lower()),
            None,
        )
        if exact:
            verified.append(
                {
                    "citation": cite,
                    "doc_id": exact["doc_id"],
                    "chunk_id": exact["id"],
                    "page_no": exact.get("page_no"),
                    "paragraph_no": exact.get("paragraph_no"),
                    "sha256": exact["sha256"],
                    "authenticity_confirmed": bool(exact["authenticity_confirmed"]),
                }
            )
        else:
            unverified.append(cite)
    return {"found": found, "verified_in_corpus": verified, "unverified_not_in_corpus": unverified, "suspicious": suspicious}


_DISMISSIVE_TRANSITION_RE = re.compile(
    r"\b(?:without|ignoring|omitting|lacking|excluding|not\s+mentioning|no)\s+"
    r"(?:any\s+)?(?:mention(?:ing)?\s+(?:of\s+)?|citing\s+)?(?:the\s+)?"
    r"(?:bns|bnss|bsa|new\s+code|new\s+act|transition(?:al)?(?:\s+(?:note|provision|context))?)\b",
    re.I,
)


def detect_outdated_statutes(text: str, *, as_of_date: str = "2027-01-01") -> List[Dict[str, Any]]:
    """Flag post-2024-07-01 standalone IPC/CrPC/IEA citations lacking genuine transitional context."""
    if as_of_date < "2024-07-01":
        return []
    # Never let "without mentioning BNSS" or "without BSA transition" suppress outdated-law flagging!
    sanitized = _DISMISSIVE_TRANSITION_RE.sub(" ", text or "")
    has_dismissive = sanitized != (text or "")
    if not has_dismissive and TRANSITION_NOTE_RE.search(sanitized):
        return []
    flags: List[Dict[str, Any]] = []
    seen = set()
    for pat, swap in ((LEGACY_ACT_RE, True), (LEGACY_PREFIX_RE, False)):
        for m in pat.finditer(text or ""):
            sec, act = (m.group(1), _norm_legacy_act(m.group(2))) if swap else (m.group(2), _norm_legacy_act(m.group(1)))
            key = (act, sec.upper())
            if key in seen:
                continue
            seen.add(key)
            mappings = lookup_transition(act, sec)
            flags.append(
                {
                    "old_act": act,
                    "old_section": sec,
                    "effective_cutoff": "2024-07-01",
                    "issue": f"Legacy {act} Section {sec} cited without BNS/BNSS/BSA transitional note.",
                    "suggested_transitions": mappings,
                }
            )
    return flags


def check_bilingual_consistency(english_text: str, punjabi_text: str) -> Dict[str, Any]:
    """Check Gurmukhi presence and numeric/section parity between English and Punjabi text."""
    en = (english_text or "").strip()
    pa = (punjabi_text or "").strip()
    if not pa:
        return {"ok": False, "status": "missing_translation", "issues": ["Punjabi (Gurmukhi) translation is missing."]}
    issues: List[str] = []
    if not GURMUKHI_RE.search(pa):
        issues.append("Punjabi field contains no Gurmukhi script characters.")
    en_nums = set(ASCII_NUM_RE.findall(en))
    pa_nums = set(ASCII_NUM_RE.findall(_normalize_digits(pa)))
    missing_in_pa = sorted(en_nums - pa_nums)
    extra_in_pa = sorted(pa_nums - en_nums)
    if missing_in_pa or extra_in_pa:
        issues.append(
            f"Numeric/section mismatch between English and Punjabi (missing in PA: {missing_in_pa}; extra in PA: {extra_in_pa})."
        )
    return {
        "ok": len(issues) == 0,
        "status": "consistent" if not issues else "bilingual_mismatch",
        "gurmukhi_present": bool(GURMUKHI_RE.search(pa)),
        "missing_numbers_in_punjabi": missing_in_pa,
        "extra_numbers_in_punjabi": extra_in_pa,
        "issues": issues,
    }


@dataclass(frozen=True)
class AuditInput:
    """Blind payload passed to Stage 2 Independent Auditor — structurally excludes Stage 1."""

    claim_text: str
    category: str
    jurisdiction: str
    as_of_date: str
    punjabi_text: str = ""


def _token_overlap_ratio(claim: str, chunk_text: str) -> float:
    stop = {"the", "and", "for", "with", "that", "this", "from", "under", "shall", "have", "been", "not", "are", "was"}
    ct = {w for w in re.findall(r"[a-z0-9]{3,}", claim.lower()) if w not in stop}
    dt = {w for w in re.findall(r"[a-z0-9]{3,}", chunk_text.lower()) if w not in stop}
    if not ct:
        return 0.0
    return round(len(ct & dt) / len(ct), 3)


_WORD_NUMS: Dict[str, int] = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}


def _extract_period_values(text: str, unit_pat: str) -> set[str]:
    """Extract normalized period counts (Arabic digits, Indic digits, and English number words)."""
    norm = _normalize_digits(text or "").lower()
    vals = set(re.findall(rf"\b(\d{{1,3}})\s+{unit_pat}\b", norm))
    # One hundred and twenty / eighty days
    for m in re.finditer(rf"\b(?:one\s+)?hundred\s+(?:and\s+)?([a-z]+)(?:[-\s]+([a-z]+))?\s+{unit_pat}\b", norm):
        tot = 100 + _WORD_NUMS.get(m.group(1), 0) + (_WORD_NUMS.get(m.group(2), 0) if m.group(2) else 0)
        if tot > 100:
            vals.add(str(tot))
    # Compound tens + ones (e.g., twenty-one days) or single word (e.g., three years)
    for m in re.finditer(rf"\b(twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)[-\s]+(one|two|three|four|five|six|seven|eight|nine)\s+{unit_pat}\b", norm):
        vals.add(str(_WORD_NUMS[m.group(1)] + _WORD_NUMS[m.group(2)]))
    word_alt = "|".join(sorted(_WORD_NUMS.keys(), key=len, reverse=True))
    for m in re.finditer(rf"\b({word_alt})\s+{unit_pat}\b", norm):
        # Skip if part of "hundred and <word>" already captured above
        prefix = norm[max(0, m.start() - 16) : m.start()]
        if "hundred" in prefix:
            continue
        vals.add(str(_WORD_NUMS[m.group(1)]))
    return vals


def _check_numeric_contradiction(claim: str, evidence_text: str) -> Optional[str]:
    """Detect explicit day/month/year contradictions (supports Arabic/Indic digits & English words)."""
    c_days = _extract_period_values(claim, r"days?")
    e_days = _extract_period_values(evidence_text, r"days?")
    if c_days and e_days and c_days.isdisjoint(e_days):
        return f"Day-period mismatch: claim states {sorted(c_days)} day(s) vs authoritative source {sorted(e_days)} day(s)."
    c_mos = _extract_period_values(claim, r"months?")
    e_mos = _extract_period_values(evidence_text, r"months?")
    if c_mos and e_mos and c_mos.isdisjoint(e_mos):
        return f"Month-period mismatch: claim states {sorted(c_mos)} month(s) vs authoritative source {sorted(e_mos)} month(s)."
    c_yrs = _extract_period_values(claim, r"years?")
    e_yrs = _extract_period_values(evidence_text, r"years?")
    if c_yrs and e_yrs and c_yrs.isdisjoint(e_yrs):
        return f"Year-period mismatch: claim states {sorted(c_yrs)} year(s) vs authoritative source {sorted(e_yrs)} year(s)."
    # Cross-unit check for common statutory month<->day pairs (e.g. 1 month vs 7 days; 3 months vs 180 days)
    if c_days and not e_days and e_mos:
        approx_e = {str(int(m) * 30) for m in e_mos if m.isdigit()}
        if not any(abs(int(cd) - int(ed)) <= 5 for cd in c_days if cd.isdigit() for ed in approx_e):
            return f"Day/month-period mismatch: claim states {sorted(c_days)} day(s) vs authoritative source {sorted(e_mos)} month(s)."
    if c_mos and not e_mos and e_days:
        approx_c = {str(int(m) * 30) for m in c_mos if m.isdigit()}
        if not any(abs(int(cd) - int(ed)) <= 5 for cd in approx_c for ed in e_days if ed.isdigit()):
            return f"Month/day-period mismatch: claim states {sorted(c_mos)} month(s) vs authoritative source {sorted(e_days)} day(s)."
    return None


_NEG_RE = re.compile(r"\b(not|never|cannot|barred|forbidden|inapplicable|does\s+not|is\s+not|shall\s+not|no\s+(?=[a-z]{3,}))\b", re.I)
_ABSOLUTIST_RE = re.compile(
    r"\b(always|never|every|all\s+suits|in\s+all\s+cases|on\s+any\s+subject|completely|zero\s+possibility|without\s+conditions?|automatically|under\s+no\s+circumstances?)\b",
    re.I,
)
_QUALIFIER_RE = re.compile(
    r"\b(provided\s+that|except|unless|subject\s+to|save\s+(?:as|where)|notwithstanding|may\b|reasonable|natural\s+course"
    r"|not\s+to\s+be|only\s+(?:if|where|when|in)|directly\s+and\s+substantially|competent\s+to\s+try"
    r"|heard\s+and\s+finally\s+decided|to\s+the\s+extent|in\s+so\s+far\s+as|reasons\s+to\s+be\s+recorded"
    r"|for\s+sufficient\s+cause|exceptional\s+nature|usual\s+course)\b",
    re.I,
)
_PASSIVE_NEG_FOR_RE = re.compile(
    r"\b(?:is|are|shall|will|may)\s+not\s+(?:[a-z]+\s+){0,6}for\s+(?:any\s+)?([a-z]{4,})",
    re.I,
)


def _strip_case_no_abbrev(text: str) -> str:
    """Strip 'No.' / 'Nos.' / 'Non-Reportable' so citation abbreviations aren't parsed as negation."""
    cleaned = re.sub(r"\bNos?\.\s*", "number ", text or "", flags=re.I)
    cleaned = re.sub(r"\bnon[-\s]reportable\b", "nonreportable", cleaned, flags=re.I)
    cleaned = re.sub(r"\bno\s+good\s+ground\b", "insufficient_ground", cleaned, flags=re.I)
    return cleaned


def _check_negation_flip(claim: str, evidence_text: str) -> bool:
    """Anchor-scoped polarity check comparing negation near matched substantive verbs/nouns.

    Avoids false positives from document-wide `bool('not' in A) != bool('not' in B)`
    and ignores case/Act 'No.' abbreviations and equivalent 'no provided period' vs
    'no period ... is provided' clause phrasing.
    """
    c_clean = _strip_case_no_abbrev(claim).lower()
    e_clean = _strip_case_no_abbrev(evidence_text).lower()
    # Direct passive statutory prohibition check (e.g. "is not to be given for any remote [loss]")
    if not _NEG_RE.search(c_clean):
        for m in _PASSIVE_NEG_FOR_RE.finditer(e_clean):
            noun = m.group(1)
            if noun not in {"purpose", "reason", "period", "time"} and re.search(rf"\b{re.escape(noun)}\b", c_clean):
                return True
    stop = {"the", "and", "for", "with", "that", "this", "from", "under", "shall", "have", "been", "are", "was", "where", "which", "any", "not", "may", "can", "will", "act", "section", "rule", "order", "cpc", "court", "india", "number"}
    c_toks = re.findall(r"[a-z]{4,}", c_clean)
    e_toks = re.findall(r"[a-z]{4,}", e_clean)
    shared = [w for w in dict.fromkeys(c_toks) if w not in stop and w in set(e_toks)]
    if not shared:
        return False
    neg_words = {"not", "never", "cannot", "barred", "forbidden", "inapplicable", "without", "no", "none", "nothing"}
    cw = re.findall(r"[a-z]+", c_clean)
    ew = re.findall(r"[a-z]+", e_clean)
    for anchor in shared[:8]:
        c_idx = next((i for i, w in enumerate(cw) if w == anchor), None)
        e_idx = next((i for i, w in enumerate(ew) if w == anchor), None)
        if c_idx is None or e_idx is None:
            continue
        c_neg = any(w in neg_words for w in cw[max(0, c_idx - 3) : c_idx + 1])
        e_neg = any(w in neg_words for w in ew[max(0, e_idx - 3) : e_idx + 1])
        if c_neg != e_neg:
            c_win = " ".join(cw[max(0, c_idx - 6) : c_idx + 3])
            e_win = " ".join(ew[max(0, e_idx - 6) : e_idx + 3])
            # Allow statutory phrase 'nothing in this section shall' vs concise positive summary
            if "nothing in this" in e_win or "not hereby" in e_win or "not preclude" in e_win or "not set up" in e_win:
                continue
            # Allow equivalent word order / determiner distance when BOTH clauses contain matching negator ("no"/"not")
            if ("no " in c_win and "no " in e_win) and anchor in {"provided", "prescribed", "specified", "period", "carries", "limitation"}:
                continue
            if ("not " in c_win and "not " in e_win) and any(w in neg_words for w in ew[max(0, e_idx - 5) : e_idx + 1]) and any(w in neg_words for w in cw[max(0, c_idx - 5) : c_idx + 1]):
                continue
            return True
    return False


def extract_evidence_span(claim: str, chunk_text: str, *, page_no: Optional[int] = None, section_ref: str = "", sha256: str = "") -> Dict[str, Any]:
    """Return the best verbatim sentence/clause span from authoritative source text."""
    raw = chunk_text or ""
    if not raw.strip():
        return {"quote": "", "char_start": 0, "char_end": 0, "page_no": page_no, "section_ref": section_ref, "sha256": sha256}
    # Split into sentence/semicolon clauses preserving offsets
    spans = list(re.finditer(r"[^.;\n]{20,}[.;]?", raw))
    if not spans:
        return {"quote": raw[:320].strip(), "char_start": 0, "char_end": min(320, len(raw)), "page_no": page_no, "section_ref": section_ref, "sha256": sha256}
    best_m = max(spans, key=lambda m: _token_overlap_ratio(claim, m.group(0)))
    return {
        "quote": best_m.group(0).strip()[:400],
        "char_start": best_m.start(),
        "char_end": best_m.end(),
        "page_no": page_no,
        "section_ref": section_ref,
        "sha256": sha256,
    }


def _same_section_context(primary_sec_ref: str, neighbor_sec_ref: str, neighbor_text: str) -> bool:
    """Only attach adjacent chunk for proviso checks if it belongs to the SAME section/rule."""
    p = (primary_sec_ref or "").strip().lower()
    n = (neighbor_sec_ref or "").strip().lower()
    if not n or n in {"preamble", "header"}:
        return True
    if n.startswith("proviso") or "proviso" in n:
        # e.g. "Order VII Rule 11 Proviso" matches "Order VII Rule 11"
        p_nums = re.findall(r"\d+[a-z]?", p)
        n_nums = re.findall(r"\d+[a-z]?", n)
        return (not n_nums) or (p_nums == n_nums)
    p_m = re.match(r"^\s*(?:section\s+|order\s+[ivxlc]+\s+rule\s+)?(\d+[a-z]?)\b", p)
    n_m = re.match(r"^\s*(?:section\s+|order\s+[ivxlc]+\s+rule\s+)?(\d+[a-z]?)\b", n)
    if p_m and n_m:
        return p_m.group(1) == n_m.group(1)
    # Continuation chunk starting with "(2)", "Provided that", or lowercase clause
    if re.match(r"^\s*(?:provided\s+that|\(\d+\)|\([a-z]\)|explanation)", (neighbor_text or "").lower()):
        return p_m is None or n_m is None
    return p == n


class IndependentLegalVerifier:
    """Blind double-verification + Stage-3 adjudication grounded in HybridLegalRAG."""

    def __init__(
        self,
        rag: HybridLegalRAG,
        db: Database,
        *,
        proposer_fn: Optional[Callable[[str, List[Dict[str, Any]]], Dict[str, Any]]] = None,
        async_proposer_fn: Optional[Callable[..., Any]] = None,
        graph: Any = None,
        use_graph: bool = True,
    ) -> None:
        self.rag = rag
        self.db = db
        self.proposer_fn = proposer_fn
        self.async_proposer_fn = async_proposer_fn
        ensure_legal_engine_schema(db)
        # Sprint 02: GraphRAG evidence is part of the actual verification
        # pipeline (Stage 2), not a standalone demo.  Deterministic/SQLite
        # only; an empty graph yields unknown_incomplete, never good law.
        self.use_graph = use_graph
        self.graph = graph
        if self.use_graph and self.graph is None:
            from lexagent.legal_graph import LegalGraph

            self.graph = LegalGraph(db, rag)

    def _graph_evidence(self, claim_text: str, *, as_of_date: str) -> Dict[str, Any]:
        """Multi-hop graph evidence for references extracted from the claim.

        Verified overruled/repealed treatment found here is surfaced to
        Stage 2 as contrary authority; unverified edges never determine
        status.  No graph evidence => abstention discipline unchanged.
        """
        # Sprint09 selective graph routing: graph is consulted only when
        # the claim needs amendment/treatment/temporal/conflict/multi-hop
        # analysis.  "enabled" = graph available; "consulted" = routed.
        try:
            from lexagent.runtime_pipeline import graph_route_decision

            route = graph_route_decision(claim_text)
        except Exception:
            route = {"use_graph": True, "reasons": ["route_unavailable_fail_open_to_graph"],
                     "policy": "selective_sprint09", "publication_allowed": False}
        out: Dict[str, Any] = {
            "enabled": bool(self.use_graph and self.graph is not None),
            "consulted": False,
            "route": route,
            "references": [],
            "treatments": [],
            "impacted_chapters": [],
            "publication_allowed": False,
        }
        if not out["enabled"] or not route["use_graph"]:
            return out
        out["consulted"] = True
        from lexagent.legal_graph import extract_references

        seen_chapters: List[str] = []
        for ref_info in extract_references(claim_text):
            ref = ref_info["ref"]
            trav = self.graph.traverse(ref, max_depth=2, max_nodes=50, direction="both")
            treatment = self.graph.subsequent_treatment(ref)
            out["references"].append(
                {"ref": ref, "reached_refs": [n["ref"] for n in trav["nodes"]],
                 "cycles_detected": trav.get("cycles_detected", 0)}
            )
            out["treatments"].append({"ref": ref, **treatment})
            for ch in self.graph.impacted_chapters(ref):
                if ch not in seen_chapters:
                    seen_chapters.append(ch)
        out["impacted_chapters"] = seen_chapters
        return out

    def _deterministic_stage1(self, claim_text: str, ev: List[Dict[str, Any]], *, as_of_date: str, fallback_reason: str = "") -> Dict[str, Any]:
        cite_check = detect_fabricated_or_unverified_citations(claim_text, self.rag)
        outdated = detect_outdated_statutes(claim_text, as_of_date=as_of_date)
        if cite_check["suspicious"] or cite_check["unverified_not_in_corpus"]:
            verdict = "contradicted_or_unverified_citation"
        elif outdated:
            verdict = "outdated_law"
        elif ev and not ev[0].get("is_toc") and ev[0]["scores"]["hybrid"] >= 0.25 and _token_overlap_ratio(claim_text, ev[0]["text"]) >= 0.30:
            verdict = "supported"
        else:
            verdict = "abstain"
        out: Dict[str, Any] = {
            "role": "deterministic_proposer",
            "inference_type": "deterministic_only",
            "verdict": verdict,
            "rationale": f"Top evidence score={ev[0]['scores']['hybrid'] if ev else 0.0}; outdated={len(outdated)}; unverified_cites={len(cite_check['unverified_not_in_corpus'])}.",
            "cited_chunk_ids": [h["id"] for h in ev[:2]],
        }
        if fallback_reason:
            out["llm_fallback_reason"] = redact_secrets(fallback_reason)[:300]
        return out

    def _format_proposer_res(self, res: Dict[str, Any]) -> Dict[str, Any]:
        inf_type = str(res.get("inference_type", "live_llm"))
        provider = str(res.get("provider", ""))
        model = str(res.get("model", ""))
        response_id = str(res.get("response_id", ""))
        tin = int(res.get("tokens_in", 0) or 0)
        tout = int(res.get("tokens_out", 0) or 0)
        cost = float(res.get("estimated_cost_inr", 0.0) or 0.0)
        receipt = dict(res.get("execution_receipt") or {})
        if not receipt:
            receipt = {
                "inference_type": inf_type,
                "provider": provider,
                "model": model,
                "response_id": response_id,
                "tokens_in": tin,
                "tokens_out": tout,
                "estimated_cost_inr": cost,
                "free_tier_only": True,
                "paid_fallback_blocked": True,
                "recorded_at": utc_now_iso(),
            }
        return {
            "role": "gemini_proposer" if inf_type == "live_llm" else str(res.get("role", "proposer")),
            "inference_type": inf_type,
            "verdict": str(res.get("verdict", "abstain")),
            "rationale": redact_secrets(str(res.get("rationale", "")))[:600],
            "cited_chunk_ids": list(res.get("cited_chunk_ids", [])),
            "model": model,
            "provider": provider,
            "response_id": response_id,
            "tokens_in": tin,
            "tokens_out": tout,
            "latency_ms": float(res.get("latency_ms", 0.0) or 0.0),
            "estimated_cost_inr": cost,
            "routing_reason": str(res.get("routing_reason", "")),
            "execution_receipt": receipt,
        }

    def _stage1_proposer(self, claim_text: str, *, jurisdiction: str, as_of_date: str) -> Dict[str, Any]:
        """Stage 1: Sync proposer or honest deterministic_only fallback."""
        ev = self.rag.search(claim_text, evidence_only=True, jurisdiction=jurisdiction, as_of_date=as_of_date, limit=5)
        if self.proposer_fn is not None:
            return self._format_proposer_res(self.proposer_fn(claim_text, ev))
        return self._deterministic_stage1(claim_text, ev, as_of_date=as_of_date)

    async def _stage1_proposer_async(self, claim_text: str, *, jurisdiction: str, as_of_date: str) -> Dict[str, Any]:
        """Stage 1 async: real Gemini proposer via encrypted vault/router, or honest deterministic fallback."""
        ev = self.rag.search(claim_text, evidence_only=True, jurisdiction=jurisdiction, as_of_date=as_of_date, limit=5)
        if self.async_proposer_fn is not None:
            res = await self.async_proposer_fn(claim_text, ev)
            if res.get("inference_type") == "live_llm":
                return self._format_proposer_res(res)
            return self._deterministic_stage1(
                claim_text,
                ev,
                as_of_date=as_of_date,
                fallback_reason=str(res.get("error") or res.get("inference_type") or "live_llm_unavailable"),
            )
        if self.proposer_fn is not None:
            return self._format_proposer_res(self.proposer_fn(claim_text, ev))
        return self._deterministic_stage1(claim_text, ev, as_of_date=as_of_date)

    def _stage2_blind_auditor(self, audit_in: AuditInput) -> Dict[str, Any]:
        """Stage 2: BLIND independent evidence retrieval and adversarial checks."""
        from lexagent.legal_rag import _chunk_matches_sec_num, _extract_section_numbers, is_toc_chunk

        # AuditInput structurally carries ZERO fields from Stage 1.
        raw_evidence = self.rag.search(
            audit_in.claim_text,
            evidence_only=True,
            jurisdiction=audit_in.jurisdiction,
            as_of_date=audit_in.as_of_date,
            context_window=1,
            limit=8,
        )
        # Never allow Bare Act TOC / Arrangement-of-Sections heading lines to verify substantive law!
        evidence = [h for h in raw_evidence if not h.get("is_toc") and not is_toc_chunk(h["text"], h.get("section_ref", ""), h.get("doc_kind", ""), h.get("page_no"))]
        toc_rejected_count = len(raw_evidence) - len(evidence)

        cite_check = detect_fabricated_or_unverified_citations(audit_in.claim_text, self.rag)
        outdated = detect_outdated_statutes(audit_in.claim_text, as_of_date=audit_in.as_of_date)
        bilingual = check_bilingual_consistency(audit_in.claim_text, audit_in.punjabi_text) if audit_in.punjabi_text else None

        issues: List[str] = []
        contrary_authority: List[Dict[str, Any]] = []
        proviso_alerts: List[str] = []

        if cite_check["suspicious"]:
            issues.append(f"Suspicious/possibly fabricated citation(s): {cite_check['suspicious']}.")
        if cite_check["unverified_not_in_corpus"]:
            issues.append(f"Citation(s) not present in authoritative corpus: {cite_check['unverified_not_in_corpus']}.")
        if outdated:
            issues.append(f"Legacy statute(s) cited without transitional note: {[o['old_act'] + ' ' + o['old_section'] for o in outdated]}.")
        if bilingual and not bilingual["ok"]:
            issues.extend(bilingual["issues"])

        # Check subsequent treatment / contrary authority for cited refs or strongly matching docs.
        refs_to_check = set(cite_check["found"])
        for h in evidence[:3]:
            if h.get("citation") and (
                h["scores"]["exact_citation"] > 0 or _token_overlap_ratio(audit_in.claim_text, h["text"]) >= 0.30
            ):
                refs_to_check.add(h["citation"])
        for ref in refs_to_check:
            tr = self.rag.get_subsequent_treatment(ref)
            if tr["status"] in {"overruled", "distinguished", "repealed", "amended"}:
                contrary_authority.append(tr)
                issues.append(f"Subsequent treatment alert for '{ref}': {tr['status']}.")

        graph_evidence = self._graph_evidence(audit_in.claim_text, as_of_date=audit_in.as_of_date)
        for tr in graph_evidence["treatments"]:
            if tr.get("status") in {"overruled", "distinguished", "repealed", "amended"}:
                if not any(c.get("citation") == tr["ref"] for c in contrary_authority):
                    contrary_authority.append(
                        {"citation": tr["ref"], "status": tr["status"], "source": "legal_graph_verified_edges"}
                    )
                issues.append(f"Graph subsequent-treatment alert for '{tr['ref']}': {tr['status']}.")

        # Check section consistency, exact evidence span, proviso omission, absolutist flips & numeric/negation contradictions.
        contradiction = ""
        best = evidence[0] if evidence else None
        best_overlap = _token_overlap_ratio(audit_in.claim_text, best["text"]) if best else 0.0
        claim_secs = _extract_section_numbers(audit_in.claim_text)
        section_match = True
        evidence_span = None
        entailment_ok = False

        if best is not None:
            evidence_span = extract_evidence_span(
                audit_in.claim_text,
                best["text"],
                page_no=best.get("page_no"),
                section_ref=best.get("section_ref", ""),
                sha256=best.get("sha256", ""),
            )
            # If claim explicitly references Section/Article/Order+Rule, require strict match (never cross-Order!).
            if claim_secs and best.get("doc_kind") in {"statute", "rules"}:
                b_sec = str(best.get("section_ref") or "").lower()
                b_text = best["text"].lower()
                orders_in_b = re.findall(r"\border\s+([ivxlc]+)\b", b_sec)
                b_ok = any(_chunk_matches_sec_num(sn, b_sec, b_text[:250]) for sn in claim_secs) or any(
                    (not orders_in_b or "vii" in orders_in_b) and ("order vii rule 11" in b_text[:200] or "11. rejection" in b_text[:120])
                    for sn in claim_secs
                    if sn == "oviir11"
                )
                section_match = b_ok

            if section_match and (best_overlap >= 0.25 or best["scores"]["exact_citation"] > 0 or best["scores"]["exact_section"] > 0):
                num_err = _check_numeric_contradiction(audit_in.claim_text, best["text"])
                if num_err:
                    contradiction = num_err
                    issues.append(num_err)
                if best_overlap >= 0.35 and _check_negation_flip(audit_in.claim_text, best["text"]):
                    contradiction = contradiction or "Polarity/negation mismatch against authoritative source text."
                    issues.append("Polarity/negation mismatch against authoritative source text.")
                # Same-section proviso scoping so Rule 11's proviso never falsely flags Rule 12!
                same_ctx = [
                    c for c in best.get("context_chunks", [])
                    if _same_section_context(best.get("section_ref", ""), c.get("section_ref", ""), c.get("text", ""))
                ]
                combined_src = best["text"] + " " + " ".join(c["text"] for c in same_ctx)
                # Catch absolutist claims ("always", "never", "every", "completely") contradicting qualified statutory text
                if _ABSOLUTIST_RE.search(audit_in.claim_text) and _QUALIFIER_RE.search(combined_src) and not PROVISO_MARKERS.search(audit_in.claim_text):
                    proviso_alerts.append(
                        f"Absolutist claim conflicts with qualified/exception-bearing language in {best['id']} (p.{best.get('page_no')})."
                    )
                elif PROVISO_MARKERS.search(combined_src) and not PROVISO_MARKERS.search(audit_in.claim_text):
                    proviso_alerts.append(
                        f"Source chunk {best['id']} (p.{best.get('page_no')}) or its same-section continuation contains a proviso/exception absent from the claim."
                    )
                span_ov = _token_overlap_ratio(audit_in.claim_text, evidence_span["quote"])
                # Strip statutory header boilerplate so "Order VII Rule 1 CPC" alone cannot pass wrong rule text!
                _bp = {
                    "the", "and", "for", "with", "that", "this", "from", "under", "shall", "have", "been", "are", "was",
                    "may", "can", "not", "all", "any", "into", "over", "after", "before", "without", "against", "which",
                    "where", "when", "upon", "such", "also", "more", "than", "then", "only", "even", "both", "very",
                    "order", "rule", "section", "article", "act", "cpc", "bns", "bnss", "bsa", "ipc", "crpc", "iea",
                    "india", "indian", "punjab", "high", "district", "court", "courts", "civil", "code", "law", "rule",
                    "iii", "iv", "vi", "vii", "viii", "ix", "xi", "xii", "xiv", "xv", "xvi", "xvii", "xx", "xxi", "xxx",
                    "xxxix", "xliii", "1870", "1872", "1908", "1918", "1963", "1973", "1999", "2015", "2018", "2023",
                    "who", "does", "his", "her", "its", "their", "them", "they", "one", "two", "three", "being",
                }
                c_sub = {w for w in re.findall(r"[a-z0-9]{3,}", audit_in.claim_text.lower()) if w not in _bp}
                e_sub = {w for w in re.findall(r"[a-z0-9]{3,}", best["text"].lower()) if w not in _bp}
                sub_ov = (len(c_sub & e_sub) / len(c_sub)) if c_sub else 0.0
                # Standalone "Rule 99" must appear in best evidence.
                rule_nums = re.findall(r"\brule\s+(\d+[a-z]?)\b", audit_in.claim_text.lower())
                e_hay = f"{best.get('section_ref','')} {best.get('title','')} {best['text']}".lower()
                rule_ok = all(re.search(rf"\b(?:rule\s+)?{re.escape(rn)}\b", e_hay) for rn in rule_nums)
                # Explicit currency amounts (e.g. INR 777, Rs. 500, ₹50) must exist in evidence.
                amts = re.findall(r"(?:inr|rs\.?|₹)\s*([\d,]+)", audit_in.claim_text.lower())
                amt_ok = all(a.replace(",", "") in e_hay.replace(",", "") for a in amts)
                # Explicit competing state/High Court names (e.g. Delhi, Bombay, Madras) must exist in evidence.
                _states = ("delhi", "bombay", "calcutta", "madras", "karnataka", "kerala", "allahabad", "gujarat", "rajasthan", "maharashtra", "telangana")
                st_ok = all(st in e_hay for st in _states if re.search(rf"\b{st}\b", audit_in.claim_text.lower()))
                if not rule_ok or not amt_ok or not st_ok:
                    section_match = section_match and rule_ok
                    issues.append("Claim references specific Rule/fee/state authority absent from retrieved primary-source text.")
                entailment_ok = bool(
                    best_overlap >= 0.30 and span_ov >= 0.25 and sub_ov >= 0.45
                    and rule_ok and amt_ok and st_ok
                    and not contradiction and not proviso_alerts
                )

        # Sprint09 FP safeguards (Sprint07 decide_safeguarded, adapted):
        # demanded-slot / numeric-premise / amendment-year / jurisdiction /
        # negation / outdated / truncated checks over the retrieved hits.
        # A safeguard abstention can only downgrade "supported" to abstain;
        # it never promotes, and contradiction/outdated verdicts stand.
        try:
            from lexagent.runtime_pipeline import safeguard_decision

            fp_safeguards = safeguard_decision(
                audit_in.claim_text, evidence,
                citation_suspicious=bool(cite_check["suspicious"]),
            )
        except Exception as exc:
            fp_safeguards = {"decision": "abstain",
                             "reasons": [f"safeguard_unavailable:{str(exc)[:120]}"],
                             "slots_demanded": [], "coverage": 0.0,
                             "publication_allowed": False}
        if fp_safeguards["decision"] == "abstain" and fp_safeguards["reasons"]:
            issues.append(f"FP safeguard abstention: {fp_safeguards['reasons']}.")

        # Strict verdict: requires non-TOC body chunk, section consistency, exact evidence span, and entailment!
        if cite_check["suspicious"] or contradiction:
            verdict = "contradicted"
        elif any(c["status"] in {"overruled", "repealed"} for c in contrary_authority):
            verdict = "contradicted"
        elif cite_check["unverified_not_in_corpus"]:
            verdict = "abstain_missing_citation_evidence"
        elif outdated:
            verdict = "outdated_law"
        elif bilingual and not bilingual["ok"]:
            verdict = "discrepancy_bilingual"
        elif not evidence or not section_match or best_overlap < 0.30 or not evidence_span or not evidence_span.get("quote"):
            verdict = "abstain"
        elif proviso_alerts:
            verdict = "discrepancy_missing_exception"
        elif not entailment_ok:
            verdict = "abstain"
        elif fp_safeguards["decision"] == "abstain":
            verdict = "abstain"
        else:
            verdict = "supported"

        return {
            "role": "independent_auditor",
            "blind_to_proposer": True,
            "verdict": verdict,
            "evidence_count": len(evidence),
            "toc_rejected_count": toc_rejected_count,
            "section_match": section_match,
            "entailment_check": entailment_ok,
            "evidence_span": evidence_span,
            "cited_chunk_ids": [h["id"] for h in evidence[:3]],
            "best_evidence_overlap": best_overlap,
            "best_evidence": (
                {
                    "chunk_id": best["id"],
                    "doc_id": best["doc_id"],
                    "source_code": best["source_code"],
                    "title": best["title"],
                    "citation": best["citation"],
                    "section_ref": best["section_ref"],
                    "paragraph_no": best["paragraph_no"],
                    "page_no": best["page_no"],
                    "sha256": best["sha256"],
                    "evidence_integrity": best["evidence_integrity"],
                    "authenticity_confirmed": bool(best["authenticity_confirmed"]),
                    "treatment_status": self.rag.get_subsequent_treatment(best["citation"] or best["doc_id"])["status"],
                    "score": best["scores"]["hybrid"],
                }
                if best
                else None
            ),
            "citation_check": cite_check,
            "outdated_statutes": outdated,
            "contrary_authority": contrary_authority,
            "graph_evidence": graph_evidence,
            "fp_safeguards": fp_safeguards,
            "saving_clause": __import__(
                "lexagent.hybrid_v2.verification_guard_v2", fromlist=["check_saving_clause"]
            ).check_saving_clause(audit_in.claim_text, as_of_date=audit_in.as_of_date),
            "proviso_alerts": proviso_alerts,
            "bilingual_check": bilingual,
            "issues": issues,
        }

    def _stage3_adjudicate(self, s1: Dict[str, Any], s2: Dict[str, Any]) -> Dict[str, Any]:
        """Stage 3: Resolve disagreements conservatively. Never promotes without substantive evidence."""
        v1, v2 = s1["verdict"], s2["verdict"]
        ev_present = bool(s2.get("best_evidence")) and float(s2.get("best_evidence_overlap", 0.0)) >= 0.30
        auth_ok = bool(ev_present and s2["best_evidence"]["authenticity_confirmed"])
        if v1 == v2 == "supported":
            if not ev_present:
                return {"triggered": False, "outcome": "abstained_insufficient_evidence", "reason": "Agreement without substantive primary-source overlap cannot verify a claim."}
            return {
                "triggered": False,
                "outcome": "verified_primary_source" if auth_ok else "verified_local_corpus_pending_authenticity",
                "reason": "Independent stages agree with substantive primary-source support.",
            }
        # Disagreement or issue detected -> conservative adjudication.
        if v2 in {"contradicted"}:
            return {"triggered": v1 != v2, "outcome": "rejected_contradicted", "reason": f"Independent auditor found contradiction ({v1} vs {v2})."}
        if v2 == "outdated_law":
            return {"triggered": v1 != v2, "outcome": "outdated_law_flagged", "reason": "Legacy Act cited without transitional note."}
        if v2 in {"discrepancy_missing_exception", "discrepancy_bilingual"}:
            return {"triggered": v1 != v2, "outcome": "discrepancy_detected", "reason": f"Material omission or bilingual mismatch ({v2})."}
        if not ev_present or v2 in {"abstain", "abstain_missing_citation_evidence"}:
            return {"triggered": v1 != v2, "outcome": "abstained_insufficient_evidence", "reason": f"Insufficient authoritative primary-source evidence ({v1} vs {v2})."}
        return {"triggered": True, "outcome": "quarantined_disagreement", "reason": f"Unresolved disagreement between proposer ({v1}) and auditor ({v2})."}

    def _finalize_claim(
        self,
        claim_text: str,
        s1: Dict[str, Any],
        *,
        category: str,
        jurisdiction: str,
        as_of_date: str,
        punjabi_text: str,
        repo: str,
        file_path: str,
        chapter_id: str,
        section_id: str,
        persist: bool,
    ) -> Dict[str, Any]:
        audit_in = AuditInput(
            claim_text=claim_text,
            category=category,
            jurisdiction=jurisdiction,
            as_of_date=as_of_date,
            punjabi_text=punjabi_text,
        )
        s2 = self._stage2_blind_auditor(audit_in)
        s3 = self._stage3_adjudicate(s1, s2)
        claim_id = new_id("clm")
        now = utc_now_iso()
        evidence_list = [s2["best_evidence"]] if s2.get("best_evidence") else []
        if persist:
            self.db.execute(
                "INSERT INTO legal_claims ("
                "id, repo, file_path, chapter_id, section_id, category, claim_text, punjabi_text, "
                "status, inference_type, stage1_json, stage2_json, stage3_json, evidence_json, created_at, updated_at"
                ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    claim_id, repo, file_path, chapter_id, section_id, category,
                    redact_secrets(claim_text)[:2000], redact_secrets(punjabi_text)[:2000],
                    s3["outcome"], s1["inference_type"],
                    json.dumps(s1), json.dumps(s2), json.dumps(s3), json.dumps(evidence_list),
                    now, now,
                ),
            )
        return {
            "claim_id": claim_id,
            "status": s3["outcome"],
            "inference_type": s1["inference_type"],
            "stage1": s1,
            "stage2": s2,
            "stage3": s3,
            "evidence": evidence_list,
        }

    def verify_claim(
        self,
        claim_text: str,
        *,
        category: str = "statutory_statement",
        jurisdiction: str = "India",
        as_of_date: str = "2027-01-01",
        punjabi_text: str = "",
        repo: str = "",
        file_path: str = "",
        chapter_id: str = "",
        section_id: str = "",
        persist: bool = True,
    ) -> Dict[str, Any]:
        s1 = self._stage1_proposer(claim_text, jurisdiction=jurisdiction, as_of_date=as_of_date)
        return self._finalize_claim(
            claim_text, s1, category=category, jurisdiction=jurisdiction, as_of_date=as_of_date,
            punjabi_text=punjabi_text, repo=repo, file_path=file_path,
            chapter_id=chapter_id, section_id=section_id, persist=persist,
        )

    async def verify_claim_async(
        self,
        claim_text: str,
        *,
        category: str = "statutory_statement",
        jurisdiction: str = "India",
        as_of_date: str = "2027-01-01",
        punjabi_text: str = "",
        repo: str = "",
        file_path: str = "",
        chapter_id: str = "",
        section_id: str = "",
        persist: bool = True,
    ) -> Dict[str, Any]:
        s1 = await self._stage1_proposer_async(claim_text, jurisdiction=jurisdiction, as_of_date=as_of_date)
        return self._finalize_claim(
            claim_text, s1, category=category, jurisdiction=jurisdiction, as_of_date=as_of_date,
            punjabi_text=punjabi_text, repo=repo, file_path=file_path,
            chapter_id=chapter_id, section_id=section_id, persist=persist,
        )


class CorrectionStore:
    """Versioned discrepancy & bilingual correction proposals preserving original text."""

    def __init__(self, db: Database) -> None:
        self.db = db
        ensure_legal_engine_schema(db)

    def create_correction(
        self,
        *,
        claim_id: str,
        repo: str,
        file_path: str,
        chapter_id: str,
        section_id: str,
        original_text: str,
        error_description: str,
        authoritative_evidence: List[Dict[str, Any]],
        proposed_english: str,
        proposed_punjabi: str = "",
        severity: str = "medium",
        review_outcome: str = "pending_owner_review",
    ) -> Dict[str, Any]:
        if severity not in {"critical", "high", "medium", "low"}:
            raise ValueError("Invalid severity.")
        cid = new_id("cor")
        now = utc_now_iso()
        history = [{"event": "created", "at": now, "outcome": review_outcome, "original_sha256": __import__("hashlib").sha256(original_text.encode("utf-8")).hexdigest()}]
        self.db.execute(
            "INSERT INTO legal_corrections ("
            "id, claim_id, repo, file_path, chapter_id, section_id, original_text, error_description, "
            "authoritative_evidence_json, proposed_english, proposed_punjabi, severity, review_outcome, "
            "verified_at, history_json, updated_at"
            ") VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                cid, claim_id, repo, file_path, chapter_id, section_id,
                original_text, error_description[:1000], json.dumps(authoritative_evidence),
                proposed_english, proposed_punjabi, severity, review_outcome,
                now, json.dumps(history), now,
            ),
        )
        return self.get_correction(cid) or {}

    def get_correction(self, correction_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM legal_corrections WHERE id = ?", (correction_id,))
        if not row:
            return None
        d = dict(row)
        d["authoritative_evidence"] = json.loads(d.pop("authoritative_evidence_json", "[]") or "[]")
        d["history"] = json.loads(d.pop("history_json", "[]") or "[]")
        return d

    def list_corrections(self, *, limit: int = 100) -> List[Dict[str, Any]]:
        rows = self.db.query_all("SELECT * FROM legal_corrections ORDER BY updated_at DESC LIMIT ?", (limit,))
        out = []
        for row in rows:
            d = dict(row)
            d["authoritative_evidence"] = json.loads(d.pop("authoritative_evidence_json", "[]") or "[]")
            d["history"] = json.loads(d.pop("history_json", "[]") or "[]")
            out.append(d)
        return out

    def render_unified_diff(self, correction_id: str) -> str:
        c = self.get_correction(correction_id)
        if not c:
            raise KeyError(correction_id)
        orig = [(line + "\n") for line in c["original_text"].splitlines()] or ["\n"]
        prop = [(line + "\n") for line in c["proposed_english"].splitlines()] or ["\n"]
        return "".join(
            difflib.unified_diff(
                orig,
                prop,
                fromfile=f"a/{c['file_path'] or 'study_material.md'}",
                tofile=f"b/{c['file_path'] or 'study_material.md'}",
            )
        )


def classify_judicial_order_kind(text: str, type_code: str = "") -> str:
    """Honest separation of final judgments, interim orders, and procedural orders."""
    head = (text or "")[:3000]
    tail = (text or "")[-1500:]
    if type_code == "j" or re.search(r"\bJ\s+U\s+D\s+G\s+M?\s*E\s+N\s+T\b", head, re.I):
        return "final_judgment"
    if re.search(r"\b(status\s+quo|interim\s+order|ex[- ]?parte\s+stay|stay\s+granted|ad[- ]?interim)\b", tail, re.I):
        return "interim_order"
    if re.search(r"\b(dismissed|disposed\s+of|allowed|partly\s+allowed)\b", tail, re.I):
        return "final_order"
    return "procedural_order"


def build_judgment_card(
    doc: Dict[str, Any],
    page_texts: Sequence[Tuple[int, str]],
    *,
    linked_chapters: Sequence[str] = (),
    type_code: str = "",
    verified_punjabi_summary: str = "",
) -> Dict[str, Any]:
    """Structured §9 judgment card strictly grounded in extracted PDF pages."""
    joined = "\n\n".join(f"[Page {p}] {t}" for p, t in page_texts if t)
    head = joined[:4000]
    tail = joined[-1200:]
    insc = re.search(r"\b(20\d{2}\s+INSC\s+\d+)\b", head)
    bench_m = re.findall(r"(HON'?BLE\s+(?:MR\.|MRS\.|MS\.)?\s*JUSTICE\s+[A-Z .]+)", head, re.I)
    statutes = sorted(
        set(
            re.findall(
                r"\b(?:BNS|BNSS|BSA|IPC|Cr\.?\s*P\.?\s*C\.?|IEA|NI\s+Act|NDPS|POCSO|CPC|Limitation\s+Act|Dowry\s+Prohibition\s+Act|Section\s+\d+[A-Z]?(?:\s*\(\d+\))?|Article\s+\d+)\b",
                joined,
                re.I,
            )
        )
    )
    disp_m = re.search(r"(allowed|dismissed|disposed\s+of|partly\s+allowed|remanded|set\s+aside)", tail, re.I)
    first_para = page_texts[0][1][:500].strip() if page_texts and page_texts[0][1] else ""
    tc = type_code or ("j" if doc.get("doc_kind") == "judgment" else "o")
    return {
        "doc_id": doc.get("doc_id") or doc.get("id", ""),
        "case_name": doc.get("title", ""),
        "case_number": doc.get("case_number", "") or "not_present_in_metadata",
        "neutral_citation": doc.get("citation", "") or (insc.group(1) if insc else "unavailable"),
        "decision_date": doc.get("publication_date", ""),
        "court": doc.get("source_code", ""),
        "judicial_kind": classify_judicial_order_kind(joined, tc),
        "bench": list(dict.fromkeys(" ".join(b.split()) for b in bench_m))[:5],
        "statutory_provisions": statutes[:20],
        "facts_excerpt_page_1": first_para or "not_extracted",
        "findings_tail_excerpt": tail[-600:].strip() if tail else "not_extracted",
        "final_disposition": disp_m.group(1) if disp_m else "manual_review_required",
        "punjabi_summary": verified_punjabi_summary or "pending_verified_translation",
        "subsequent_treatment": "unknown_incomplete",
        "official_url": doc.get("official_url", ""),
        "sha256": doc.get("sha256", ""),
        "authenticity_confirmed": False,
        "integrity_only_not_authenticity": True,
        "linked_academy_chapters": list(linked_chapters),
        "publication_allowed": False,
    }


class LegalMissionRunner:
    """Persistent checkpointed verification mission runner (start/step/pause/resume/cancel)."""

    def __init__(self, db: Database, verifier: IndependentLegalVerifier) -> None:
        self.db = db
        self.verifier = verifier
        ensure_legal_engine_schema(db)

    def create_mission(self, title: str, claims: List[Dict[str, Any]], *, scope: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        mid = new_id("lmis")
        now = utc_now_iso()
        cp = {"claims": claims, "results": []}
        self.db.execute(
            "INSERT INTO legal_missions (id, title, scope_json, status, total_items, next_index, checkpoint_json, summary_json, created_at, updated_at) "
            "VALUES (?,?,?,'pending',?,0,?,'{}',?,?)",
            (mid, title[:200], json.dumps(scope or {}), len(claims), json.dumps(cp), now, now),
        )
        return self.get_mission(mid) or {}

    def get_mission(self, mission_id: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one("SELECT * FROM legal_missions WHERE id = ?", (mission_id,))
        if not row:
            return None
        d = dict(row)
        d["scope"] = json.loads(d.pop("scope_json", "{}") or "{}")
        d["checkpoint"] = json.loads(d.pop("checkpoint_json", "{}") or "{}")
        d["summary"] = json.loads(d.pop("summary_json", "{}") or "{}")
        return d

    def set_status(self, mission_id: str, action: str) -> Dict[str, Any]:
        m = self.get_mission(mission_id)
        if not m:
            raise KeyError(mission_id)
        mapping = {"pause": "paused", "resume": "running", "cancel": "cancelled"}
        if action not in mapping:
            raise ValueError(f"Unsupported action '{action}'.")
        if m["status"] in {"completed", "cancelled"} and action != "cancel":
            raise ValueError(f"Cannot {action} mission in status '{m['status']}'.")
        self.db.execute("UPDATE legal_missions SET status = ?, updated_at = ? WHERE id = ?", (mapping[action], utc_now_iso(), mission_id))
        return self.get_mission(mission_id) or {}

    def run_steps(self, mission_id: str, *, max_steps: Optional[int] = None) -> Dict[str, Any]:
        m = self.get_mission(mission_id)
        if not m:
            raise KeyError(mission_id)
        if m["status"] in {"paused", "cancelled", "completed"}:
            return m
        self.db.execute("UPDATE legal_missions SET status = 'running', updated_at = ? WHERE id = ?", (utc_now_iso(), mission_id))
        claims = m["checkpoint"]["claims"]
        results = list(m["checkpoint"]["results"])
        idx = int(m["next_index"])
        ran = 0
        while idx < len(claims):
            cur = self.get_mission(mission_id)
            if cur and cur["status"] in {"paused", "cancelled"}:
                return cur
            if max_steps is not None and ran >= max_steps:
                break
            c = claims[idx]
            res = self.verifier.verify_claim(
                c["claim_text"],
                category=c.get("category", "statutory_statement"),
                jurisdiction=c.get("jurisdiction", "India"),
                as_of_date=c.get("as_of_date", "2027-01-01"),
                punjabi_text=c.get("punjabi_text", ""),
                repo=c.get("repo", ""),
                file_path=c.get("file_path", ""),
                chapter_id=c.get("chapter_id", ""),
                section_id=c.get("section_id", ""),
            )
            results.append({"index": idx, "claim_id": res["claim_id"], "status": res["status"], "inference_type": res["inference_type"]})
            idx += 1
            ran += 1
            status = "completed" if idx >= len(claims) else "running"
            counts: Dict[str, int] = {}
            for r in results:
                counts[r["status"]] = counts.get(r["status"], 0) + 1
            self.db.execute(
                "UPDATE legal_missions SET status = ?, next_index = ?, checkpoint_json = ?, summary_json = ?, updated_at = ? WHERE id = ?",
                (status, idx, json.dumps({"claims": claims, "results": results}), json.dumps({"counts": counts, "processed": idx}), utc_now_iso(), mission_id),
            )
        return self.get_mission(mission_id) or {}

    async def run_steps_async(self, mission_id: str, *, max_steps: Optional[int] = None) -> Dict[str, Any]:
        m = self.get_mission(mission_id)
        if not m:
            raise KeyError(mission_id)
        if m["status"] in {"paused", "cancelled", "completed"}:
            return m
        self.db.execute("UPDATE legal_missions SET status = 'running', updated_at = ? WHERE id = ?", (utc_now_iso(), mission_id))
        claims = m["checkpoint"]["claims"]
        results = list(m["checkpoint"]["results"])
        idx = int(m["next_index"])
        ran = 0
        while idx < len(claims):
            cur = self.get_mission(mission_id)
            if cur and cur["status"] in {"paused", "cancelled"}:
                return cur
            if max_steps is not None and ran >= max_steps:
                break
            c = claims[idx]
            res = await self.verifier.verify_claim_async(
                c["claim_text"],
                category=c.get("category", "statutory_statement"),
                jurisdiction=c.get("jurisdiction", "India"),
                as_of_date=c.get("as_of_date", "2027-01-01"),
                punjabi_text=c.get("punjabi_text", ""),
                repo=c.get("repo", ""),
                file_path=c.get("file_path", ""),
                chapter_id=c.get("chapter_id", ""),
                section_id=c.get("section_id", ""),
            )
            results.append({"index": idx, "claim_id": res["claim_id"], "status": res["status"], "inference_type": res["inference_type"]})
            idx += 1
            ran += 1
            status = "completed" if idx >= len(claims) else "running"
            counts: Dict[str, int] = {}
            for r in results:
                counts[r["status"]] = counts.get(r["status"], 0) + 1
            self.db.execute(
                "UPDATE legal_missions SET status = ?, next_index = ?, checkpoint_json = ?, summary_json = ?, updated_at = ? WHERE id = ?",
                (status, idx, json.dumps({"claims": claims, "results": results}), json.dumps({"counts": counts, "processed": idx}), utc_now_iso(), mission_id),
            )
        return self.get_mission(mission_id) or {}


def benchmark_report(labeled_results: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Measure false verification rate and abstention honestly on a labeled benchmark.

    Each item: {"expected_valid": bool, "status": str, "inference_type": str}.
    """
    verified_statuses = {"verified_primary_source", "verified_local_corpus_pending_authenticity"}
    tp = fp = tn = fn = abstained_pos = abstained_neg = 0
    for item in labeled_results:
        is_ver = item["status"] in verified_statuses
        is_abs = item["status"] == "abstained_insufficient_evidence"
        if item["expected_valid"]:
            if is_ver:
                tp += 1
            elif is_abs:
                abstained_pos += 1
            else:
                fn += 1
        else:
            if is_ver:
                fp += 1
            elif is_abs:
                abstained_neg += 1
            else:
                tn += 1
    total_neg = fp + tn + abstained_neg
    total_pos = tp + fn + abstained_pos
    fvr = round(fp / total_neg, 4) if total_neg else 0.0
    inf_types = sorted({i.get("inference_type", "deterministic_only") for i in labeled_results})
    return {
        "total": len(labeled_results),
        "expected_valid_count": total_pos,
        "expected_invalid_count": total_neg,
        "true_verified": tp,
        "false_verified": fp,
        "true_flagged_or_rejected": tn,
        "false_rejected": fn,
        "abstained_on_valid": abstained_pos,
        "abstained_on_invalid": abstained_neg,
        "false_verification_rate": fvr,
        "inference_types": inf_types,
    }


def dashboard_snapshot(db: Database) -> Dict[str, Any]:
    """§10 Legal Verification Centre read-only telemetry."""
    ensure_legal_engine_schema(db)
    docs_by_col = {
        r["collection"]: r["cnt"]
        for r in db.query_all("SELECT collection, COUNT(*) AS cnt FROM legal_documents GROUP BY collection")
    }
    claims_by_status = {
        r["status"]: r["cnt"]
        for r in db.query_all("SELECT status, COUNT(*) AS cnt FROM legal_claims GROUP BY status")
    }
    chapter_rows = db.query_all(
        "SELECT chapter_id, status, COUNT(*) AS cnt FROM legal_claims WHERE chapter_id != '' GROUP BY chapter_id, status"
    )
    by_chapter: Dict[str, Dict[str, int]] = {}
    for r in chapter_rows:
        by_chapter.setdefault(r["chapter_id"], {})[r["status"]] = r["cnt"]
    corrections_count = (db.query_one("SELECT COUNT(*) AS cnt FROM legal_corrections") or {"cnt": 0})["cnt"]
    missions = db.query_all("SELECT id, title, status, total_items, next_index, summary_json, updated_at FROM legal_missions ORDER BY updated_at DESC LIMIT 20")
    ocr_pending = (db.query_one("SELECT COUNT(*) AS cnt FROM legal_documents WHERE ocr_required = 1") or {"cnt": 0})["cnt"]
    return {
        "documents_by_collection": docs_by_col,
        "ocr_pending_documents": ocr_pending,
        "claims_by_status": claims_by_status,
        "chapters": by_chapter,
        "total_corrections": corrections_count,
        "missions": [{**m, "summary": json.loads(m.pop("summary_json", "{}") or "{}")} for m in missions],
        "free_tier_only": True,
        "estimated_cost_inr": 0.0,
        "publication_allowed": False,
    }
