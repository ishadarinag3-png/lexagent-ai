"""Sprint 13 Lane A: deterministic legal reasoning (stdlib only).

Rule-based, evidence-demanding reasoning over structured inputs and,
optionally, an :class:`~lexagent.legal_graph_advanced.AdvancedLegalGraph`.
Extends ``lexagent.legal_verifier`` (proviso markers, fabricated-citation
discipline, outdated-statute flags) and ``runtime_pipeline`` selective
routing; it does not re-implement claim verification.

Discipline: every outcome names its basis; unknown inputs yield
``unknown``/abstention, never an assumed answer; absence of a citation
from a known set is ``unsupported``, not proof of fabrication (only
impossible citations are ``fabricated_suspect``); contradictions are
reported for human review, never auto-resolved; authority is never
derived from connectivity.  ``publication_allowed=False`` throughout.
Strict Rs.0, offline, no live/paid API, no LLM.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

from lexagent.legal_graph_advanced import (
    AdvancedLegalGraph, authority_score, court_level,
    graph_activation_decision, temporal_status_from_events,
)

__all__ = [
    "applicable_law_on_date", "bench_strength", "binding_or_persuasive",
    "can_overrule", "check_citations", "compare_authority",
    "detect_contradictory_propositions", "missing_proviso_or_exception",
    "reason_about_claim",
]

_LEVEL_RANK = {"constitution": 6, "supreme_court": 5, "statute": 5,
               "high_court": 4, "tribunal": 3, "district_court": 2,
               "magistrate": 1, "unknown": 0}


def bench_strength(node: Dict[str, Any]) -> Dict[str, Any]:
    """Hierarchy + bench strength; unknown bench is labelled."""
    auth = authority_score(node)
    return {"ref": node.get("ref", ""), "court_level": auth["court_level"],
            "level_rank": _LEVEL_RANK[auth["court_level"]],
            "bench_size": auth["bench_size"],
            "bench_known": auth["bench_size"] is not None,
            "authority": auth, "publication_allowed": False}


def can_overrule(actor: Dict[str, Any], target: Dict[str, Any]) -> Dict[str, Any]:
    """Whether ``actor`` (court/bench) can overrule ``target`` precedent.

    Higher court: yes.  Same court: only a strictly larger bench; an
    equal/smaller bench must refer to a larger bench, and a later date
    alone never overrules.  Unknown court/bench: unknown, not assumed.
    """
    a, t = bench_strength(actor), bench_strength(target)
    base = {"actor": a, "target": t, "publication_allowed": False}
    if a["level_rank"] == 0 or t["level_rank"] == 0:
        return {**base, "can_overrule": None, "outcome": "unknown_court_level",
                "reason": "Court level unknown for actor or target."}
    if a["level_rank"] > t["level_rank"]:
        return {**base, "can_overrule": True, "outcome": "higher_court",
                "reason": "Higher court in the hierarchy."}
    if a["level_rank"] < t["level_rank"]:
        return {**base, "can_overrule": False, "outcome": "lower_court",
                "reason": "Lower court cannot overrule a higher court."}
    if not (a["bench_known"] and t["bench_known"]):
        return {**base, "can_overrule": None, "outcome": "unknown_bench",
                "reason": "Same court; bench sizes not both known."}
    if a["bench_size"] > t["bench_size"]:
        return {**base, "can_overrule": True, "outcome": "larger_bench",
                "reason": "Same court, strictly larger bench."}
    return {**base, "can_overrule": False,
            "outcome": "refer_to_larger_bench",
            "reason": "Same court, equal/smaller bench cannot overrule; "
                      "later date alone does not overrule."}


def compare_authority(a: Dict[str, Any], b: Dict[str, Any],
                      jurisdiction: Optional[str] = None) -> Dict[str, Any]:
    """Which of two authorities prevails, deterministically.

    Hierarchy first, then bench size within a court.  Equal level and
    bench is a conflict for a larger bench to resolve -- the later
    decision does NOT automatically prevail.
    """
    sa, sb = authority_score(a, jurisdiction), authority_score(b, jurisdiction)
    base = {"a": sa, "b": sb, "publication_allowed": False}
    ra, rb = _LEVEL_RANK[sa["court_level"]], _LEVEL_RANK[sb["court_level"]]
    if ra != rb:
        winner = "a" if ra > rb else "b"
        return {**base, "prevails": winner, "outcome": "hierarchy",
                "reason": "Higher court/statute in hierarchy prevails."}
    ba, bb = sa["bench_size"], sb["bench_size"]
    if ba and bb and ba != bb:
        return {**base, "prevails": "a" if ba > bb else "b",
                "outcome": "larger_bench",
                "reason": "Same level; larger bench prevails."}
    if sa["jurisdiction_factor"] != sb["jurisdiction_factor"]:
        return {**base,
                "prevails": "a" if sa["jurisdiction_factor"]
                > sb["jurisdiction_factor"] else "b",
                "outcome": "jurisdiction",
                "reason": "Same level/bench; in-jurisdiction authority binds, "
                          "other-jurisdiction is persuasive only."}
    return {**base, "prevails": None, "outcome": "conflict_unresolved",
            "reason": "Equal level and bench (or bench unknown): conflict "
                      "requires larger-bench/reference resolution; later "
                      "date alone does not prevail."}


def binding_or_persuasive(precedent: Dict[str, Any],
                          forum: Dict[str, Any]) -> Dict[str, Any]:
    """Binding vs persuasive value of a precedent before a forum.

    Supreme Court/Constitution bind all courts in India; a High Court
    binds courts within its jurisdiction and is persuasive elsewhere;
    district/tribunal decisions do not bind a High Court.  Unknown
    court or jurisdiction yields ``unknown``, never assumed binding.
    The encoded rule still needs primary-source evidence before any
    publication (Gate 0 / Level A unchanged).
    """
    level = court_level(precedent)
    forum_level = court_level(forum)
    p_jur = str(precedent.get("jurisdiction") or "").strip().lower()
    f_jur = str(forum.get("jurisdiction") or "").strip().lower()
    base = {"precedent_level": level, "forum_level": forum_level,
            "precedent_jurisdiction": p_jur, "forum_jurisdiction": f_jur,
            "evidence_required_before_publication": True,
            "publication_allowed": False}
    if level in ("constitution", "supreme_court", "statute"):
        return {**base, "value": "binding",
                "reason": "Supreme Court/Constitution/statute binds "
                          "throughout India (subject to verified text)."}
    if level == "unknown" or forum_level == "unknown":
        return {**base, "value": "unknown",
                "reason": "Court level unknown; binding value not assumed."}
    if _LEVEL_RANK[level] < _LEVEL_RANK[forum_level]:
        return {**base, "value": "not_binding_on_forum",
                "reason": "Precedent court is below the forum court."}
    if level == "high_court":
        if not p_jur or not f_jur:
            return {**base, "value": "unknown",
                    "reason": "High Court jurisdiction unknown on one side."}
        if p_jur == f_jur:
            return {**base, "value": "binding",
                    "reason": "Same High Court jurisdiction."}
        return {**base, "value": "persuasive",
                "reason": "Different High Court; persuasive value only."}
    return {**base, "value": "persuasive",
            "reason": "Same/lower level authority; persuasive unless a "
                      "larger bench of the same court decided it."}


def applicable_law_on_date(ref: str, on_date: str, *,
                           graph: Optional[AdvancedLegalGraph] = None,
                           events: Optional[Sequence[Dict[str, Any]]] = None,
                           effective_from: str = "",
                           effective_to: str = "") -> Dict[str, Any]:
    """Commencement/amendment/repeal applicability of ``ref`` on a date.

    With a graph, delegates to its verified temporal edges; otherwise
    ``events`` (relation/classification/valid_from/evidence) are used.
    Candidate events never determine the answer.
    """
    if graph is not None:
        return graph.statutory_applicability(ref, on_date)
    normalised = []
    for e in events or []:
        e = dict(e)
        e.setdefault("classification", "unverified")
        e["valid_from"] = e.get("valid_from") or e.get("effective_from", "")
        normalised.append(e)
    out = temporal_status_from_events(
        normalised, on_date, (effective_from, effective_to))
    return {"ref": ref, **out}


# ---------------------------------------------------------- propositions
_NEG_RE = re.compile(r"\b(not|never|cannot|shall not|is not|are not|"
                     r"barred|inapplicable|no)\b", re.I)
_PERIOD_RE = re.compile(r"\b(\d{1,4})\s+(days?|months?|years?)\b", re.I)
_STOP = {"the", "and", "for", "with", "that", "this", "from", "under",
         "shall", "have", "been", "court", "section", "act"}


def _tokens(text: str) -> set:
    return {w for w in re.findall(r"[a-z]{3,}", (text or "").lower())
            if w not in _STOP}


def detect_contradictory_propositions(
        propositions: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Pairwise contradiction flags over {text, ref/subject} propositions.

    Flags (a) same subject, high token overlap, opposite polarity;
    (b) same subject, disjoint numeric periods for the same unit.
    Reported for human review; never resolved here.
    """
    out: List[Dict[str, Any]] = []
    props = list(propositions)
    for i in range(len(props)):
        for j in range(i + 1, len(props)):
            a, b = props[i], props[j]
            subj_a = str(a.get("ref") or a.get("subject") or "")
            subj_b = str(b.get("ref") or b.get("subject") or "")
            if subj_a and subj_b and subj_a != subj_b:
                continue
            ta, tb = str(a.get("text") or ""), str(b.get("text") or "")
            toks_a, toks_b = _tokens(ta), _tokens(tb)
            overlap = (len(toks_a & toks_b) / min(len(toks_a), len(toks_b))
                       if toks_a and toks_b else 0.0)
            reasons = []
            if overlap >= 0.5 and bool(_NEG_RE.search(ta)) != bool(
                    _NEG_RE.search(tb)):
                reasons.append("opposite_polarity_same_subject")
            periods_a = {(n, u.rstrip("s")) for n, u in _PERIOD_RE.findall(ta)}
            periods_b = {(n, u.rstrip("s")) for n, u in _PERIOD_RE.findall(tb)}
            for unit in ("day", "month", "year"):
                va = {n for n, u in periods_a if u == unit}
                vb = {n for n, u in periods_b if u == unit}
                if va and vb and va.isdisjoint(vb):
                    reasons.append(f"numeric_period_mismatch_{unit}")
            if reasons:
                out.append({"a_index": i, "b_index": j,
                            "subject": subj_a or subj_b,
                            "overlap": round(overlap, 4),
                            "reasons": reasons,
                            "resolution": "human_review_required",
                            "publication_allowed": False})
    return out


