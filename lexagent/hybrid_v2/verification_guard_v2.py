"""LexAgent AI — Verification Guard & Agentic Coordinator V2.

Drop-in companion for lexagent/legal_verifier.py and lexagent/legal_agent_bridge.py:
1. Statutory saving-clause awareness (BNSS s.531(2), BNS s.358, BSA s.170; 2024-07-01 cutoff).
2. Proposition-level citation verification with strict abstention when unsupported.
3. Structured Agent-to-Agent (A2A) coordinator with:
   - Selective minimal agent activation
   - Bounded retries & evidence-based self-correction rounds
   - Immutable cryptographic preservation of the original user claim across query rewrites
   - False-premise correction flag without fabricating primary sources
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

CRIMINAL_CUTOFF = "2024-07-01"

_SAVING_RULES: Tuple[Dict[str, Any], ...] = (
    {
        "old_act": "CrPC",
        "new_act": "BNSS",
        "saving_section": "BNSS Section 531(2)",
        "pending_note": "Proceedings, trials, inquiries, applications, or appeals pending immediately before 2024-07-01 continue under CrPC 1973 unless expressly provided otherwise.",
    },
    {
        "old_act": "IPC",
        "new_act": "BNS",
        "saving_section": "BNS Section 358",
        "pending_note": "Offences committed before 2024-07-01 remain governed by IPC 1860 pursuant to BNS s.358 saving clause and Art. 20(1) Constitution of India.",
    },
    {
        "old_act": "IEA",
        "new_act": "BSA",
        "saving_section": "BSA Section 170",
        "pending_note": "Pending proceedings initiated before 2024-07-01 follow BSA s.170 saving provision for evidentiary continuity.",
    },
)

_PENDING_PRE_CUTOFF_RE = re.compile(
    r"\b(?:pending|commenced|registered|instituted|committed|fir\s+dated)\b.{0,50}\b(?:before|prior\s+to)\s+(?:0?1\s*(?:jul|july)\s*2024|2024-07-01|1st\s+july\s+2024)\b|"
    r"\b(?:before|prior\s+to)\s+(?:0?1\s*(?:jul|july)\s*2024|2024-07-01)\b.{0,40}\b(?:pending|trial|appeal|inquiry|offence)\b",
    re.I,
)
_FALSE_PREMISE_RE = re.compile(
    r"\b(?:always\s+applies\s+retrospectively|completely\s+repeals\s+all\s+pending|bns\s+applies\s+to\s+2022|bnss\s+replaced\s+crpc\s+in\s+2020|always\s+guarantees\s+bail)\b",
    re.I,
)
_CLAUSE_SPLIT_RE = re.compile(r"(?<=[.;।])\s+|\s+\band\b\s+(?=[A-Z0-9]|section\b|order\b|article\b|bnss\b|bns\b|bsa\b)", re.I)
_LEGACY_MAP_RE = re.compile(r"\b(IPC|CrPC|IEA|Indian Penal Code|Code of Criminal Procedure|Indian Evidence Act)\b", re.I)
_TERM_RE = re.compile(r"[a-zA-Z0-9\u0900-\u097f\u0a00-\u0a7f]{3,}")
_STOPWORDS = {"the", "and", "for", "with", "that", "this", "from", "under", "into", "will", "shall", "are", "was", "were", "has", "have", "not", "only", "also", "been", "all", "any"}


def _sha256(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _norm_act(raw: str) -> str:
    r = raw.lower()
    if "penal" in r or r == "ipc":
        return "IPC"
    if "criminal procedure" in r or r == "crpc":
        return "CrPC"
    return "IEA"


def check_saving_clause(
    text: str,
    *,
    as_of_date: str = "2027-01-01",
    proceeding_date: str = "",
) -> Dict[str, Any]:
    """Evaluate BNSS s.531(2) / BNS s.358 / BSA s.170 saving-clause applicability."""
    acts = sorted({_norm_act(m.group(0)) for m in _LEGACY_MAP_RE.finditer(text or "")})
    is_pre_cutoff = bool(proceeding_date and proceeding_date < CRIMINAL_CUTOFF) or bool(_PENDING_PRE_CUTOFF_RE.search(text or ""))
    has_false_premise = bool(_FALSE_PREMISE_RE.search(text or ""))

    applicable: List[Dict[str, Any]] = []
    if as_of_date >= CRIMINAL_CUTOFF and acts:
        for rule in _SAVING_RULES:
            if rule["old_act"] in acts:
                applicable.append({
                    **rule,
                    "saved_for_legacy_act": is_pre_cutoff,
                    "status": "saving_clause_applies" if is_pre_cutoff else "requires_transitional_citation",
                })
    return {
        "as_of_date": as_of_date,
        "proceeding_date": proceeding_date or None,
        "cutoff_date": CRIMINAL_CUTOFF,
        "pre_cutoff_or_pending": is_pre_cutoff,
        "false_premise_detected": has_false_premise,
        "legacy_acts_found": acts,
        "saving_clauses": applicable,
    }


def split_into_propositions(claim_text: str) -> List[str]:
    """Split a compound legal claim into atomic verifiable propositions."""
    clean = " ".join((claim_text or "").split()).strip()
    if not clean:
        return []
    parts = [p.strip(" ,;.") for p in _CLAUSE_SPLIT_RE.split(clean) if p and p.strip(" ,;.")]
    return parts if parts else [clean]


def verify_proposition_evidence(
    claim_text: str,
    evidence_chunks: Sequence[Dict[str, Any]],
    *,
    as_of_date: str = "2027-01-01",
    proceeding_date: str = "",
    min_overlap: float = 0.45,
    graph_context: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Verify each atomic proposition independently against primary-source chunks + GraphRAG context.

    Strictly abstains (`abstained_insufficient_evidence`) whenever no primary chunk
    with SHA-256 supports a proposition — never fabricates support.
    When `graph_context` marks a supporting authority as `overruled`, `repealed`, or
    `per_incuriam`, the proposition is downgraded and disclosed (`rejected_superseded_authority`).
    """
    propositions = split_into_propositions(claim_text)
    saving = check_saving_clause(claim_text, as_of_date=as_of_date, proceeding_date=proceeding_date)
    if saving["false_premise_detected"]:
        return {
            "original_claim": claim_text,
            "original_claim_sha256": _sha256(claim_text),
            "overall_status": "rejected_false_premise",
            "saving_analysis": saving,
            "graph_treatment_used": bool(graph_context),
            "propositions": [],
            "adverse_treatment_alerts": [],
            "reason": "Claim asserts a false premise regarding statutory retroactivity/cutoff or automatic entitlement.",
        }

    treatment_map = (graph_context or {}).get("treatment_summary", {})
    all_graph_alerts = (graph_context or {}).get("adverse_alerts", [])

    verified_props: List[Dict[str, Any]] = []
    statuses: List[str] = []
    triggered_alerts: List[Dict[str, Any]] = []

    for prop in propositions:
        p_terms = {t.lower() for t in _TERM_RE.findall(prop) if t.lower() not in _STOPWORDS}
        best_chunk: Optional[Dict[str, Any]] = None
        best_overlap = 0.0
        for ch in evidence_chunks:
            if ch.get("collection") == "quarantined" or not ch.get("injection_safe", True):
                continue
            body = f"{ch.get('citation', '')} {ch.get('section_ref', '')} {ch.get('raw_text', ch.get('text', ''))}"
            c_terms = {t.lower() for t in _TERM_RE.findall(body) if t.lower() not in _STOPWORDS}
            ov = (len(p_terms & c_terms) / len(p_terms)) if p_terms else 0.0
            if ov > best_overlap:
                best_overlap = ov
                best_chunk = ch

        prop_treatment = "unknown_incomplete"
        prop_alerts: List[Dict[str, Any]] = []
        if best_chunk and best_overlap >= min_overlap and best_chunk.get("raw_sha256"):
            refs = [str(best_chunk.get("citation", "")).strip(), str(best_chunk.get("section_ref", "")).strip()]
            # Check GraphRAG subsequent judicial treatment on supporting authority
            if best_chunk.get("graph_treatment") and best_chunk.get("graph_treatment") != "unknown_incomplete":
                prop_treatment = str(best_chunk["graph_treatment"])
            else:
                for r in refs:
                    if r and r in treatment_map:
                        prop_treatment = str(treatment_map[r])
                        break
            prop_alerts = [e for e in all_graph_alerts if e.get("to_ref") in refs]
            triggered_alerts.extend(prop_alerts)

            if prop_treatment in {"overruled", "repealed", "per_incuriam"}:
                st = "disputed_superseded_or_overruled"
            elif prop_treatment in {"amended", "distinguished"}:
                st = "supported_with_treatment_caution"
            else:
                st = "supported_by_primary_span"
        else:
            st = "abstained_insufficient_evidence"

        statuses.append(st)
        has_span = best_chunk is not None and st != "abstained_insufficient_evidence"
        verified_props.append({
            "proposition": prop,
            "status": st,
            "overlap": round(best_overlap, 4),
            "graph_treatment": prop_treatment,
            "adverse_edges": [
                {
                    "edge_id": e.get("edge_id"),
                    "from_ref": e.get("from_ref"),
                    "relation": e.get("relation"),
                    "court_level": e.get("court_level"),
                    "binding_status": e.get("binding_status"),
                    "valid_from": e.get("valid_from"),
                    "source_sha256": e.get("source_sha256"),
                }
                for e in prop_alerts
            ],
            "evidence_chunk_id": best_chunk.get("id") if has_span else None,
            "evidence_sha256": best_chunk.get("raw_sha256") if has_span else None,
            "citation": best_chunk.get("citation", "") if has_span else "",
        })

    if not verified_props:
        overall = "abstained_insufficient_evidence"
    elif any(s == "disputed_superseded_or_overruled" for s in statuses):
        overall = "rejected_superseded_authority"
    elif all(s == "supported_by_primary_span" for s in statuses):
        overall = "verified_all_propositions"
    elif any(s == "supported_with_treatment_caution" for s in statuses):
        overall = "verified_with_adverse_treatment_alert"
    elif any(s == "supported_by_primary_span" for s in statuses):
        overall = "partially_supported_abstain_rest"
    else:
        overall = "abstained_insufficient_evidence"

    # Deduplicate triggered alerts by edge_id
    uniq_alerts: List[Dict[str, Any]] = []
    seen_eids = set()
    for a in triggered_alerts:
        eid = a.get("edge_id")
        if eid and eid not in seen_eids:
            seen_eids.add(eid)
            uniq_alerts.append(a)

    return {
        "original_claim": claim_text,
        "original_claim_sha256": _sha256(claim_text),
        "overall_status": overall,
        "saving_analysis": saving,
        "graph_treatment_used": bool(graph_context),
        "adverse_treatment_alerts": uniq_alerts,
        "propositions": verified_props,
    }


