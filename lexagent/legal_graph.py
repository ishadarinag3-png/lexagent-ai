"""GraphRAG foundation for LexAgent: deterministic legal reference graph.

Zero-cost, SQLite-only, no live APIs and no new dependencies.  This module
layers a richer node/edge graph over the legacy ``citation_edges`` table in
:mod:`lexagent.legal_rag` without modifying it.

Evidence discipline (the core invariant):

* A citation's mere existence NEVER implies treatment.  ``overrules`` /
  ``distinguishes`` / ``follows`` / ``affirms`` (and ``repeals``) are only
  classified ``verified`` when an explicit judicial-voice phrase such as
  "is overruled", "stands overruled", "we distinguish" or "is affirmed"
  appears in the *same sentence* as the citation.  Bare third-person
  commentary ("X overrules Y", "therefore overrules") is not verification;
  such references stay ``relation="cites"``, ``classification="unverified"``.
* The explicit :meth:`LegalGraph.add_edge` API raises ``ValueError`` for a
  verified treatment edge without evidence text; extraction downgrades to
  ``cites``/``unverified`` instead of raising.
* Unverified treatment edges are reported separately and never determine a
  subsequent-treatment status.  Absence of verified evidence yields
  ``unknown_incomplete`` -- never an assumption of good law.
* ``publication_allowed`` is ``False`` on every result this module returns.
  Nothing here publishes, deploys, or calls a paid/live service.
"""

from __future__ import annotations

import json
import re
from collections import deque
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lexagent.db import Database, new_id, utc_now_iso
from lexagent.legal_rag import LEGAL_RELATIONS, ensure_legal_engine_schema

__all__ = [
    "NODE_TYPES",
    "GRAPH_RELATIONS",
    "CLASSIFICATIONS",
    "VERIFIED_TREATMENT_RELATIONS",
    "TREATMENT_RELATIONS",
    "ensure_graph_schema",
    "extract_references",
    "classify_treatment",
    "graph_augmented_search",
    "LegalGraph",
]

NODE_TYPES = (
    "judgment",
    "court",
    "statute",
    "section",
    "order",
    "rule",
    "amendment",
    "study_chapter",
    "unknown",
)

GRAPH_RELATIONS = (
    "cites",
    "overrules",
    "distinguishes",
    "follows",
    "affirms",
    "supersedes",
    "amends",
    "applies_to_chapter",
    "decided_by",
    "part_of",
    "references",
    "repeals",
)

CLASSIFICATIONS = ("verified", "unverified")

# Relations that assert how a later authority treats an earlier one.  A
# verified edge of one of these kinds requires explicit evidence text.
VERIFIED_TREATMENT_RELATIONS = (
    "overrules",
    "distinguishes",
    "follows",
    "affirms",
    "repeals",
)

# All relations considered when reporting subsequent treatment.
TREATMENT_RELATIONS = (
    "overrules",
    "distinguishes",
    "follows",
    "affirms",
    "amends",
    "supersedes",
    "repeals",
)

_MAX_TRAVERSAL_DEPTH = 4

