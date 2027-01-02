"""Sprint 13 Lane B: query intelligence (additive, non-overlapping).

Pure-function, stdlib-only helpers that sit *around* retrieval, never inside
it: query decomposition into deterministic multi-hop subqueries, PA/EN/HI
legal-terminology expansion, Gurmukhi/Devanagari/transliteration
normalization, parent-child chunk expansion, hierarchical statutory
ranking (act > chapter > section > proviso), evidence-sufficiency scoring,
and a bounded corrective-retrieval / abstention decision.

Ownership boundary: Antigravity owns retrieval engineering
(``legal_rag.py``, ``runtime_pipeline.py``, ``fusion.py``, embeddings).
This module only *reuses* ``lexagent.fusion`` RRF and
``lexagent.legal_terminology`` tables; it edits neither and is not wired
into the runtime path.  ``retrieval_sprint05`` is deliberately not
imported (it pulls the benchmark/embedding stack); its search-only
folding and Indic transliteration conventions are mirrored here in
stdlib form so behaviour stays consistent.

Invariants: deterministic (same input -> same output, stable tie-breaks),
no I/O, no network, no model calls, Rs.0.  Normalization is search-only
and must never overwrite raw legal text.  Terminology expansion is a
retrieval aid, never evidence of law.  Nothing here publishes anything:
``publication_allowed`` is always False, Gate 0 stays OPEN, Level A 0.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from lexagent.fusion import fuse_signal_scores, rank_signal
from lexagent.legal_terminology import (
    HI_LEGAL_TERMS,
    PA_LEGAL_TERMS,
    TOPIC_STATUTE_HINTS,
    expand_multilingual_query,
)

__all__ = [
    "SubQuery", "QueryPlan", "ExpansionResult", "HierarchyRef",
    "SufficiencyScore", "CorrectiveDecision",
    "detect_script", "normalize_query", "transliterate_indic",
    "script_variants", "expand_legal_terms", "extract_citations",
    "decompose_query", "plan_query", "fuse_subquery_rankings",
    "build_parent_index", "expand_to_parents", "child_context",
    "parse_hierarchy_ref", "hierarchy_specificity", "rank_hierarchical",
    "score_evidence_sufficiency", "decide_corrective_retrieval",
]

PUBLICATION_ALLOWED = False

# --------------------------------------------------------------- dataclasses


@dataclass(frozen=True)
class SubQuery:
    id: str
    text: str
    kind: str  # original | clause | statute_anchor | proviso | procedure | definition
    hop: int
    depends_on: Tuple[str, ...] = ()
    weight: float = 1.0


@dataclass(frozen=True)
class ExpansionResult:
    original: str
    expanded: str
    script: str
    mapped_terms: Tuple[Dict[str, str], ...] = ()
    statute_hints: Tuple[str, ...] = ()
    added_terms: Tuple[str, ...] = ()


@dataclass(frozen=True)
class QueryPlan:
    original: str
    normalized: str
    script: str
    expansion: ExpansionResult
    subqueries: Tuple[SubQuery, ...]
    citations: Tuple[Dict[str, str], ...] = ()
    publication_allowed: bool = PUBLICATION_ALLOWED

    @property
    def is_multi_hop(self) -> bool:
        return any(s.hop > 0 for s in self.subqueries)


@dataclass(frozen=True)
class HierarchyRef:
    act: str = ""
    chapter: str = ""
    section: str = ""
    subsection: str = ""
    proviso: bool = False

    @property
    def level(self) -> str:
        if self.proviso:
            return "proviso"
        if self.subsection:
            return "subsection"
        if self.section:
            return "section"
        if self.chapter:
            return "chapter"
        if self.act:
            return "act"
        return "none"

    @property
    def specificity(self) -> int:
        return {"none": 0, "act": 1, "chapter": 2, "section": 3,
                "subsection": 4, "proviso": 5}[self.level]


@dataclass(frozen=True)
class SufficiencyScore:
    overall: float
    band: str  # sufficient | partial | insufficient
    coverage: float
    strength: float
    diversity: float
    primary_ratio: float
    per_subquery: Tuple[Dict[str, Any], ...] = ()
    covered_ids: Tuple[str, ...] = ()
    missing_ids: Tuple[str, ...] = ()
    evidence_count: int = 0


@dataclass(frozen=True)
class CorrectiveDecision:
    action: str  # accept | retrieve_more | abstain | abstain_human_review
    reasons: Tuple[str, ...] = ()
    strategies: Tuple[str, ...] = ()
    next_queries: Tuple[str, ...] = ()
    attempt: int = 0
    max_attempts: int = 2
    publication_allowed: bool = PUBLICATION_ALLOWED


# --------------------------------------------------------------- normalization

_GURMUKHI_RE = re.compile(r"[\u0A00-\u0A7F]")
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_LATIN_RE = re.compile(r"[A-Za-z]")
_DIGITS = str.maketrans("੦੧੨੩੪੫੬੭੮੯०१२३४५६७८९", "0123456789" * 2)
# Search-only folding, same set as retrieval_sprint05.normalize_extra:
# Gurmukhi addak/tippi/bindi, Devanagari chandrabindu/anusvara/visarga,
# plus nukta signs (ਜ਼/ज़ -> ਜ/ज) so spelling variants match.
_FOLD_RE = re.compile(r"[ੱੰਂँंः\u0A3C\u093C]")
_NUKTA_PRECOMPOSED = str.maketrans({
    "\u0a33": "\u0a32", "\u0a36": "\u0a38", "\u0a59": "\u0a16",
    "\u0a5a": "\u0a17", "\u0a5b": "\u0a1c", "\u0a5c": "\u0a21",
    "\u0a5e": "\u0a2b",
    "\u0958": "\u0915", "\u0959": "\u0916", "\u095a": "\u0917",
    "\u095b": "\u091c", "\u095c": "\u0921", "\u095d": "\u0922",
    "\u095e": "\u092b", "\u095f": "\u092f",
})
_CITE_SPLIT_RE = re.compile(r"(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])")
_PUNCT_RE = re.compile(r"[।॥,;:!?\"'“”‘’()\[\]{}<>|/\\_+=*&^%$#@~`]+")

# Roman (transliterated) PA/HI legal spellings -> one canonical token.
# Search-only; deliberately a closed map, no aggressive vowel folding
# that could merge distinct words.
ROMAN_CANONICAL: Dict[str, str] = {
    "zamaanat": "zamanat", "jamanat": "zamanat", "zamanat": "zamanat",
    "muqadma": "muqadma", "mukadma": "muqadma", "muqaddama": "muqadma",
    "adaalat": "adalat", "adalaat": "adalat",
    "dhaara": "dhara", "qanoon": "kanoon", "qaanoon": "kanoon",
    "saboot": "saboot", "suboot": "saboot", "sboot": "saboot",
    "gavaah": "gawah", "gavaahi": "gawahi",
    "arji": "arzi", "arjee": "arzi",
    "wakeel": "vakil", "vakeel": "vakil",
    "jurmaana": "jurmana", "sazaa": "saza",
    "hukam": "hukm", "hukum": "hukm",
    "faislaa": "faisla", "apeel": "appeal", "apil": "appeal",
    "myad": "miaad", "miyaad": "miaad",
    "taameel": "tameel", "saman": "summan",
    "halafnama": "halafnama", "halfnama": "halafnama",
    "jameen": "zameen", "jamin": "zameen",
    "virasat": "virasat", "wirasat": "virasat",
    "bail": "bail",
}

# Roman legal term -> (English gloss, Gurmukhi, Devanagari). Retrieval aid only.
ROMAN_LEGAL_TERMS: Tuple[Tuple[str, str, str, str], ...] = (
    ("zamanat", "bail", "ਜ਼ਮਾਨਤ", "जमानत"),
    ("muqadma", "suit", "ਮੁਕੱਦਮਾ", "वाद"),
    ("adalat", "court", "ਅਦਾਲਤ", "न्यायालय"),
    ("dhara", "section", "ਧਾਰਾ", "धारा"),
    ("kanoon", "law act", "ਕਾਨੂੰਨ", "विधि"),
    ("saboot", "evidence", "ਸਬੂਤ", "साक्ष्य"),
    ("gawah", "witness", "ਗਵਾਹ", "गवाह"),
    ("arzi", "application plaint", "ਅਰਜ਼ੀ", "आवेदन"),
    ("vakil", "advocate counsel", "ਵਕੀਲ", "वकील"),
    ("jurmana", "fine", "ਜੁਰਮਾਨਾ", "जुर्माना"),
    ("saza", "punishment sentence", "ਸਜ਼ਾ", "सजा"),
    ("hukm", "order", "ਹੁਕਮ", "आदेश"),
    ("faisla", "judgment decision", "ਫੈਸਲਾ", "निर्णय"),
    ("miaad", "limitation period", "ਮਿਆਦ", "परिसीमा"),
    ("tameel", "service summons", "ਤਾਮੀਲ", "तामील"),
    ("summan", "summons", "ਸੰਮਨ", "समन"),
    ("halafnama", "affidavit", "ਹਲਫਨਾਮਾ", "शपथ पत्र"),
    ("zameen", "land", "ਜ਼ਮੀਨ", "भूमि"),
    ("virasat", "inheritance", "ਵਿਰਾਸਤ", "विरासत"),
)


def detect_script(text: str) -> str:
    """Return 'pa', 'hi', 'en', or a '+'-joined mix in pa/hi/en order."""
    s = text or ""
    parts = []
    if _GURMUKHI_RE.search(s):
        parts.append("pa")
    if _DEVANAGARI_RE.search(s):
        parts.append("hi")
    if _LATIN_RE.search(s):
        parts.append("en")
    return "+".join(parts) if parts else "en"


def normalize_query(text: str) -> str:
    """Search-only normalization; never overwrite raw legal text with this.

    NFC, PA/HI digits -> ASCII, ZWJ/ZWNJ dropped, section sign expanded,
    addak/tippi/bindi/nukta folded, citation letter/digit boundaries split
    (148A -> 148 A), Latin lowercased, roman legal spellings canonicalised,
    punctuation -> space, whitespace collapsed.
    """
    s = unicodedata.normalize("NFC", text or "")
    s = s.translate(_DIGITS).translate(_NUKTA_PRECOMPOSED)
    s = s.replace("§", " section ").replace("\u200c", "").replace("\u200d", "")
    s = _FOLD_RE.sub("", s)
    s = _CITE_SPLIT_RE.sub(" ", s)
    s = _PUNCT_RE.sub(" ", s.lower())
    s = s.replace("-", " ")
    tokens = [ROMAN_CANONICAL.get(tok, tok) for tok in s.split()]
    return " ".join(tokens)


def transliterate_indic(text: str) -> str:
    """Gurmukhi <-> Devanagari by the 0x100 block offset (Sprint04/05 rule)."""
    out = []
    for ch in text or "":
        o = ord(ch)
        if 0x0A00 <= o <= 0x0A7F:
            out.append(chr(o - 0x100))
        elif 0x0900 <= o <= 0x097F:
            out.append(chr(o + 0x100))
        else:
            out.append(ch)
    return "".join(out)


def script_variants(text: str) -> Tuple[str, ...]:
    """Unique normalized variants: as-is plus Indic script-swapped form."""
    norm = normalize_query(text)
    if not norm:
        return ()
    swapped = normalize_query(transliterate_indic(text or ""))
    return (norm,) if swapped == norm else (norm, swapped)


# --------------------------------------------------------------- expansion

# Reverse index: English gloss phrase -> PA/HI source terms (longest first).
_REVERSE: List[Tuple[str, str]] = []
for _src, _gloss in PA_LEGAL_TERMS + HI_LEGAL_TERMS:
    for _phrase in {_gloss.strip().lower()}:
        if len(_phrase) > 2:
            _REVERSE.append((_phrase, _src))
_REVERSE = sorted(set(_REVERSE), key=lambda kv: (-len(kv[0]), kv[0], kv[1]))


def expand_legal_terms(query: str, *, max_added: int = 24) -> ExpansionResult:
    """Expand a PA/HI/EN/roman query with cross-lingual legal equivalents.

    PA/HI -> English reuses ``legal_terminology.expand_multilingual_query``
    (including its statute hints).  English -> PA/HI and roman -> EN/PA/HI
    are added here from the same tables.  Expansion is a retrieval aid,
    never evidence; statute hints are search anchors, not verified law.
    """
    raw = (query or "").strip()
    base = expand_multilingual_query(raw)
    mapped: List[Dict[str, str]] = [dict(m) for m in base["mapped_terms"]]  # type: ignore[arg-type]
    hints: List[str] = list(base["statute_hints"])  # type: ignore[arg-type]
    added: List[str] = []
    seen = set()

    def _add(term: str) -> None:
        for tok in term.split():
            key = tok.lower()
            if key not in seen and len(added) < max_added:
                seen.add(key)
                added.append(tok)

    for m in mapped:
        _add(m["english"])

    norm = normalize_query(raw)
    padded = f" {norm} "
    # English phrase -> PA/HI equivalents (only when Latin present).
    if _LATIN_RE.search(raw):
        for phrase, src in _REVERSE:
            if f" {normalize_query(phrase)} " in padded:
                if not any(m["source"] == src for m in mapped):
                    mapped.append({"source": src, "english": phrase})
                _add(src)
                if len(added) >= max_added:
                    break
    # Roman transliteration -> English + both Indic scripts.
    tokens = set(norm.split())
    for roman, gloss, pa, hi in ROMAN_LEGAL_TERMS:
        if roman in tokens:
            if not any(m["source"] == roman for m in mapped):
                mapped.append({"source": roman, "english": gloss})
            _add(gloss)
            _add(pa)
            _add(hi)

    # Hint parity: PA gloss says 'rejection', HI gloss says 'rejected' for
    # the same concept, so re-check the shared hint table over our fuller
    # expansion bag with that one morphological equivalence folded.
    bag = normalize_query(raw + " " + " ".join(added)).replace(
        "rejected", "rejection")
    for req_words, hint in TOPIC_STATUTE_HINTS:
        if hint not in hints and all(
                normalize_query(w).replace("rejected", "rejection") in bag
                for w in req_words):
            hints.append(hint)

    parts = [normalize_query(raw)] if raw else []
    fresh = [t for t in added if normalize_query(t) not in padded]
    if fresh:
        parts.append(" ".join(fresh))
    if hints:
        parts.append(" ".join(hints))
    return ExpansionResult(
        original=raw,
        expanded=" ".join(p for p in parts if p).strip(),
        script=detect_script(raw),
        mapped_terms=tuple(mapped),
        statute_hints=tuple(hints),
        added_terms=tuple(fresh),
    )


# --------------------------------------------------------------- citations

_CITATION_RES: Tuple[Tuple[str, "re.Pattern[str]"], ...] = (
    ("section", re.compile(
        r"\b(?:section|sec\.?|s\.|ਧਾਰਾ|धारा)\s*(\d+[a-z]?)\b", re.I)),
    ("article", re.compile(r"\b(?:article|art\.?|ਅਨੁਛੇਦ|अनुच्छेद)\s*(\d+[a-z]?)\b", re.I)),
    ("order_rule", re.compile(
        r"\border\s+([ivxlcdm]+|\d+)\s+rule\s+(\d+[a-z]?)\b", re.I)),
    ("rule", re.compile(r"\b(?:rule|ਨਿਯਮ|नियम)\s*(\d+[a-z]?)\b", re.I)),
    ("chapter", re.compile(r"\b(?:chapter|ਅਧਿਆਇ|अध्याय)\s*([ivxlcdm]+|\d+)\b", re.I)),
)


def extract_citations(text: str) -> Tuple[Dict[str, str], ...]:
    """Deterministic citation anchors in text order, deduped.

    PA/HI digits are folded first, so 'ਧਾਰਾ ੫' yields section 5.  This
    extracts what the query *says*; it never verifies the citation exists.
    """
    s = (text or "").translate(_DIGITS)
    found: List[Tuple[int, Dict[str, str]]] = []
    for kind, rx in _CITATION_RES:
        for m in rx.finditer(s):
            if kind == "order_rule":
                value = f"Order {m.group(1).upper()} Rule {m.group(2)}"
            else:
                value = m.group(1)
            found.append((m.start(), {"kind": kind, "value": value,
                                       "raw": m.group(0).strip()}))
    found.sort(key=lambda kv: kv[0])
    out: List[Dict[str, str]] = []
    seen = set()
    for _, cite in found:
        key = (cite["kind"], cite["value"].lower())
        if key not in seen:
            seen.add(key)
            out.append(cite)
    return tuple(out)


# --------------------------------------------------------------- decomposition

_CLAUSE_SPLIT_RE = re.compile(
    r"[;?\n]+|\band also\b|\balso\b|\bthen\b|\band\b"
    r"| ਅਤੇ | ਨਾਲੇ | ਫਿਰ | और | तथा | फिर ",
    re.I,
)
_PROVISO_CUES = ("proviso", "exception", "except", "ਵਕਫਾ", "ਸ਼ਰਤ", "परंतु", "अपवाद")
_PROCEDURE_CUES = ("procedure", "how to", "remedy", "appeal against", "file",
                   "ਪ੍ਰਕਿਰਿਆ", "ਅਪੀਲ", "प्रक्रिया", "अपील", "उपाय")
_DEFINITION_CUES = ("definition", "meaning of", "what is meant", "ਪਰਿਭਾਸ਼ਾ",
                    "परिभाषा", "अर्थ")


def _cue_present(norm_text: str, cues: Sequence[str]) -> bool:
    return any(normalize_query(c) in norm_text for c in cues)


def decompose_query(query: str, *, max_subqueries: int = 8) -> QueryPlan:
    """Split a query into a deterministic multi-hop subquery graph.

    Hop 0 is the expanded original.  Conjoined clauses (EN/PA/HI) become
    hop-1 subqueries depending on hop 0.  A statute-anchor subquery
    (citation / terminology hint) and proviso/procedure/definition
    subqueries, when their cues are present, sit at hop 2 depending on the
    clauses -- so retrieval can run hop by hop and coverage can be scored
    per subquery.  A simple query yields exactly one subquery.
    """
    if max_subqueries < 1:
        raise ValueError("max_subqueries must be >= 1")
    raw = (query or "").strip()
    expansion = expand_legal_terms(raw)
    normalized = normalize_query(raw)
    citations = extract_citations(raw)
    subs: List[SubQuery] = [SubQuery(
        id="sq0", text=expansion.expanded or normalized, kind="original",
        hop=0, depends_on=(), weight=1.0)]
    if not raw:
        return QueryPlan(raw, normalized, detect_script(raw), expansion,
                         tuple(subs), citations)

    clauses = [normalize_query(c) for c in _CLAUSE_SPLIT_RE.split(raw)]
    clauses = [c for c in clauses
               if len(c.split()) >= 2
               or (len(c.split()) == 1 and len(c) > 2 and not c.isdigit())]
    # Only treat as multi-clause when the split genuinely separates content.
    clause_ids: List[str] = []
    if len(clauses) >= 2:
        for clause in clauses:
            if len(subs) >= max_subqueries:
                break
            sid = f"sq{len(subs)}"
            expanded_clause = expand_legal_terms(clause).expanded or clause
            subs.append(SubQuery(sid, expanded_clause, "clause", 1,
                                 ("sq0",), 0.9))
            clause_ids.append(sid)
    parents = tuple(clause_ids) if clause_ids else ("sq0",)

    anchors = [f"{c['kind']} {c['value']}" for c in citations]
    anchors += list(expansion.statute_hints)
    if anchors and len(subs) < max_subqueries:
        subs.append(SubQuery(f"sq{len(subs)}", " ".join(dict.fromkeys(anchors)),
                             "statute_anchor", 2, parents, 1.1))
    for kind, cues, suffix in (
        ("proviso", _PROVISO_CUES, "proviso exception"),
        ("procedure", _PROCEDURE_CUES, "procedure remedy"),
        ("definition", _DEFINITION_CUES, "definition meaning"),
    ):
        if _cue_present(normalized, cues) and len(subs) < max_subqueries:
            # Skip a procedure hop that merely restates a single clause query
            # with no other structure; keep it when multi-hop already exists.
            if kind == "procedure" and not clause_ids and not anchors:
                continue
            subs.append(SubQuery(f"sq{len(subs)}",
                                 f"{normalized} {suffix}".strip(),
                                 kind, 2, parents, 1.0))
    return QueryPlan(raw, normalized, detect_script(raw), expansion,
                     tuple(subs), citations)


def plan_query(query: str, *, max_subqueries: int = 8) -> QueryPlan:
    """Convenience alias: normalize + expand + decompose in one call."""
    return decompose_query(query, max_subqueries=max_subqueries)


def fuse_subquery_rankings(
    plan: QueryPlan,
    rankings: Mapping[str, Mapping[str, float]],
    *,
    k: int = 60,
) -> List[Tuple[str, float]]:
    """Fuse per-subquery score dicts with fusion.py RRF, plan-weighted.

    ``rankings`` maps subquery id -> {doc_id: score}.  Unknown ids are
    ignored; subqueries without results contribute nothing.  Returns a
    deterministic (score desc, id asc) ranking.
    """
    signal_scores: List[Dict[str, float]] = []
    weights: List[float] = []
    for sub in plan.subqueries:
        scores = rankings.get(sub.id)
        if scores:
            signal_scores.append(dict(scores))
            weights.append(sub.weight)
    if not signal_scores:
        return []
    fused = fuse_signal_scores(signal_scores, k=k, weights=weights)
    return rank_signal(fused)


# --------------------------------------------------------------- parent-child


def _field(item: Mapping[str, Any], *names: str, default: Any = "") -> Any:
    for name in names:
        if item.get(name) not in (None, ""):
            return item[name]
    return default


def build_parent_index(
    chunks: Sequence[Mapping[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """Group chunks by parent, children ordered by position then id.

    Chunk mappings accept id/chunk_id, parent_id (defaults to own id),
    text, position/index.  Pure: inputs are not mutated.
    """
    index: Dict[str, Dict[str, Any]] = {}
    for chunk in chunks:
        cid = str(_field(chunk, "id", "chunk_id"))
        if not cid:
            continue
        pid = str(_field(chunk, "parent_id", default=cid))
        entry = index.setdefault(pid, {"parent_id": pid, "children": []})
        entry["children"].append({
            "id": cid,
            "text": str(_field(chunk, "text", "content")),
            "position": _field(chunk, "position", "index", default=0),
        })
    for entry in index.values():
        entry["children"].sort(key=lambda c: (c["position"], c["id"]))
    return index


def child_context(
    chunk_id: str,
    chunks: Sequence[Mapping[str, Any]],
    *,
    window: int = 1,
) -> List[Dict[str, Any]]:
    """Sibling chunks within ``window`` positions of ``chunk_id`` (ordered)."""
    if window < 0:
        raise ValueError("window must be >= 0")
    index = build_parent_index(chunks)
    for entry in index.values():
        ids = [c["id"] for c in entry["children"]]
        if chunk_id in ids:
            i = ids.index(chunk_id)
            return entry["children"][max(0, i - window): i + window + 1]
    return []


def expand_to_parents(
    ranked_chunks: Sequence[Tuple[str, float]],
    chunks: Sequence[Mapping[str, Any]],
    *,
    limit: int = 10,
    context_window: int = 1,
) -> List[Dict[str, Any]]:
    """Collapse ranked child chunks to ranked parents with context text.

    Parent score = best child score + 0.05 * sum(other child scores),
    bonus capped at 0.10, so several hits in one parent help but cannot
    swamp a much stronger single hit elsewhere.  ``text`` joins the hit
    children plus ``context_window`` neighbours on each side, in document
    order; ``child_ids`` lists only the actual hits.
    """
    if limit < 1:
        raise ValueError("limit must be >= 1")
    index = build_parent_index(chunks)
    parent_of: Dict[str, str] = {}
    for pid, entry in index.items():
        for child in entry["children"]:
            parent_of[child["id"]] = pid
    hits: Dict[str, List[Tuple[str, float]]] = {}
    for cid, score in ranked_chunks:
        pid = parent_of.get(str(cid))
        if pid is not None:
            hits.setdefault(pid, []).append((str(cid), float(score)))
    out: List[Dict[str, Any]] = []
    for pid, child_hits in hits.items():
        scores = sorted((s for _, s in child_hits), reverse=True)
        bonus = min(0.10, 0.05 * sum(scores[1:]))
        hit_ids = {cid for cid, _ in child_hits}
        children = index[pid]["children"]
        keep = set()
        for i, child in enumerate(children):
            if child["id"] in hit_ids:
                for j in range(max(0, i - context_window),
                               min(len(children), i + context_window + 1)):
                    keep.add(j)
        context = [children[j] for j in sorted(keep)]
        best_child = max(child_hits, key=lambda kv: (kv[1], kv[0]))[0]
        out.append({
            "parent_id": pid,
            "score": round(scores[0] + bonus, 6),
            "best_child_id": best_child,
            "child_ids": [c["id"] for c in children if c["id"] in hit_ids],
            "context_child_ids": [c["id"] for c in context],
            "text": " ".join(c["text"] for c in context if c["text"]).strip(),
        })
    out.sort(key=lambda r: (-r["score"], r["parent_id"]))
    return out[:limit]


# --------------------------------------------------------------- hierarchy

_ACT_RE = re.compile(
    r"([A-Z][A-Za-z&]*(?:\s+[A-Z][A-Za-z&]*)*\s+"
    r"(?:Act|Code|Sanhita|Adhiniyam)(?:\s*,\s*\d{4})?)")
_CHAPTER_RE = re.compile(r"\bchapter\s+([ivxlcdm]+|\d+)\b", re.I)
_SECTION_RE = re.compile(
    r"\b(?:section|sec\.?|s\.|ਧਾਰਾ|धारा)\s*(\d+[a-z]?)\s*(?:\((\d+|[a-z])\))?", re.I)


def parse_hierarchy_ref(value: Any) -> HierarchyRef:
    """Parse an act/chapter/section/proviso reference from text or mapping.

    Mapping keys: act, chapter, section, subsection, proviso (bool or a
    non-empty proviso text).  Text form: 'Section 5(2) proviso, Chapter II,
    Limitation Act' in any order; PA/HI section words and digits fold.
    """
    if isinstance(value, HierarchyRef):
        return value
    if isinstance(value, Mapping):
        proviso = value.get("proviso", False)
        return HierarchyRef(
            act=str(value.get("act", "") or "").strip(),
            chapter=str(value.get("chapter", "") or "").strip(),
            section=str(value.get("section", "") or "").strip(),
            subsection=str(value.get("subsection", "") or "").strip(),
            proviso=bool(proviso) if isinstance(proviso, bool)
            else bool(str(proviso).strip()),
        )
    text = (str(value or "")).translate(_DIGITS)
    act_m = _ACT_RE.search(text)
    chap_m = _CHAPTER_RE.search(text)
    sec_m = _SECTION_RE.search(text)
    norm = normalize_query(text)
    return HierarchyRef(
        act=act_m.group(1).strip() if act_m else "",
        chapter=chap_m.group(1).upper() if chap_m else "",
        section=sec_m.group(1) if sec_m else "",
        subsection=(sec_m.group(2) or "") if sec_m else "",
        proviso=_cue_present(norm, _PROVISO_CUES[:2]),
    )


def hierarchy_specificity(value: Any) -> int:
    """0 none, 1 act, 2 chapter, 3 section, 4 subsection, 5 proviso."""
    return parse_hierarchy_ref(value).specificity


def rank_hierarchical(
    candidates: Sequence[Mapping[str, Any]],
    target: Any = "",
) -> List[Dict[str, Any]]:
    """Rank statutory candidates against a target hierarchy reference.

    Score = base ``score`` (default 0) + match bonuses (act 0.20, chapter
    0.20, section 0.40, subsection 0.20, proviso 0.40 when the target asks
    for a proviso) + 0.02 * specificity, minus 0.05 for a proviso chunk
    when the target stops at section level.  With no target, deeper
    (more specific) provisions rank first: proviso > subsection > section
    > chapter > act.  Ties break by id ascending.  Each result carries a
    ``breakdown`` so the ranking is auditable, never a black box.
    """
    tgt = parse_hierarchy_ref(target)
    out: List[Dict[str, Any]] = []
    for cand in candidates:
        ref = parse_hierarchy_ref(cand.get("ref", cand))
        if not any((ref.act, ref.chapter, ref.section, ref.proviso)):
            ref = parse_hierarchy_ref(
                f"{cand.get('citation', '')} {cand.get('text', '')}")
        base = float(cand.get("score", 0.0) or 0.0)
        breakdown: Dict[str, float] = {"base": round(base, 6)}
        if tgt.act and ref.act and normalize_query(tgt.act) == normalize_query(ref.act):
            breakdown["act_match"] = 0.20
        if tgt.chapter and ref.chapter and tgt.chapter.upper() == ref.chapter.upper():
            breakdown["chapter_match"] = 0.20
        if tgt.section and ref.section and tgt.section.lower() == ref.section.lower():
            breakdown["section_match"] = 0.40
        if tgt.subsection and ref.subsection == tgt.subsection:
            breakdown["subsection_match"] = 0.20
        if tgt.proviso and ref.proviso:
            breakdown["proviso_match"] = 0.40
        elif ref.proviso and tgt.section and not tgt.proviso:
            breakdown["proviso_penalty"] = -0.05
        breakdown["specificity"] = round(0.02 * ref.specificity, 6)
        out.append({
            "id": str(_field(cand, "id", "chunk_id")),
            "score": round(sum(breakdown.values()), 6),
            "level": ref.level,
            "specificity": ref.specificity,
            "ref": {"act": ref.act, "chapter": ref.chapter,
                    "section": ref.section, "subsection": ref.subsection,
                    "proviso": ref.proviso},
            "breakdown": breakdown,
        })
    out.sort(key=lambda r: (-r["score"], r["id"]))
    return out


# --------------------------------------------------------------- sufficiency

_STOPWORDS = {
    "the", "a", "an", "of", "for", "to", "in", "on", "is", "are", "what",
    "when", "how", "under", "and", "or", "with", "by", "section", "rule",
    "ਕੀ", "ਹੈ", "ਲਈ", "ਦਾ", "ਦੀ", "ਦੇ", "ਨੂੰ", "ਵਿੱਚ",
    "क्या", "है", "के", "की", "का", "में", "लिए", "को",
}
_PRIMARY_LEVELS = {"primary", "official", "statute", "judgment", "judgement",
                   "gazette", "court"}
SUFFICIENT_THRESHOLD = 0.75
PARTIAL_THRESHOLD = 0.45


def _content_tokens(text: str) -> set:
    return {t for t in normalize_query(text).split()
            if len(t) > 2 and t not in _STOPWORDS}


def _subquery_items(
    plan_or_subs: Any,
) -> List[Tuple[str, str]]:
    if isinstance(plan_or_subs, QueryPlan):
        subs: Sequence[Any] = plan_or_subs.subqueries
    else:
        subs = list(plan_or_subs or [])
    items: List[Tuple[str, str]] = []
    for i, sub in enumerate(subs):
        if isinstance(sub, SubQuery):
            items.append((sub.id, sub.text))
        elif isinstance(sub, Mapping):
            items.append((str(sub.get("id", f"sq{i}")),
                          str(sub.get("text", ""))))
        else:
            items.append((f"sq{i}", str(sub)))
    return items


def score_evidence_sufficiency(
    plan_or_subs: Any,
    evidence: Sequence[Mapping[str, Any]],
) -> SufficiencyScore:
    """Score whether retrieved evidence covers every subquery.

    overall = 0.50*coverage + 0.25*strength + 0.15*diversity
            + 0.10*primary_ratio, each component in [0, 1]:
    coverage = fraction of subqueries covered (explicit ``covers`` /
    ``subquery_ids`` on an evidence item, else >=25% content-token
    overlap with its text); strength = mean of top-3 evidence scores
    (clamped to [0,1]); diversity = distinct sources / min(n, 3);
    primary_ratio = mean source weight (primary/official 1.0, secondary
    0.5, unknown 0.25; ``verified=True`` counts as primary).  No evidence
    scores exactly 0.  Bands: sufficient needs overall >=0.75 *and*
    coverage >=0.8 (strong scores must not mask an uncovered hop),
    partial >=0.45, else insufficient.  This measures retrieval
    coverage, never legal truth.
    """
    items = _subquery_items(plan_or_subs)
    ev = list(evidence or [])
    if not items:
        items = [("sq0", "")]
    per: List[Dict[str, Any]] = []
    covered: List[str] = []
    for sid, text in items:
        tokens = _content_tokens(text)
        best_overlap, explicit = 0.0, False
        for item in ev:
            covers = item.get("covers") or item.get("subquery_ids") or ()
            if sid in covers:
                explicit = True
            if tokens:
                ev_tokens = _content_tokens(str(item.get("text", "")))
                best_overlap = max(best_overlap,
                                   len(tokens & ev_tokens) / len(tokens))
        is_covered = explicit or best_overlap >= 0.25
        per.append({"id": sid, "covered": is_covered,
                    "overlap": round(best_overlap, 4), "explicit": explicit})
        if is_covered:
            covered.append(sid)
    coverage = len(covered) / len(items)
    scores = sorted((min(1.0, max(0.0, float(e.get("score", 0.0) or 0.0)))
                     for e in ev), reverse=True)
    strength = sum(scores[:3]) / len(scores[:3]) if scores else 0.0
    sources = {str(_field(e, "source_id", "parent_id", "id", "chunk_id"))
               for e in ev}
    diversity = (len(sources) / min(len(ev), 3)) if ev else 0.0

    def _source_weight(e: Mapping[str, Any]) -> float:
        if e.get("verified") is True:
            return 1.0
        level = str(e.get("source_level", e.get("source_type", ""))).lower()
        if level in _PRIMARY_LEVELS:
            return 1.0
        if level in {"secondary", "commentary", "textbook"}:
            return 0.5
        return 0.25

    primary = (sum(_source_weight(e) for e in ev) / len(ev)) if ev else 0.0
    overall = round(0.50 * coverage + 0.25 * strength
                    + 0.15 * diversity + 0.10 * primary, 4)
    # 'sufficient' additionally requires >=80% subquery coverage: strong
    # scores on a subset must not mask an uncovered hop.
    band = ("sufficient" if overall >= SUFFICIENT_THRESHOLD and coverage >= 0.8
            else "partial" if overall >= PARTIAL_THRESHOLD
            else "insufficient")
    return SufficiencyScore(
        overall=overall, band=band, coverage=round(coverage, 4),
        strength=round(strength, 4), diversity=round(diversity, 4),
        primary_ratio=round(primary, 4), per_subquery=tuple(per),
        covered_ids=tuple(covered),
        missing_ids=tuple(sid for sid, _ in items if sid not in covered),
        evidence_count=len(ev),
    )


# --------------------------------------------------------------- corrective

def decide_corrective_retrieval(
    sufficiency: SufficiencyScore,
    plan: Optional[QueryPlan] = None,
    *,
    attempt: int = 0,
    max_attempts: int = 2,
    has_contradiction: bool = False,
) -> CorrectiveDecision:
    """Bounded corrective loop decision: accept, retrieve more, or abstain.

    Contradictory evidence always abstains for human review.  Sufficient
    evidence is accepted.  Otherwise, while attempts remain, retrieve
    more with deterministic strategies (attempt 0: terminology expansion
    + decompose the missing subqueries; later: script variants + broaden
    the statutory hierarchy), targeting the missing subqueries.  When
    attempts are exhausted the decision is abstain -- never fabricate an
    answer from insufficient evidence.
    """
    if attempt < 0 or max_attempts < 0:
        raise ValueError("attempt and max_attempts must be >= 0")
    if has_contradiction:
        return CorrectiveDecision(
            "abstain_human_review",
            ("contradictory evidence requires human review",),
            attempt=attempt, max_attempts=max_attempts)
    if sufficiency.band == "sufficient":
        return CorrectiveDecision(
            "accept",
            (f"sufficiency {sufficiency.overall} >= {SUFFICIENT_THRESHOLD}",),
            attempt=attempt, max_attempts=max_attempts)
    missing_texts: List[str] = []
    if plan is not None:
        by_id = {s.id: s.text for s in plan.subqueries}
        missing_texts = [by_id[sid] for sid in sufficiency.missing_ids
                         if sid in by_id]
    if attempt < max_attempts:
        strategies = (("expand_terminology", "decompose_missing")
                      if attempt == 0
                      else ("script_variants", "broaden_hierarchy"))
        reasons = [f"sufficiency {sufficiency.overall} "
                   f"({sufficiency.band}) below {SUFFICIENT_THRESHOLD}"]
        if sufficiency.missing_ids:
            reasons.append("uncovered subqueries: "
                           + ", ".join(sufficiency.missing_ids))
        if sufficiency.evidence_count == 0:
            reasons.append("no evidence retrieved yet")
        return CorrectiveDecision(
            "retrieve_more", tuple(reasons), strategies,
            tuple(missing_texts), attempt, max_attempts)
    return CorrectiveDecision(
        "abstain",
        (f"sufficiency {sufficiency.overall} ({sufficiency.band}) after "
         f"{attempt} corrective attempts; abstaining rather than "
         "answering from insufficient evidence",),
        attempt=attempt, max_attempts=max_attempts)