# ------------------------------------------------- proviso / exception
_PROVISO_RE = re.compile(
    r"\b(provided that|except(?:ion)?\b|unless|subject to|"
    r"notwithstanding|save as|save where|excluding|other than)\b", re.I)
_ABSOLUTIST_RE = re.compile(
    r"\b(always|never|every|in all cases|without exception|"
    r"automatically|under no circumstances)\b", re.I)


def missing_proviso_or_exception(claim_text: str,
                                 source_text: str) -> Dict[str, Any]:
    """Flag a claim omitting a proviso/exception present in the source.

    Extends legal_verifier's PROVISO_MARKERS/absolutist check to a
    standalone, source-excerpt-returning form.  No source text =>
    ``unknown_no_source``, never a clean pass.
    """
    if not (source_text or "").strip():
        return {"status": "unknown_no_source", "alerts": [],
                "publication_allowed": False}
    source_markers = sorted({m.group(1).lower()
                             for m in _PROVISO_RE.finditer(source_text)})
    claim_markers = sorted({m.group(1).lower()
                            for m in _PROVISO_RE.finditer(claim_text or "")})
    alerts: List[Dict[str, Any]] = []
    if source_markers and not claim_markers:
        excerpt = ""
        m = _PROVISO_RE.search(source_text)
        if m:
            excerpt = source_text[max(0, m.start() - 60):m.start() + 160].strip()
        alerts.append({"kind": "missing_proviso_or_exception",
                       "source_markers": source_markers,
                       "source_excerpt": excerpt})
        if _ABSOLUTIST_RE.search(claim_text or ""):
            alerts.append({"kind": "absolutist_claim_vs_qualified_source",
                           "source_markers": source_markers})
    return {"status": "alert" if alerts else "no_omission_detected",
            "alerts": alerts, "source_markers": source_markers,
            "claim_markers": claim_markers,
            "publication_allowed": False}