_GRAPH_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS legal_graph_nodes (
    id TEXT PRIMARY KEY,
    node_type TEXT NOT NULL DEFAULT 'unknown'
        CHECK (node_type IN ('judgment','court','statute','section','order','rule','amendment','study_chapter','unknown')),
    label TEXT NOT NULL DEFAULT '',
    jurisdiction TEXT NOT NULL DEFAULT '',
    effective_from TEXT NOT NULL DEFAULT '',
    effective_to TEXT NOT NULL DEFAULT '',
    meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_lgnode_type ON legal_graph_nodes(node_type);

CREATE TABLE IF NOT EXISTS legal_graph_edges (
    id TEXT PRIMARY KEY,
    from_ref TEXT NOT NULL,
    to_ref TEXT NOT NULL,
    relation TEXT NOT NULL
        CHECK (relation IN ('cites','overrules','distinguishes','follows','affirms','supersedes','amends','applies_to_chapter','decided_by','part_of','references','repeals')),
    classification TEXT NOT NULL DEFAULT 'unverified'
        CHECK (classification IN ('verified','unverified')),
    evidence_chunk_id TEXT NOT NULL DEFAULT '',
    evidence_text TEXT NOT NULL DEFAULT '',
    provenance TEXT NOT NULL DEFAULT '',
    extractor TEXT NOT NULL DEFAULT '',
    confidence REAL,
    effective_from TEXT NOT NULL DEFAULT '',
    effective_to TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    UNIQUE(from_ref, to_ref, relation, evidence_chunk_id)
);

CREATE INDEX IF NOT EXISTS idx_lgedge_from ON legal_graph_edges(from_ref, relation);
CREATE INDEX IF NOT EXISTS idx_lgedge_to ON legal_graph_edges(to_ref, relation);
"""


def ensure_graph_schema(db: Database) -> None:
    """Idempotently create the legal graph tables on the existing SQLite DB."""
    with db.transaction() as conn:
        for stmt in _GRAPH_SCHEMA_SQL.split(";"):
            clean = stmt.strip()
            if clean:
                conn.execute(clean)


# ---------------------------------------------------------------------------
# Reference normalisation and deterministic extraction
# ---------------------------------------------------------------------------

_ACT_ABBREVS = ("BNSS", "BNS", "BSA", "IPC", "CrPC", "CPC", "IEA")

_ACT_LONG_NAMES = {
    "bharatiya nagarik suraksha sanhita": "BNSS",
    "bharatiya nyaya sanhita": "BNS",
    "bharatiya sakshya adhiniyam": "BSA",
    "indian penal code": "IPC",
    "code of criminal procedure": "CrPC",
    "code of civil procedure": "CPC",
    "indian evidence act": "IEA",
}


def _collapse(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _canonical_ref(ref: str) -> str:
    """Normalise whitespace/case of well-known reference shapes.

    Unknown refs (e.g. study chapter ids) are only whitespace-collapsed so
    caller-chosen identifiers are preserved exactly.
    """
    text = _collapse(ref)
    m = re.fullmatch(r"(\d{4})\s+INSC\s+(\d+)", text, re.I)
    if m:
        return f"{m.group(1)} INSC {m.group(2)}"
    m = re.fullmatch(r"AIR\s+(\d{4})\s+SC\s+(\d+)", text, re.I)
    if m:
        return f"AIR {m.group(1)} SC {m.group(2)}"
    m = re.fullmatch(r"\((\d{4})\)\s+(\d+)\s+SCC\s+(\d+)", text, re.I)
    if m:
        return f"({m.group(1)}) {m.group(2)} SCC {m.group(3)}"
    m = re.fullmatch(
        r"(BNSS|BNS|BSA|IPC|CrPC|CPC|IEA)\s+(?:s\.?|section|sec\.?)\s*(\d+[A-Za-z]?(?:\s*\([0-9a-z]+\))?)",
        text,
        re.I,
    )
    if m:
        act = next(a for a in _ACT_ABBREVS if a.lower() == m.group(1).lower())
        return f"{act} s.{_collapse(m.group(2)).replace(' ', '')}"
    m = re.fullmatch(r"(?:constitution\s+)?(?:art\.?|article)\s*(\d+[A-Za-z]?)", text, re.I)
    if m and ("constitution" in text.lower() or text.lower().startswith(("art", "article"))):
        return f"Constitution Art.{m.group(1).upper()}"
    m = re.fullmatch(r"(?:CPC\s+)?order\s+([IVXLC]+|\d+)\s+rule\s+(\d+[A-Za-z]?)", text, re.I)
    if m:
        return f"CPC Order {m.group(1).upper()} Rule {m.group(2).upper()}"
    return text


_ABBREV_DOT_RE = re.compile(r"\b(s|Sec|Art|No|v|vs|Dr|Mr|Mrs|Hon'ble)\.", re.I)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'“(])|\n+")


def _sentences(text: str) -> List[str]:
    """Split into sentences without breaking on s./Art./v. abbreviations."""
    protected = _ABBREV_DOT_RE.sub(lambda m: m.group(1) + "\x00", text or "")
    parts = _SENTENCE_SPLIT_RE.split(protected)
    return [_collapse(p.replace("\x00", ".")) for p in parts if p and p.strip()]


def _sentence_for_span(text: str, start: int, end: int) -> str:
    needle = _collapse(text[start:end])
    for sentence in _sentences(text):
        if needle and needle.lower() in sentence.lower():
            return sentence
    return needle


# Extraction patterns, most specific first.  Each entry:
# (kind, node_type, regex, ref-builder(match) -> canonical ref)
def _section_ref(act: str, num: str) -> str:
    act_norm = _ACT_LONG_NAMES.get(_collapse(act).lower())
    if act_norm is None:
        act_norm = next((a for a in _ACT_ABBREVS if a.lower() == act.lower()), _collapse(act))
    return f"{act_norm} s.{_collapse(num).replace(' ', '')}"


_ACT_ALT = r"(?:BNSS|BNS|BSA|IPC|CrPC|CPC|IEA)"
_ACT_LONG_ALT = (
    r"(?:Bharatiya Nagarik Suraksha Sanhita|Bharatiya Nyaya Sanhita|"
    r"Bharatiya Sakshya Adhiniyam|Indian Penal Code|Code of Criminal Procedure|"
    r"Code of Civil Procedure|Indian Evidence Act)"
)
_SEC_NUM = r"(\d+[A-Za-z]?(?:\s*\([0-9a-z]+\))?)"

_EXTRACTION_PATTERNS: List[Tuple[str, str, "re.Pattern[str]", Any]] = [
    # Judgment citations -------------------------------------------------
    (
        "citation",
        "judgment",
        re.compile(r"\b(\d{4})\s+INSC\s+(\d+)\b", re.I),
        lambda m: f"{m.group(1)} INSC {m.group(2)}",
    ),
    (
        "citation",
        "judgment",
        re.compile(r"\bAIR\s+(\d{4})\s+SC\s+(\d+)\b", re.I),
        lambda m: f"AIR {m.group(1)} SC {m.group(2)}",
    ),
    (
        "citation",
        "judgment",
        re.compile(r"\((\d{4})\)\s+(\d+)\s+SCC\s+(\d+)\b", re.I),
        lambda m: f"({m.group(1)}) {m.group(2)} SCC {m.group(3)}",
    ),
    # Order / Rule (CPC) ---------------------------------------------------
    (
        "order_rule",
        "rule",
        re.compile(
            r"\bOrder\s+([IVXLC]+|\d+)\s+Rule\s+(\d+[A-Za-z]?)\b(?:\s+(?:of\s+(?:the\s+)?)?CPC\b)?",
            re.I,
        ),
        lambda m: f"CPC Order {m.group(1).upper()} Rule {m.group(2).upper()}",
    ),
    (
        "order",
        "order",
        re.compile(r"\bOrder\s+([IVXLC]+|\d+)\s+(?:of\s+(?:the\s+)?)?CPC\b", re.I),
        lambda m: f"CPC Order {m.group(1).upper()}",
    ),
    # Sections with a named Act -------------------------------------------
    (
        "section",
        "section",
        re.compile(
            r"\b(?:Section|Sec\.?|s\.)\s*" + _SEC_NUM + r"\s+(?:of\s+(?:the\s+)?)?(" + _ACT_ALT + r")\b",
            re.I,
        ),
        lambda m: _section_ref(m.group(2), m.group(1)),
    ),
    (
        "section",
        "section",
        re.compile(
            r"\b(" + _ACT_ALT + r")\s+(?:Section|Sec\.?|s\.)\s*" + _SEC_NUM,
            re.I,
        ),
        lambda m: _section_ref(m.group(1), m.group(2)),
    ),
    (
        "section",
        "section",
        re.compile(
            r"\b(?:Section|Sec\.?|s\.)\s*" + _SEC_NUM + r"\s+of\s+(?:the\s+)?(" + _ACT_LONG_ALT + r")\b",
            re.I,
        ),
        lambda m: _section_ref(m.group(2), m.group(1)),
    ),
    (
        "section",
        "section",
        re.compile(
            r"\b(?:Section|Sec\.?|s\.)\s*" + _SEC_NUM
            + r"\s+of\s+(?:the\s+)?([A-Z][A-Za-z&'()\- ]*?\sAct)(?:,?\s*\d{4})?\b",
        ),
        lambda m: _section_ref(m.group(2), m.group(1)),
    ),
    # Constitution articles ------------------------------------------------
    (
        "article",
        "section",
        re.compile(r"\b(?:Article|Art\.)\s*(\d+[A-Za-z]?)\b(?:\s+of\s+(?:the\s+)?Constitution\b)?", re.I),
        lambda m: f"Constitution Art.{m.group(1).upper()}",
    ),
    # Amendment Acts ---------------------------------------------------------
    (
        "amendment",
        "amendment",
        # Title-case words only (plus of/the/and/for connectors), so the
        # pattern cannot swallow the preceding sentence.
        re.compile(
            r"\bamended\s+by\s+(?:the\s+)?"
            r"((?:(?:[A-Z][A-Za-z&'()\-]*|of|the|and|for)\s+){0,10}?Act,?\s*\d{4})\b"
        ),
        lambda m: _collapse(m.group(1)),
    ),
    (
        "amendment",
        "amendment",
        re.compile(
            r"\b((?:(?:[A-Z][A-Za-z&'()\-]*|of|the|and|for)\s+){0,10}?"
            r"(?:\(Amendment\)|Amendment)\s+Act,?\s*\d{4})\b"
        ),
        lambda m: _collapse(m.group(1)),
    ),
    # Courts (longest names first; overlap suppression drops sub-matches) ---
    (
        "court",
        "court",
        re.compile(r"\bPunjab\s+and\s+Haryana\s+High\s+Court\b", re.I),
        lambda m: "Punjab and Haryana High Court",
    ),
    (
        "court",
        "court",
        re.compile(r"\bSupreme\s+Court\s+of\s+India\b", re.I),
        lambda m: "Supreme Court of India",
    ),
    (
        "court",
        "court",
        re.compile(r"\bSupreme\s+Court\b", re.I),
        lambda m: "Supreme Court of India",
    ),
    (
        "court",
        "court",
        re.compile(r"\bHigh\s+Court\b", re.I),
        lambda m: "High Court",
    ),
    # Bare section (no Act named) -- least specific, last ------------------
    (
        "section",
        "section",
        re.compile(r"\b(?:Section|Sec\.?)\s*" + _SEC_NUM, re.I),
        lambda m: f"Section {_collapse(m.group(1)).replace(' ', '')}",
    ),
]


def extract_references(text: str) -> List[Dict[str, Any]]:
    """Deterministically extract legal references from ``text``.

    Returns a list of ``{ref, node_type, kind, span, evidence_text}`` dicts
    in document order.  ``ref`` is the canonical form (e.g. ``2024 INSC 123``,
    ``BNSS s.173``, ``CPC Order VII Rule 11``, ``Constitution Art.21``);
    ``span`` is a ``(start, end)`` character offset pair into ``text`` and
    ``evidence_text`` is the containing sentence.  Overlapping matches keep
    the most specific (earliest-listed, then longest) pattern, so
    "Punjab and Haryana High Court" does not also yield "High Court".
    """
    source = text or ""
    candidates: List[Dict[str, Any]] = []
    for priority, (kind, node_type, pattern, build) in enumerate(_EXTRACTION_PATTERNS):
        for match in pattern.finditer(source):
            candidates.append(
                {
                    "ref": _canonical_ref(build(match)),
                    "node_type": node_type,
                    "kind": kind,
                    "span": (match.start(), match.end()),
                    "_priority": priority,
                }
            )
    # Most specific first, longest span first; drop anything overlapping an
    # already-accepted match.
    candidates.sort(key=lambda c: (c["_priority"], -(c["span"][1] - c["span"][0]), c["span"][0]))
    accepted: List[Dict[str, Any]] = []
    for cand in candidates:
        start, end = cand["span"]
        if any(start < a["span"][1] and a["span"][0] < end for a in accepted):
            continue
        accepted.append(cand)
    accepted.sort(key=lambda c: c["span"][0])
    for cand in accepted:
        start, end = cand["span"]
        cand["evidence_text"] = _sentence_for_span(source, start, end)
        del cand["_priority"]
    return accepted


# ---------------------------------------------------------------------------
# Treatment classification: explicit judicial voice only
# ---------------------------------------------------------------------------

# Ordered by precedence when several phrases share a sentence.  Note the
# deliberate absence of bare third-person verbs ("overrules", "distinguishes",
# "follows", "affirms"): commentary asserting treatment is not evidence of it.
_TREATMENT_PHRASES: Tuple[Tuple[str, "re.Pattern[str]"], ...] = (
    (
        "overrules",
        re.compile(
            r"\b(?:is|are|stands|stood)\s+(?:hereby\s+)?overruled\b"
            r"|\bwe\s+(?:hereby\s+|respectfully\s+)?overrule\b"
            r"|\bhereby\s+overrule[sd]?\b",
            re.I,
        ),
    ),
    (
        "repeals",
        re.compile(
            r"\b(?:is|are|stands|stood)\s+(?:hereby\s+)?repealed\b"
            r"|\bhereby\s+repeal(?:s|ed)?\b",
            re.I,
        ),
    ),
    (
        "supersedes",
        re.compile(r"\b(?:is|are|stands|stood)\s+(?:hereby\s+)?superseded\b", re.I),
    ),
    (
        "amends",
        re.compile(r"\b(?:is|are|stands|stood)\s+(?:hereby\s+)?amended\b", re.I),
    ),
    (
        "distinguishes",
        re.compile(
            r"\b(?:is|are|stands|stood)\s+(?:hereby\s+)?distinguished\b"
            r"|\bwe\s+(?:hereby\s+|respectfully\s+)?distinguish\b",
            re.I,
        ),
    ),
    (
        "follows",
        re.compile(
            r"\bwe\s+(?:hereby\s+|respectfully\s+)?follow\b"
            r"|\b(?:is|are|stands|stood)\s+(?:hereby\s+)?followed\b",
            re.I,
        ),
    ),
    (
        "affirms",
        re.compile(
            r"\b(?:is|are|stands|stood)\s+(?:hereby\s+)?affirmed\b"
            r"|\bwe\s+(?:hereby\s+|respectfully\s+)?affirm\b",
            re.I,
        ),
    ),
)


def classify_treatment(text: str, citation_ref: str) -> Tuple[str, str, str]:
    """Classify how ``text`` treats ``citation_ref``.

    Returns ``(relation, classification, evidence_sentence)``.  A treatment
    relation is ``verified`` only when an explicit judicial-voice phrase
    (e.g. "is overruled", "we distinguish", "is affirmed") occurs in the same
    sentence as the citation.  Otherwise -- including bare third-person
    claims such as "X overrules Y" -- returns ``("cites", "unverified", "")``.
    Treatment is never inferred from citation existence alone.
    """
    ref = _canonical_ref(citation_ref)
    if not ref or not (text or "").strip():
        return ("cites", "unverified", "")
    ref_re = re.compile(r"\b" + r"\s+".join(re.escape(p) for p in ref.split(" ")) + r"\b", re.I)
    for sentence in _sentences(text):
        if not ref_re.search(sentence):
            continue
        for relation, phrase_re in _TREATMENT_PHRASES:
            if phrase_re.search(sentence):
                return (relation, "verified", sentence)
    return ("cites", "unverified", "")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _validate_date(value: str, field: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"{field} must be an ISO date (YYYY-MM-DD) or empty, got {value!r}.")
    return value


def _within_window(effective_from: str, effective_to: str, as_of: Optional[str]) -> bool:
    """Temporal filter: empty bound = open.  No as_of = no filtering."""
    if not as_of:
        return True
    if effective_from and as_of < effective_from:
        return False
    if effective_to and as_of > effective_to:
        return False
    return True


def _public_edge(row: Dict[str, Any], *, created: Optional[bool] = None) -> Dict[str, Any]:
    edge = dict(row)
    edge["publication_allowed"] = False
    if created is not None:
        edge["created"] = created
    return edge


# ---------------------------------------------------------------------------
# LegalGraph
# ---------------------------------------------------------------------------


class LegalGraph:
    """Node/edge legal reference graph over the shared SQLite database.

    ``rag`` is optional; when given, legacy-mirrorable edges are written via
    ``rag.record_citation_edge`` so existing citator reads keep working.
    """

    def __init__(self, db: Database, rag: Any = None) -> None:
        self.db = db
        self.rag = rag
        ensure_graph_schema(db)

    # -- nodes ------------------------------------------------------------

    def upsert_node(
        self,
        ref: str,
        node_type: str = "unknown",
        *,
        label: str = "",
        jurisdiction: str = "",
        effective_from: str = "",
        effective_to: str = "",
        meta: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Insert or enrich a node; returns the canonical ref.

        Existing non-empty fields are preserved when the new value is empty
        (or ``unknown`` for the type), so a later bare mention never erases
        richer earlier data.
        """
        if node_type not in NODE_TYPES:
            raise ValueError(f"Unknown node_type {node_type!r}.")
        canonical = _canonical_ref(ref)
        if not canonical:
            raise ValueError("Node ref must be non-empty.")
        effective_from = _validate_date(effective_from, "effective_from")
        effective_to = _validate_date(effective_to, "effective_to")
        now = utc_now_iso()
        existing = self.db.query_one("SELECT * FROM legal_graph_nodes WHERE id = ?", (canonical,))
        if existing is None:
            self.db.execute(
                "INSERT INTO legal_graph_nodes "
                "(id, node_type, label, jurisdiction, effective_from, effective_to, meta_json, created_at, updated_at) "
                "VALUES (?,?,?,?,?,?,?,?,?)",
                (
                    canonical,
                    node_type,
                    label or canonical,
                    jurisdiction,
                    effective_from,
                    effective_to,
                    json.dumps(meta or {}, ensure_ascii=False, sort_keys=True),
                    now,
                    now,
                ),
            )
            return canonical
        merged_meta = {}
        try:
            merged_meta = json.loads(existing.get("meta_json") or "{}")
        except (TypeError, ValueError):
            merged_meta = {}
        if meta:
            merged_meta.update(meta)
        self.db.execute(
            "UPDATE legal_graph_nodes SET node_type = ?, label = ?, jurisdiction = ?, "
            "effective_from = ?, effective_to = ?, meta_json = ?, updated_at = ? WHERE id = ?",
            (
                node_type if node_type != "unknown" else existing["node_type"],
                label or existing["label"] or canonical,
                jurisdiction or existing["jurisdiction"],
                effective_from or existing["effective_from"],
                effective_to or existing["effective_to"],
                json.dumps(merged_meta, ensure_ascii=False, sort_keys=True),
                now,
                canonical,
            ),
        )
        return canonical

    def get_node(self, ref: str) -> Optional[Dict[str, Any]]:
        row = self.db.query_one(
            "SELECT * FROM legal_graph_nodes WHERE id = ?", (_canonical_ref(ref),)
        )
        if row is None:
            return None
        node = dict(row)
        try:
            node["meta"] = json.loads(node.get("meta_json") or "{}")
        except (TypeError, ValueError):
            node["meta"] = {}
        node["publication_allowed"] = False
        return node

    # -- edges ------------------------------------------------------------

    def add_edge(
        self,
        from_ref: str,
        to_ref: str,
        relation: str,
        *,
        classification: str = "unverified",
        evidence_chunk_id: str = "",
        evidence_text: str = "",
        provenance: str = "",
        extractor: str = "",
        confidence: Optional[float] = None,
        effective_from: str = "",
        effective_to: str = "",
        from_type: str = "unknown",
        to_type: str = "unknown",
        mirror: bool = True,
    ) -> Dict[str, Any]:
        """Add (idempotently) a graph edge and return it as a dict.

        A ``verified`` treatment edge (overrules/distinguishes/follows/
        affirms/repeals) without non-empty ``evidence_text`` raises
        ``ValueError`` -- the explicit API never silently downgrades.
        Re-adding the same (from, to, relation, evidence_chunk_id) returns
        the existing edge, upgrading it if the new call carries verified
        evidence the stored row lacked.

        Mirroring into legacy ``citation_edges``: ``cites`` and
        ``applies_to_chapter`` always mirror; treatment relations mirror
        only when ``verified``, because the legacy table has no
        classification column and an unverified treatment row there would
        be read as established treatment.
        """
        if relation not in GRAPH_RELATIONS:
            raise ValueError(f"Unknown relation {relation!r}.")
        if classification not in CLASSIFICATIONS:
            raise ValueError(f"Unknown classification {classification!r}.")
        if (
            classification == "verified"
            and relation in VERIFIED_TREATMENT_RELATIONS
            and not (evidence_text or "").strip()
        ):
            raise ValueError(
                f"Verified '{relation}' edge requires explicit evidence_text; "
                "treatment is never inferred from citation existence alone."
            )
        if confidence is not None and not (0.0 <= float(confidence) <= 1.0):
            raise ValueError("confidence must be between 0 and 1.")
        effective_from = _validate_date(effective_from, "effective_from")
        effective_to = _validate_date(effective_to, "effective_to")
        src = self.upsert_node(from_ref, from_type)
        dst = self.upsert_node(to_ref, to_type)

        existing = self.db.query_one(
            "SELECT * FROM legal_graph_edges "
            "WHERE from_ref = ? AND to_ref = ? AND relation = ? AND evidence_chunk_id = ?",
            (src, dst, relation, evidence_chunk_id or ""),
        )
        created = existing is None
        if created:
            edge_id = new_id("lgedge")
            self.db.execute(
                "INSERT INTO legal_graph_edges "
                "(id, from_ref, to_ref, relation, classification, evidence_chunk_id, evidence_text, "
                "provenance, extractor, confidence, effective_from, effective_to, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    edge_id,
                    src,
                    dst,
                    relation,
                    classification,
                    evidence_chunk_id or "",
                    (evidence_text or "")[:2000],
                    provenance or "",
                    extractor or "",
                    None if confidence is None else float(confidence),
                    effective_from,
                    effective_to,
                    utc_now_iso(),
                ),
            )
            row = self.db.query_one("SELECT * FROM legal_graph_edges WHERE id = ?", (edge_id,))
        else:
            row = existing
            if classification == "verified" and row["classification"] != "verified":
                self.db.execute(
                    "UPDATE legal_graph_edges SET classification = 'verified', evidence_text = ?, "
                    "provenance = ?, extractor = ?, confidence = ? WHERE id = ?",
                    (
                        (evidence_text or row["evidence_text"] or "")[:2000],
                        provenance or row["provenance"],
                        extractor or row["extractor"],
                        None if confidence is None else float(confidence),
                        row["id"],
                    ),
                )
                row = self.db.query_one(
                    "SELECT * FROM legal_graph_edges WHERE id = ?", (row["id"],)
                )

        if mirror:
            self._mirror_edge(row)
        return _public_edge(row, created=created)

    def _mirror_edge(self, row: Dict[str, Any]) -> None:
        relation = row["relation"]
        if relation not in LEGAL_RELATIONS:
            return
        if relation in TREATMENT_RELATIONS and row["classification"] != "verified":
            return  # legacy table cannot represent "unverified treatment"
        ensure_legal_engine_schema(self.db)
        present = self.db.query_one(
            "SELECT id FROM citation_edges "
            "WHERE from_ref = ? AND to_ref = ? AND relation = ? AND evidence_chunk_id = ?",
            (row["from_ref"], row["to_ref"], relation, row["evidence_chunk_id"] or ""),
        )
        if present is not None:
            return
        notes = _collapse(f"legal_graph provenance={row['provenance']} extractor={row['extractor']}")
        verified_by = "legal_graph:verified" if row["classification"] == "verified" else ""
        if self.rag is not None:
            self.rag.record_citation_edge(
                row["from_ref"],
                row["to_ref"],
                relation,
                evidence_chunk_id=row["evidence_chunk_id"] or "",
                notes=notes,
                verified_by=verified_by,
            )
        else:
            self.db.execute(
                "INSERT INTO citation_edges "
                "(id, from_ref, to_ref, relation, evidence_chunk_id, notes, verified_by, created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (
                    new_id("cedge"),
                    row["from_ref"],
                    row["to_ref"],
                    relation,
                    row["evidence_chunk_id"] or "",
                    notes[:400],
                    verified_by[:80],
                    utc_now_iso(),
                ),
            )

    # -- ingestion ----------------------------------------------------------

    def ingest_chunk_text(
        self,
        from_ref: str,
        from_type: str,
        text: str,
        *,
        evidence_chunk_id: str = "",
        provenance: str = "unspecified",
        effective_from: str = "",
    ) -> List[Dict[str, Any]]:
        """Extract references from ``text`` and record edges from ``from_ref``.

        Judgment citations get their relation from :func:`classify_treatment`
        (verified treatment only on an explicit judicial-voice phrase in the
        citation's sentence; otherwise ``cites``/``unverified``).  Statutory,
        court, article, order/rule and amendment references are recorded as
        ``references``/``unverified`` -- extraction alone verifies nothing
        about legal effect.  Section/article/order nodes also get a
        deterministic structural ``part_of`` edge to their parent Act
        (e.g. ``BNSS s.173`` part_of ``BNSS``).  Self-references are skipped.
        Returns only the edges newly created by this call.
        """
        src = self.upsert_node(from_ref, from_type)
        created: List[Dict[str, Any]] = []
        seen: set = set()
        for ref_info in extract_references(text):
            dst = ref_info["ref"]
            if dst == src:
                continue
            if ref_info["node_type"] == "judgment":
                relation, classification, sentence = classify_treatment(text, dst)
                if classification == "verified" and not sentence.strip():
                    # Downgrade in extraction rather than raising.
                    relation, classification = "cites", "unverified"
                evidence_text = sentence or ref_info["evidence_text"]
                confidence = 0.9 if classification == "verified" else 0.6
            else:
                relation, classification = "references", "unverified"
                evidence_text = ref_info["evidence_text"]
                confidence = 0.7
            key = (dst, relation)
            if key not in seen:
                seen.add(key)
                edge = self.add_edge(
                    src,
                    dst,
                    relation,
                    classification=classification,
                    evidence_chunk_id=evidence_chunk_id,
                    evidence_text=evidence_text,
                    provenance=provenance,
                    extractor="legal_graph.regex_v1",
                    confidence=confidence,
                    effective_from=effective_from,
                    from_type=from_type,
                    to_type=ref_info["node_type"],
                )
                if edge.get("created"):
                    created.append(edge)
            parent = self._parent_act(dst, ref_info)
            if parent and parent != src:
                self.upsert_node(parent, "statute")
                edge = self.add_edge(
                    dst,
                    parent,
                    "part_of",
                    classification="unverified",
                    evidence_chunk_id=evidence_chunk_id,
                    evidence_text=ref_info["evidence_text"],
                    provenance=provenance,
                    extractor="legal_graph.regex_v1",
                    confidence=0.95,
                    effective_from=effective_from,
                    from_type=ref_info["node_type"],
                    to_type="statute",
                )
                if edge.get("created"):
                    created.append(edge)
        return created

    @staticmethod
    def _parent_act(ref: str, ref_info: Dict[str, Any]) -> str:
        m = re.match(r"^(BNSS|BNS|BSA|IPC|CrPC|CPC|IEA)\s+(?:s\.|Order\b)", ref)
        if m:
            return m.group(1)
        if ref.startswith("Constitution Art."):
            return "Constitution"
        return ""

    # -- traversal ----------------------------------------------------------

    def _edges_touching(
        self,
        ref: str,
        *,
        direction: str,
        relations: Optional[Sequence[str]],
        as_of_date: Optional[str],
        verified_only: bool,
    ) -> List[Dict[str, Any]]:
        clauses: List[str] = []
        params: List[Any] = []
        if direction == "out":
            clauses.append("from_ref = ?")
            params.append(ref)
        elif direction == "in":
            clauses.append("to_ref = ?")
            params.append(ref)
        else:  # both
            clauses.append("(from_ref = ? OR to_ref = ?)")
            params.extend([ref, ref])
        if relations:
            placeholders = ",".join("?" for _ in relations)
            clauses.append(f"relation IN ({placeholders})")
            params.extend(relations)
        if verified_only:
            clauses.append("classification = 'verified'")
        rows = self.db.query_all(
            f"SELECT * FROM legal_graph_edges WHERE {' AND '.join(clauses)} "
            "ORDER BY relation, from_ref, to_ref",
            tuple(params),
        )
        return [
            r for r in rows if _within_window(r["effective_from"], r["effective_to"], as_of_date)
        ]

    def traverse(
        self,
        start_ref: str,
        *,
        max_depth: int = 2,
        max_nodes: int = 100,
        relations: Optional[Sequence[str]] = None,
        direction: str = "out",
        as_of_date: Optional[str] = None,
        verified_only: bool = False,
    ) -> Dict[str, Any]:
        """Bounded, cycle-safe BFS from ``start_ref``.

        ``max_depth`` is hard-capped at 4; ``max_nodes`` caps the visited
        set (``truncated`` is True when the cap stops discovery).  Edges are
        temporally filtered when ``as_of_date`` is given (empty effective
        bound = open).  ``cycles_detected`` counts edges that lead back to
        an already-visited node other than the tree parent.  Returns
        ``{nodes: [{ref, depth, path}], edges, truncated, cycles_detected,
        publication_allowed}``.
        """
        if direction not in ("out", "in", "both"):
            raise ValueError(f"Unknown direction {direction!r}.")
        if relations:
            unknown = [r for r in relations if r not in GRAPH_RELATIONS]
            if unknown:
                raise ValueError(f"Unknown relations {unknown!r}.")
        if as_of_date:
            _validate_date(as_of_date, "as_of_date")
        depth_cap = max(0, min(int(max_depth), _MAX_TRAVERSAL_DEPTH))
        node_cap = max(1, int(max_nodes))
        start = _canonical_ref(start_ref)

        visited: Dict[str, Dict[str, Any]] = {
            start: {"ref": start, "depth": 0, "path": [start]}
        }
        tree_edge_ids: set = set()
        queue: deque = deque([start])
        edges: List[Dict[str, Any]] = []
        seen_edge_ids: set = set()
        truncated = False
        cycles = 0

        while queue:
            current = queue.popleft()
            depth = visited[current]["depth"]
            if depth >= depth_cap:
                continue
            for row in self._edges_touching(
                current,
                direction=direction,
                relations=relations,
                as_of_date=as_of_date,
                verified_only=verified_only,
            ):
                if direction == "out":
                    neighbour = row["to_ref"]
                elif direction == "in":
                    neighbour = row["from_ref"]
                else:
                    neighbour = row["to_ref"] if row["from_ref"] == current else row["from_ref"]
                if row["id"] not in seen_edge_ids:
                    seen_edge_ids.add(row["id"])
                    edges.append(_public_edge(row))
                if neighbour == current:
                    cycles += 1  # self-loop
                    continue
                if neighbour in visited:
                    # A non-tree edge back to a visited node closes a cycle
                    # (the tree edge itself, re-seen in "both" direction,
                    # does not).
                    if row["id"] not in tree_edge_ids:
                        cycles += 1
                    continue
                if len(visited) >= node_cap:
                    truncated = True
                    continue
                visited[neighbour] = {
                    "ref": neighbour,
                    "depth": depth + 1,
                    "path": visited[current]["path"] + [neighbour],
                }
                tree_edge_ids.add(row["id"])
                queue.append(neighbour)

        return {
            "start_ref": start,
            "nodes": list(visited.values()),
            "edges": edges,
            "truncated": truncated,
            "cycles_detected": cycles,
            "publication_allowed": False,
        }

    # -- subsequent treatment ------------------------------------------------

    def subsequent_treatment(
        self,
        ref: str,
        *,
        max_depth: int = 3,
        as_of_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Multi-hop subsequent treatment of ``ref``.

        Status is determined ONLY by direct verified treatment edges pointing
        to ``ref``, with precedence overruled > repealed > superseded >
        amended > distinguished > followed (follows/affirms) >
        unknown_incomplete.  Unverified treatment edges are returned
        separately and never determine status; no verified evidence means
        ``unknown_incomplete``, never an assumption of good law.

        ``chains`` follows verified treatment backwards (if B overrules
        ``ref`` and C overrules B, the chain ``[ref, B, C]`` is reported),
        bounded by ``max_depth`` (hard cap 4) and cycle-safe.
        """
        if as_of_date:
            _validate_date(as_of_date, "as_of_date")
        depth_cap = max(1, min(int(max_depth), _MAX_TRAVERSAL_DEPTH))
        canonical = _canonical_ref(ref)

        def treatment_in_edges(target: str) -> List[Dict[str, Any]]:
            return self._edges_touching(
                target,
                direction="in",
                relations=TREATMENT_RELATIONS,
                as_of_date=as_of_date,
                verified_only=False,
            )

        direct = treatment_in_edges(canonical)
        verified = [e for e in direct if e["classification"] == "verified"]
        unverified = [e for e in direct if e["classification"] != "verified"]

        precedence = (
            ("overrules", "overruled"),
            ("repeals", "repealed"),
            ("supersedes", "superseded"),
            ("amends", "amended"),
            ("distinguishes", "distinguished"),
            ("follows", "followed"),
            ("affirms", "followed"),
        )
        verified_relations = {e["relation"] for e in verified}
        status = "unknown_incomplete"
        for relation, label in precedence:
            if relation in verified_relations:
                status = label
                break

        chains: List[List[str]] = []

        def walk(path: List[str]) -> None:
            if len(path) - 1 >= depth_cap:
                if len(path) > 1:
                    chains.append(path)
                return
            extended = False
            for edge in treatment_in_edges(path[-1]):
                if edge["classification"] != "verified":
                    continue
                nxt = edge["from_ref"]
                if nxt in path:
                    continue  # cycle-safe
                extended = True
                walk(path + [nxt])
            if not extended and len(path) > 1:
                chains.append(path)

        walk([canonical])
        # De-duplicate while preserving order.
        unique_chains: List[List[str]] = []
        for chain in chains:
            if chain not in unique_chains:
                unique_chains.append(chain)

        return {
            "ref": canonical,
            "status": status,
            "verified_edges": [_public_edge(e) for e in verified],
            "unverified_edges": [_public_edge(e) for e in unverified],
            "edges": [_public_edge(e) for e in verified],
            "chains": unique_chains,
            "note": (
                "Status rests only on verified treatment edges with explicit "
                "evidence; unverified edges never determine status."
            ),
            "publication_allowed": False,
        }

    # -- impacted study chapters ----------------------------------------------

    def impacted_chapters(self, ref: str, max_depth: int = 3) -> List[str]:
        """Study chapters impacted by ``ref``, sorted.

        Semantics: chapter links are stored as ``chapter --applies_to_chapter-->
        target``.  A chapter is impacted when it applies to ``ref`` itself,
        or to any node reachable from ``ref`` by forward
        treatment/reference/part_of edges (e.g. a judgment that references
        ``BNSS s.173`` impacts chapters applying to that section; an
        authority that overrules/amends another impacts chapters applying to
        the treated authority), or -- when ``ref`` is a parent Act -- to any
        of its sections (reverse ``part_of``).  Bounded BFS, cycle-safe.
        """
        depth_cap = max(0, min(int(max_depth), _MAX_TRAVERSAL_DEPTH))
        start = _canonical_ref(ref)
        forward_relations = TREATMENT_RELATIONS + ("cites", "references", "part_of")
        visited: Dict[str, int] = {start: 0}
        queue: deque = deque([start])
        chapters: set = set()

        while queue:
            current = queue.popleft()
            depth = visited[current]
            for row in self._edges_touching(
                current,
                direction="in",
                relations=("applies_to_chapter",),
                as_of_date=None,
                verified_only=False,
            ):
                chapter_ref = row["from_ref"]
                node = self.get_node(chapter_ref)
                if node is None or node["node_type"] in ("study_chapter", "unknown"):
                    chapters.add(chapter_ref)
            if depth >= depth_cap:
                continue
            neighbours = [
                r["to_ref"]
                for r in self._edges_touching(
                    current,
                    direction="out",
                    relations=forward_relations,
                    as_of_date=None,
                    verified_only=False,
                )
            ]
            neighbours += [
                r["from_ref"]
                for r in self._edges_touching(
                    current,
                    direction="in",
                    relations=("part_of",),
                    as_of_date=None,
                    verified_only=False,
                )
            ]
            for neighbour in neighbours:
                if neighbour not in visited:
                    visited[neighbour] = depth + 1
                    queue.append(neighbour)
        return sorted(chapters)

    # -- temporal validity ------------------------------------------------------

    def temporal_validity(self, ref: str, as_of_date: str) -> Dict[str, Any]:
        """Check a node's effective window at ``as_of_date``.

        ``valid`` is True/False only when the node carries an effective
        window; a missing node or an open (unrecorded) window yields
        ``valid=None`` (unknown) rather than an assumption.
        """
        _validate_date(as_of_date, "as_of_date")
        if not (as_of_date or "").strip():
            raise ValueError("as_of_date is required.")
        canonical = _canonical_ref(ref)
        node = self.get_node(canonical)
        base = {
            "ref": canonical,
            "as_of_date": as_of_date,
            "publication_allowed": False,
        }
        if node is None:
            return {**base, "valid": None, "effective_from": "", "effective_to": "",
                    "reason": "node_not_found"}
        eff_from, eff_to = node["effective_from"], node["effective_to"]
        if not eff_from and not eff_to:
            return {**base, "valid": None, "effective_from": eff_from,
                    "effective_to": eff_to, "reason": "no_effective_window_recorded"}
        valid = _within_window(eff_from, eff_to, as_of_date)
        return {**base, "valid": valid, "effective_from": eff_from,
                "effective_to": eff_to, "reason": "within_window" if valid else "outside_window"}

    # -- graph-augmented search ---------------------------------------------------

    def graph_augmented_search(
        self,
        query: str,
        *,
        limit: int = 8,
        graph_boost: float = 0.15,
        max_depth: int = 2,
    ) -> List[Dict[str, Any]]:
        """Graph-boosted hybrid search using this graph's bound ``rag``."""
        if self.rag is None:
            raise ValueError("LegalGraph has no rag bound; pass rag=... or use the module function.")
        return graph_augmented_search(
            self.rag, query, limit=limit, graph_boost=graph_boost,
            max_depth=max_depth, graph=self,
        )


# ---------------------------------------------------------------------------
# Graph-augmented search
# ---------------------------------------------------------------------------


def _ref_matches_chunk(ref: str, haystack: str) -> bool:
    """True only on an actual textual match of ``ref`` in the chunk fields."""
    hay = _collapse(haystack).lower()
    if _collapse(ref).lower() in hay:
        return True
    m = re.fullmatch(r"(BNSS|BNS|BSA|IPC|CrPC|CPC|IEA) s\.(\d+[A-Za-z]?(?:\([0-9a-z]+\))?)", ref)
    if m:
        act, num = m.group(1).lower(), re.escape(m.group(2).lower())
        return bool(
            re.search(rf"\b{act}\b", hay)
            and re.search(rf"\b(?:section|sec\.?|s\.)\s*{num}\b|\bs\.{num}\b", hay)
        )
    m = re.fullmatch(r"Constitution Art\.(\d+[A-Za-z]?)", ref)
    if m:
        return bool(re.search(rf"\b(?:article|art\.)\s*{re.escape(m.group(1).lower())}\b", hay))
    m = re.fullmatch(r"CPC Order ([IVXLC]+|\d+) Rule (\d+[A-Za-z]?)", ref)
    if m:
        return bool(
            re.search(
                rf"\border\s+{re.escape(m.group(1).lower())}\s+rule\s+{re.escape(m.group(2).lower())}\b",
                hay,
            )
        )
    return False


def graph_augmented_search(
    rag: Any,
    query: str,
    *,
    limit: int = 8,
    graph_boost: float = 0.15,
    max_depth: int = 2,
    graph: Optional[LegalGraph] = None,
) -> List[Dict[str, Any]]:
    """Run ``rag.search`` and boost chunks linked to query references.

    References are extracted from the query, traversed (both directions,
    depth-capped), and each candidate chunk whose citation / section_ref /
    title / text actually contains a reached ref receives a depth-decayed
    boost (``graph_boost * 0.5**depth`` per matched ref, total capped at
    ``2 * graph_boost``).  No match in the chunk fields means no boost --
    nothing is fabricated.  Results are annotated with ``graph_boost``,
    ``graph_refs``, ``scores["graph_augmented"]`` and
    ``publication_allowed=False``, then re-sorted and truncated to ``limit``.
    A wider candidate pool than ``limit`` is fetched so a graph-linked chunk
    can be promoted into the returned window.
    """
    limit = max(1, int(limit))
    graph = graph or LegalGraph(rag.db, rag)
    candidates = rag.search(query, limit=min(50, max(limit, limit * 3)))

    reached: Dict[str, int] = {}
    for ref_info in extract_references(query):
        result = graph.traverse(
            ref_info["ref"], max_depth=max_depth, max_nodes=100, direction="both"
        )
        for node in result["nodes"]:
            ref, depth = node["ref"], node["depth"]
            if ref not in reached or depth < reached[ref]:
                reached[ref] = depth

    annotated: List[Dict[str, Any]] = []
    for item in candidates:
        result = dict(item)
        scores = dict(result.get("scores") or {})
        base = float(scores.get("hybrid", scores.get("total", 0.0)) or 0.0)
        haystack = " ".join(
            str(result.get(field, "") or "")
            for field in ("citation", "section_ref", "title", "text")
        )
        matched: List[str] = []
        boost = 0.0
        for ref, depth in sorted(reached.items(), key=lambda kv: (kv[1], kv[0])):
            if _ref_matches_chunk(ref, haystack):
                matched.append(ref)
                boost += float(graph_boost) * (0.5 ** depth)
        boost = round(min(boost, 2.0 * float(graph_boost)), 4)
        scores["graph_augmented"] = round(base + boost, 4)
        result["scores"] = scores
        result["graph_boost"] = boost
        result["graph_refs"] = matched
        result["publication_allowed"] = False
        annotated.append(result)

    annotated.sort(key=lambda r: -r["scores"]["graph_augmented"])
    return annotated[:limit]