# --- 3. Selective Agent Activation + Bounded Retry + Claim-Preserving A2A ---

@dataclass
class AgentHandoff:
    round_num: int
    from_agent: str
    to_agent: str
    msg_type: str
    original_claim_sha256: str
    query_used: str
    evidence_ids: List[str] = field(default_factory=list)
    graph_nodes: int = 0
    graph_edges: int = 0
    adverse_alerts: int = 0
    status: str = "ok"
    note: str = ""


def select_minimal_agents(claim_text: str) -> List[str]:
    """Activate only the smallest specialist team required for the legal query."""
    t = (claim_text or "").lower()
    agents = ["chief-supervisor", "independent-auditor"]
    if any(k in t for k in ("supreme court", "sci", "insc", "air ", "scc")):
        agents.append("sci-research")
    if any(k in t for k in ("high court", "phhc", "punjab", "haryana", "sangrur")):
        agents.append("phhc-research")
    if any(k in t for k in ("section", "bns", "bnss", "bsa", "ipc", "crpc", "iea", "cpc", "order ", "article", "saving")):
        agents.append("statutory-research")
    if any(k in t for k in ("overruled", "verify", "authentic", "hash", "signature", "pdf")):
        agents.append("judgment-verifier")
    if len(agents) == 2:
        agents.append("rag-engineer")
    return sorted(set(agents))