# ------------------------------------------------------------ citations
_CITATION_RE = re.compile(
    r"(20\d{2}\s+INSC\s+\d+|AIR\s+(?:19|20)\d{2}\s+SC\s+\d+|"
    r"\(\d{4}\)\s+\d+\s+SCC\s+\d+)\b", re.I)
_MALFORMED_RE = re.compile(
    r"\b(?:20\d{2}\s+INSC(?!\s+\d)|AIR\s+(?:19|20)\d{2}\s+SC(?!\s+\d)|"
    r"\(\d{4}\)\s+SCC\s+\d+)\b", re.I)


def check_citations(text: str, *,
                    known_refs: Optional[Sequence[str]] = None,
                    current_year: int = 2027) -> Dict[str, Any]:
    """Fabricated/unsupported citation checks, verifier-consistent.

    Impossible citations (future year, INSC number 0 or >5000) are
    ``fabricated_suspect``.  A citation absent from ``known_refs`` is
    only ``unsupported_not_in_known_set`` -- absence is not proof of
    fabrication.  With no known set, citations are ``unverified``.
    """
    found = list(dict.fromkeys(" ".join(c.split())
                               for c in _CITATION_RE.findall(text or "")))
    known = None if known_refs is None else {
        " ".join(str(r).split()).lower() for r in known_refs}
    results = []
    for cite in found:
        status, reason = "unverified_no_reference_set", ""
        m = re.fullmatch(r"(20\d{2})\s+INSC\s+(\d+)", cite, re.I)
        year_m = re.search(r"(?:19|20)\d{2}", cite)
        if m and (int(m.group(2)) == 0 or int(m.group(2)) > 5000):
            status, reason = "fabricated_suspect", "implausible_insc_number"
        elif year_m and int(year_m.group(0)) > current_year:
            status, reason = "fabricated_suspect", "future_citation_year"
        elif known is not None:
            if cite.lower() in known:
                status = "supported_in_known_set"
            else:
                status = "unsupported_not_in_known_set"
                reason = "absence_is_not_proof_of_fabrication"
        results.append({"citation": cite, "status": status,
                        "reason": reason})
    malformed = list(dict.fromkeys(
        " ".join(c.split()) for c in _MALFORMED_RE.findall(text or "")))
    return {"found": found, "results": results,
            "fabricated_suspect": [r["citation"] for r in results
                                   if r["status"] == "fabricated_suspect"],
            "unsupported": [r["citation"] for r in results
                            if r["status"] == "unsupported_not_in_known_set"],
            "malformed_citation_like": malformed,
            "publication_allowed": False}


