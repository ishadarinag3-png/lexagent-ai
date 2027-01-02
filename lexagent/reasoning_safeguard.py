"""EXPERIMENTAL — no frozen-set benefit (FP 19->19 both sets, FN +2 sprint10).
Do not wire without fresh held-out evidence. Downgrade-only reasoning layer.

Wraps the existing runtime safeguard decision with Sprint 13 deterministic
legal-reasoning checks (fabricated/unsupported citations, missing proviso,
contradictory propositions vs retrieved evidence, temporal/treatment flags
when a graph is supplied). It may only downgrade answer -> abstain; it can
never upgrade an abstention, verify a claim, or publish. Standalone module:
runtime_pipeline.py is not edited (PR #54 overlap), wiring is a later
coordinated step if frozen-set benefit is demonstrated.
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

from lexagent.legal_reasoning import (
    detect_contradictory_propositions, reason_about_claim,
)
from lexagent.runtime_pipeline import safeguard_decision

PUBLICATION_ALLOWED = False


def reasoning_flags(query: str, hits: Sequence[Dict[str, Any]], *,
                    graph: Any = None, on_date: Optional[str] = None,
                    jurisdiction: Optional[str] = None) -> Dict[str, Any]:
    source_text = "\n".join(str(h.get("text") or "") for h in hits)
    known_refs = [str(h.get("citation")) for h in hits if h.get("citation")]
    reasoning = reason_about_claim(
        query, graph=graph, known_refs=known_refs or None,
        source_text=source_text, on_date=on_date, jurisdiction=jurisdiction)
    flags = list(reasoning["flags"])
    # Proviso-omission is a claim-vs-source check: a question that merely
    # lacks proviso words is not omitting anything. Only absolutist
    # claim-like text can trigger it (root cause of FN explosion in
    # Iteration 2 first evaluation: 196/216 queries flagged).
    import re as _re
    if not _re.search(r"\b(always|never|every|in all cases|"
                      r"without exception|automatically|"
                      r"under no circumstances)\b", query or "", _re.I):
        flags = [f for f in flags if f != "missing_proviso_or_exception"]
    # Contradiction between the query proposition and retrieved evidence,
    # and among retrieved propositions sharing a section subject.
    props = [{"text": query, "subject": "query"}] + [
        {"text": str(h.get("text") or ""),
         "subject": str(h.get("section_ref") or h.get("id") or "")}
        for h in hits]
    # Query-vs-evidence needs a shared subject to be comparable; compare
    # evidence propositions among themselves (same section_ref subject).
    contradictions = detect_contradictory_propositions(props[1:])
    for c in contradictions:
        flags.extend(f"contradiction:{r}" for r in c["reasons"])
    return {"flags": sorted(set(flags)), "reasoning": reasoning,
            "contradictions": contradictions,
            "abstain_recommended": bool(flags),
            "verified": False, "publication_allowed": False}


def safeguard_with_reasoning(query: str, hits: Sequence[Dict[str, Any]], *,
                             enabled: bool = False, graph: Any = None,
                             on_date: Optional[str] = None,
                             jurisdiction: Optional[str] = None,
                             citation_suspicious: bool = False) -> Dict[str, Any]:
    base = safeguard_decision(query, hits,
                              citation_suspicious=citation_suspicious)
    if not enabled:
        return {**base, "reasoning_layer": {"enabled": False, "flags": []}}
    try:
        layer = reasoning_flags(query, hits, graph=graph, on_date=on_date,
                                jurisdiction=jurisdiction)
    except Exception as exc:  # fail closed, downgrade only
        layer = {"flags": [f"reasoning_unavailable:{type(exc).__name__}"],
                 "abstain_recommended": True}
    decision = base.get("decision", "abstain")
    if layer["abstain_recommended"] and decision != "abstain":
        decision = "abstain"
    reasons = sorted(set(base.get("reasons") or [])
                     | {f"reasoning:{f}" for f in layer["flags"]})
    return {**base, "decision": decision, "reasons": reasons,
            "reasoning_layer": {"enabled": True, "flags": layer["flags"],
                                "verified": False},
            "safeguard_layers": list(base.get("safeguard_layers") or [])
            + ["reasoning_downgrade_only"],
            "publication_allowed": False}