class AgenticLegalCoordinator:
    """Runs bounded self-correcting verification rounds while keeping original claim immutable."""

    def __init__(self, *, max_retries: int = 2) -> None:
        self.max_retries = max(0, min(max_retries, 3))

    def run(
        self,
        *,
        original_claim: str,
        retrieve_fn: Callable[[str, int], Sequence[Dict[str, Any]]],
        rewrite_fn: Optional[Callable[[str, int, str], str]] = None,
        graph_rag_fn: Optional[Callable[[Sequence[Dict[str, Any]]], Dict[str, Any]]] = None,
        as_of_date: str = "2027-01-01",
        proceeding_date: str = "",
    ) -> Dict[str, Any]:
        orig_sha = _sha256(original_claim)
        active_agents = select_minimal_agents(original_claim)
        handoffs: List[AgentHandoff] = []
        current_query = original_claim
        final_verdict: Dict[str, Any] = {}
        last_graph_meta: Dict[str, Any] = {}

        for round_num in range(0, self.max_retries + 1):
            chunks = list(retrieve_fn(current_query, round_num))
            graph_context: Optional[Dict[str, Any]] = None
            if graph_rag_fn is not None and chunks:
                g_out = graph_rag_fn(chunks)
                chunks = list(g_out.get("ranked_evidence", chunks))
                graph_context = g_out.get("graph_context")
                last_graph_meta = {
                    "retrieval_expanded": bool(g_out.get("retrieval_expanded", False)),
                    "ranking_changed": bool(g_out.get("ranking_changed", False)),
                    "expanded_chunk_ids": list(g_out.get("expanded_chunk_ids", [])),
                    "nodes_count": int((graph_context or {}).get("nodes_count", 0)),
                    "edges_count": int((graph_context or {}).get("edges_count", 0)),
                    "adverse_alerts_count": len((graph_context or {}).get("adverse_alerts", [])),
                }

            verdict = verify_proposition_evidence(
                original_claim,  # STRICT INVARIANT: always verify against IMMUTABLE original_claim!
                chunks,
                as_of_date=as_of_date,
                proceeding_date=proceeding_date,
                graph_context=graph_context,
            )
            assert verdict["original_claim_sha256"] == orig_sha, "Original claim mutated!"
            ev_ids = [str(c.get("id", "")) for c in chunks if c.get("id")]
            handoffs.append(AgentHandoff(
                round_num=round_num,
                from_agent="chief-supervisor",
                to_agent="judgment-verifier" if "judgment-verifier" in active_agents else active_agents[0],
                msg_type="verify_round",
                original_claim_sha256=orig_sha,
                query_used=current_query,
                evidence_ids=ev_ids,
                graph_nodes=int((graph_context or {}).get("nodes_count", 0)),
                graph_edges=int((graph_context or {}).get("edges_count", 0)),
                adverse_alerts=len(verdict.get("adverse_treatment_alerts", [])),
                status=verdict["overall_status"],
            ))
            final_verdict = verdict
            if verdict["overall_status"] in {
                "verified_all_propositions",
                "verified_with_adverse_treatment_alert",
                "rejected_false_premise",
                "rejected_superseded_authority",
            }:
                break
            if round_num < self.max_retries and rewrite_fn is not None:
                candidate_q = rewrite_fn(original_claim, round_num + 1, verdict["overall_status"])
                current_query = candidate_q or original_claim
                handoffs.append(AgentHandoff(
                    round_num=round_num + 1,
                    from_agent="rag-engineer",
                    to_agent="chief-supervisor",
                    msg_type="query_rewrite",
                    original_claim_sha256=orig_sha,
                    query_used=current_query,
                    status="retried_preserving_original_claim",
                ))
            else:
                break

        handoffs.append(AgentHandoff(
            round_num=len(handoffs),
            from_agent="independent-auditor",
            to_agent="chief-supervisor",
            msg_type="final_audit",
            original_claim_sha256=orig_sha,
            query_used=current_query,
            evidence_ids=[p["evidence_chunk_id"] for p in final_verdict.get("propositions", []) if p.get("evidence_chunk_id")],
            graph_nodes=int(last_graph_meta.get("nodes_count", 0)),
            graph_edges=int(last_graph_meta.get("edges_count", 0)),
            adverse_alerts=len(final_verdict.get("adverse_treatment_alerts", [])),
            status=final_verdict["overall_status"],
        ))
        return {
            "original_claim": original_claim,
            "original_claim_sha256": orig_sha,
            "active_agents": active_agents,
            "rounds_used": sum(1 for h in handoffs if h.msg_type == "verify_round"),
            "graph_rag_summary": last_graph_meta,
            "verdict": final_verdict,
            "handoffs": [h.__dict__ for h in handoffs],
        }