# ------------------------------------------------------------- aggregate
def reason_about_claim(claim_text: str, *,
                       graph: Optional[AdvancedLegalGraph] = None,
                       known_refs: Optional[Sequence[str]] = None,
                       source_text: str = "",
                       on_date: Optional[str] = None,
                       jurisdiction: Optional[str] = None
                       ) -> Dict[str, Any]:
    """Downgrade-only aggregate: activation + citations + proviso +
    graph treatment/temporal flags.  Any flag => abstain recommended;
    no flag is NOT verification (primary evidence still required)."""
    activation = graph_activation_decision(claim_text)
    citations = check_citations(claim_text, known_refs=known_refs)
    proviso = missing_proviso_or_exception(claim_text, source_text)
    flags: List[str] = []
    if citations["fabricated_suspect"]:
        flags.append("fabricated_suspect_citation")
    if citations["unsupported"]:
        flags.append("unsupported_citation")
    if citations["malformed_citation_like"]:
        flags.append("malformed_citation_like")
    if proviso["status"] == "alert":
        flags.append("missing_proviso_or_exception")
    treatments, temporal = [], []
    if graph is not None and activation["use_graph"]:
        for ref in activation["seed_refs"]:
            treatment = graph.precedent_treatment(
                ref, jurisdiction=jurisdiction, as_of=on_date)
            treatments.append(treatment)
            if treatment["status"] in ("overruled", "repealed",
                                       "superseded", "amended"):
                flags.append(f"treatment_{treatment['status']}:{ref}")
            if on_date:
                app = graph.statutory_applicability(ref, on_date)
                temporal.append(app)
                if app["status"] in ("repealed_or_superseded",
                                     "not_yet_in_force",
                                     "no_longer_in_force"):
                    flags.append(f"temporal_{app['status']}:{ref}")
    return {"claim": claim_text, "activation": activation,
            "citations": citations, "proviso": proviso,
            "treatments": treatments, "temporal": temporal,
            "flags": flags, "abstain_recommended": bool(flags),
            "verified": False,
            "note": "No flag is not verification; primary-source "
                    "evidence and human review still required.",
            "publication_allowed": False}
