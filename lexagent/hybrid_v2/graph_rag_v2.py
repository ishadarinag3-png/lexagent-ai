"""LexAgent AI — Bounded Multi-Hop Temporal GraphRAG V2 (Drop-in patch for lexagent/legal_rag.py).

Extends PR #49's 1-hop `citation_edges` table with:
- Temporal validity filtering (`valid_from`, `valid_to`, `as_of_date`)
- Bounded multi-hop BFS traversal (`max_hops`, `max_nodes`)
- Strict cycle detection (handles mutual / circular citations without looping)
- Full provenance trail on every hop (`edge_id`, `evidence_chunk_id`, `verified_by`, `source_sha256`)
- Court jurisdiction hierarchy (`SC > own HC > other HC persuasive > District/Trial`)
- Subsequent judicial treatment propagation (`overruled`, `repealed`, `per_incuriam`, `amended`, `distinguished`, `followed`, `unknown_incomplete`)
- Structured answer-generation graph context packager (`build_graph_answer_context`)
"""

from __future__ import annotations

import sqlite3
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

COURT_HIERARCHY_RANK: Dict[str, int] = {
    "SC_CONST_BENCH": 100,
    "SC_FULL_BENCH": 95,
    "SC_DIVISION_BENCH": 90,
    "SC_SINGLE_BENCH": 85,
    "PARLIAMENT_STATUTE": 98,
    "STATE_STATUTE": 80,
    "OWN_HC_FULL_BENCH": 75,
    "OWN_HC_DIVISION_BENCH": 70,
    "OWN_HC_SINGLE_BENCH": 65,
    "OTHER_HC_PERSUASIVE": 45,
    "DISTRICT_TRIAL": 25,
    "ACADEMY_NOTE": 10,
    "UNKNOWN": 0,
}

ADVERSE_TREATMENT_ORDER = ("overrules", "supersedes", "per_incuriam", "amends", "distinguishes", "follows", "affirms")

GRAPH_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS citation_edges_v2 (
    id TEXT PRIMARY KEY,
    from_ref TEXT NOT NULL,
    to_ref TEXT NOT NULL,
    relation TEXT NOT NULL CHECK (relation IN (
        'cites','overrules','distinguishes','follows','affirms',
        'amends','supersedes','per_incuriam','replaces','applies_to_chapter'
    )),
    court_level TEXT NOT NULL DEFAULT 'UNKNOWN',
    jurisdiction TEXT NOT NULL DEFAULT 'India',
    valid_from TEXT NOT NULL DEFAULT '',
    valid_to TEXT NOT NULL DEFAULT '',
    evidence_chunk_id TEXT NOT NULL DEFAULT '',
    source_sha256 TEXT NOT NULL DEFAULT '',
    verified_by TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_cedge_v2_from ON citation_edges_v2(from_ref);
CREATE INDEX IF NOT EXISTS idx_cedge_v2_to ON citation_edges_v2(to_ref);
"""


def jurisdiction_binding_status(edge_jurisdiction: str, edge_court_level: str, target_jurisdiction: str) -> str:
    ej = (edge_jurisdiction or "").strip().lower()
    tj = (target_jurisdiction or "india").strip().lower()
    rank = COURT_HIERARCHY_RANK.get(edge_court_level, 0)
    if rank >= 85 or ej in {"india", "supreme court", "union"}:
        return "binding"
    if ej and tj and (ej in tj or tj in ej):
        return "binding" if rank >= 60 else "persuasive_local"
    if rank >= 40:
        return "persuasive_other_hc"
    return "non_binding_or_unknown"


def _is_edge_temporally_valid(valid_from: str, valid_to: str, as_of_date: str) -> bool:
    if not as_of_date:
        return True
    if valid_from and valid_from > as_of_date:
        return False
    if valid_to and valid_to < as_of_date:
        return False
    return True


@dataclass
class GraphTraversalResult:
    seed_refs: List[str]
    as_of_date: str
    max_hops: int
    nodes: List[Dict[str, Any]] = field(default_factory=list)
    edges: List[Dict[str, Any]] = field(default_factory=list)
    cycles_detected: List[List[str]] = field(default_factory=list)
    treatment_summary: Dict[str, str] = field(default_factory=dict)
    truncated: bool = False


class TemporalCitationGraphV2:
    """Bounded, cycle-safe, provenance-carrying multi-hop GraphRAG store."""

    def __init__(self, conn: Optional[sqlite3.Connection] = None) -> None:
        self.conn = conn or sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(GRAPH_SCHEMA_SQL)

    def add_edge(
        self,
        *,
        edge_id: str,
        from_ref: str,
        to_ref: str,
        relation: str,
        court_level: str = "UNKNOWN",
        jurisdiction: str = "India",
        valid_from: str = "",
        valid_to: str = "",
        evidence_chunk_id: str = "",
        source_sha256: str = "",
        verified_by: str = "",
        notes: str = "",
        created_at: str = "",
    ) -> str:
        self.conn.execute(
            "INSERT OR REPLACE INTO citation_edges_v2 "
            "(id, from_ref, to_ref, relation, court_level, jurisdiction, valid_from, valid_to, "
            "evidence_chunk_id, source_sha256, verified_by, notes, created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                edge_id, from_ref.strip(), to_ref.strip(), relation, court_level, jurisdiction,
                valid_from, valid_to, evidence_chunk_id, source_sha256, verified_by, notes[:400], created_at,
            ),
        )
        return edge_id

    def traverse_multi_hop(
        self,
        seed_refs: Sequence[str],
        *,
        as_of_date: str = "2027-01-01",
        target_jurisdiction: str = "Punjab",
        max_hops: int = 3,
        max_nodes: int = 40,
        direction: str = "both",
    ) -> GraphTraversalResult:
        """Execute bounded multi-hop BFS with strict cycle detection and temporal filtering."""
        seeds = [s.strip() for s in seed_refs if s and s.strip()]
        res = GraphTraversalResult(seed_refs=seeds, as_of_date=as_of_date, max_hops=max_hops)
        visited_nodes: Set[str] = set()
        seen_edge_ids: Set[str] = set()
        queue: deque[Tuple[str, int, List[str]]] = deque()

        for s in seeds:
            if s not in visited_nodes:
                visited_nodes.add(s)
                queue.append((s, 0, [s]))
                res.nodes.append({"ref": s, "hop": 0, "is_seed": True})

        while queue:
            cur_ref, hop, path = queue.popleft()
            if hop >= max_hops:
                continue

            rows: List[sqlite3.Row] = []
            if direction in {"both", "out"}:
                rows.extend(
                    self.conn.execute("SELECT * FROM citation_edges_v2 WHERE from_ref = ?", (cur_ref,)).fetchall()
                )
            if direction in {"both", "in"}:
                rows.extend(
                    self.conn.execute("SELECT * FROM citation_edges_v2 WHERE to_ref = ?", (cur_ref,)).fetchall()
                )

            for r in rows:
                if not _is_edge_temporally_valid(r["valid_from"], r["valid_to"], as_of_date):
                    continue
                nxt = r["to_ref"] if r["from_ref"] == cur_ref else r["from_ref"]
                edge_dir = "outgoing" if r["from_ref"] == cur_ref else "incoming"

                if r["id"] not in seen_edge_ids:
                    seen_edge_ids.add(r["id"])
                    binding = jurisdiction_binding_status(r["jurisdiction"], r["court_level"], target_jurisdiction)
                    res.edges.append({
                        "edge_id": r["id"],
                        "from_ref": r["from_ref"],
                        "to_ref": r["to_ref"],
                        "relation": r["relation"],
                        "direction": edge_dir,
                        "hop": hop + 1,
                        "court_level": r["court_level"],
                        "court_rank": COURT_HIERARCHY_RANK.get(r["court_level"], 0),
                        "jurisdiction": r["jurisdiction"],
                        "binding_status": binding,
                        "valid_from": r["valid_from"],
                        "valid_to": r["valid_to"],
                        "evidence_chunk_id": r["evidence_chunk_id"],
                        "source_sha256": r["source_sha256"],
                        "verified_by": r["verified_by"],
                        "path": [*path, nxt],
                    })

                if nxt in path:
                    cycle = [*path[path.index(nxt) :], nxt]
                    if cycle not in res.cycles_detected:
                        res.cycles_detected.append(cycle)
                    continue

                if nxt in visited_nodes:
                    continue
                if len(visited_nodes) >= max_nodes:
                    res.truncated = True
                    continue
                visited_nodes.add(nxt)
                res.nodes.append({"ref": nxt, "hop": hop + 1, "is_seed": False})
                queue.append((nxt, hop + 1, [*path, nxt]))

        # Summarize subsequent treatment per node from incoming authoritative edges
        for node in res.nodes:
            ref = node["ref"]
            inc = [
                e for e in res.edges
                if e["to_ref"] == ref and e["relation"] in ADVERSE_TREATMENT_ORDER
            ]
            if not inc:
                res.treatment_summary[ref] = "unknown_incomplete"
                continue
            # Prefer binding higher-court treatment over persuasive/lower-court treatment
            inc.sort(key=lambda e: (1 if e["binding_status"] == "binding" else 0, e["court_rank"]), reverse=True)
            rels = {e["relation"] for e in inc}
            chosen = "unknown_incomplete"
            for rel in ADVERSE_TREATMENT_ORDER:
                if rel in rels:
                    chosen = {
                        "overrules": "overruled",
                        "supersedes": "repealed",
                        "per_incuriam": "per_incuriam",
                        "amends": "amended",
                        "distinguishes": "distinguished",
                        "follows": "followed",
                        "affirms": "followed",
                    }[rel]
                    break
            res.treatment_summary[ref] = chosen
        return res

    def build_graph_answer_context(
        self,
        seed_refs: Sequence[str],
        *,
        as_of_date: str = "2027-01-01",
        target_jurisdiction: str = "Punjab",
        max_hops: int = 3,
    ) -> Dict[str, Any]:
        """Package graph provenance directly for grounded answer generation & Stage-2 audit."""
        tr = self.traverse_multi_hop(
            seed_refs,
            as_of_date=as_of_date,
            target_jurisdiction=target_jurisdiction,
            max_hops=max_hops,
        )
        adverse_alerts = [
            e for e in tr.edges
            if e["relation"] in {"overrules", "supersedes", "per_incuriam", "amends", "distinguishes"}
            and e["to_ref"] in set(tr.seed_refs)
        ]
        # Format concise evidence lines for prompt injection into answer generator
        context_lines = [
            f"[{e['edge_id']}] {e['from_ref']} --{e['relation']}--> {e['to_ref']} "
            f"(court={e['court_level']}, binding={e['binding_status']}, valid={e['valid_from'] or 'open'}..{e['valid_to'] or 'open'}, "
            f"sha256={e['source_sha256'][:12] or 'missing'})"
            for e in tr.edges
        ]
        return {
            "seed_refs": tr.seed_refs,
            "as_of_date": tr.as_of_date,
            "max_hops": tr.max_hops,
            "nodes_count": len(tr.nodes),
            "edges_count": len(tr.edges),
            "cycles_detected": tr.cycles_detected,
            "truncated": tr.truncated,
            "treatment_summary": tr.treatment_summary,
            "adverse_alerts": adverse_alerts,
            "context_lines": context_lines,
        }


# --- End-to-End GraphRAG Integration: Retrieval Expansion -> Ranking -> Verification ---

_TREATMENT_RANK_DELTA: Dict[str, float] = {
    "followed": 0.045,
    "amended": -0.015,
    "distinguished": -0.030,
    "per_incuriam": -0.080,
    "repealed": -0.100,
    "overruled": -0.120,
    "unknown_incomplete": 0.0,
}

_ADVERSE_TREATMENTS = {"overruled", "repealed", "per_incuriam"}
_CAUTION_TREATMENTS = {"amended", "distinguished"}


def discover_graph_expanded_refs(
    graph_context: Dict[str, Any],
    existing_refs: Sequence[str],
    *,
    max_expanded: int = 12,
) -> List[str]:
    """Return linked precedent/statute refs discovered by multi-hop traversal not yet retrieved."""
    seen = {r.strip().lower() for r in existing_refs if r and r.strip()}
    discovered: List[str] = []
    # Prioritize adverse/superseding sources first so contradictions are always pulled into evidence
    priority_edges = sorted(
        graph_context.get("adverse_alerts", []),
        key=lambda e: (1 if e.get("binding_status") == "binding" else 0, e.get("court_rank", 0)),
        reverse=True,
    )
    for e in priority_edges:
        cand = str(e.get("from_ref", "")).strip()
        if cand and cand.lower() not in seen:
            seen.add(cand.lower())
            discovered.append(cand)
            if len(discovered) >= max_expanded:
                return discovered

    for ref in graph_context.get("treatment_summary", {}).keys():
        clean = str(ref).strip()
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            discovered.append(clean)
            if len(discovered) >= max_expanded:
                return discovered
    return discovered


def compute_graph_ranking_adjustment(
    chunk: Dict[str, Any],
    graph_context: Dict[str, Any],
) -> Dict[str, Any]:
    """Compute deterministic rank delta and treatment metadata from graph traversal."""
    refs = [str(chunk.get("citation", "")).strip(), str(chunk.get("section_ref", "")).strip()]
    treatment_map = graph_context.get("treatment_summary", {})
    alerts = graph_context.get("adverse_alerts", [])

    matched_ref = ""
    treatment = "unknown_incomplete"
    for r in refs:
        if r and r in treatment_map:
            matched_ref = r
            treatment = treatment_map[r]
            break

    # Check if this chunk itself IS an authoritative overruling/superseding/following source
    is_adverse_authority = any(
        e.get("from_ref") in refs and e.get("relation") in {"overrules", "supersedes", "per_incuriam"}
        for e in alerts
    )
    delta = _TREATMENT_RANK_DELTA.get(treatment, 0.0)
    if is_adverse_authority:
        delta += 0.065  # Surface the superseding/overruling authority above the overruled precedent

    matching_alerts = [
        e for e in alerts
        if e.get("to_ref") in refs
    ]
    return {
        "matched_graph_ref": matched_ref,
        "graph_treatment": treatment,
        "graph_rank_delta": round(delta, 6),
        "is_superseding_authority": is_adverse_authority,
        "adverse_alerts": matching_alerts,
        "requires_adverse_disclosure": treatment in (_ADVERSE_TREATMENTS | _CAUTION_TREATMENTS),
    }


def run_graph_rag_pipeline(
    *,
    graph: TemporalCitationGraphV2,
    seed_chunks: Sequence[Dict[str, Any]],
    chunk_by_ref_fn: Any,
    base_scores: Optional[Dict[str, float]] = None,
    as_of_date: str = "2027-01-01",
    target_jurisdiction: str = "Punjab",
    max_hops: int = 3,
) -> Dict[str, Any]:
    """Execute genuine end-to-end GraphRAG: expand retrieval, rerank evidence, attach provenance.

    Unlike a disconnected graph demo, traversal directly:
    1) Discovers and fetches missing linked/superseding chunks (`expanded_chunks`).
    2) Adjusts candidate ranking (`ranked_evidence`) using hierarchy & subsequent treatment.
    3) Packages `graph_context` for `verify_proposition_evidence(..., graph_context=...)`.
    """
    scores_in = dict(base_scores or {})
    pool: Dict[str, Dict[str, Any]] = {}
    seed_refs: List[str] = []
    for ch in seed_chunks:
        cid = str(ch.get("id") or ch.get("chunk_id") or "")
        if not cid:
            continue
        if ch.get("collection") == "quarantined" or not ch.get("injection_safe", True):
            continue
        pool[cid] = dict(ch)
        scores_in.setdefault(cid, float(ch.get("rerank_score", ch.get("score", 0.5))))
        for ref in (ch.get("citation", ""), ch.get("section_ref", "")):
            r = str(ref).strip()
            if r and r not in seed_refs:
                seed_refs.append(r)

    graph_ctx = graph.build_graph_answer_context(
        seed_refs,
        as_of_date=as_of_date,
        target_jurisdiction=target_jurisdiction,
        max_hops=max_hops,
    )

    expanded_refs = discover_graph_expanded_refs(graph_ctx, seed_refs)
    expanded_chunk_ids: List[str] = []
    for ref in expanded_refs:
        fetched = chunk_by_ref_fn(ref) if callable(chunk_by_ref_fn) else []
        if not fetched:
            continue
        items = fetched if isinstance(fetched, (list, tuple)) else [fetched]
        for fch in items:
            if not fch:
                continue
            if fch.get("collection") == "quarantined" or not fch.get("injection_safe", True):
                continue
            cid = str(fch.get("id") or fch.get("chunk_id") or "")
            if cid and cid not in pool:
                pool[cid] = dict(fch)
                scores_in[cid] = float(fch.get("rerank_score", 0.48))
                expanded_chunk_ids.append(cid)

    # Keep original seed_refs for traversal so cycle detection and hop depths remain accurate
    # Only compute extra context for any expanded ref that wasn't already inside treatment_summary
    extra_refs = [
        r for cid in expanded_chunk_ids
        for r in (str(pool[cid].get("citation", "")).strip(), str(pool[cid].get("section_ref", "")).strip())
        if r and r not in graph_ctx.get("treatment_summary", {})
    ]
    if extra_refs:
        extra_ctx = graph.build_graph_answer_context(
            extra_refs,
            as_of_date=as_of_date,
            target_jurisdiction=target_jurisdiction,
            max_hops=max_hops,
        )
        for k, v in extra_ctx.get("treatment_summary", {}).items():
            graph_ctx["treatment_summary"].setdefault(k, v)
        seen_eids = {e.get("edge_id") for e in graph_ctx.get("adverse_alerts", [])}
        for e in extra_ctx.get("adverse_alerts", []):
            if e.get("edge_id") not in seen_eids:
                graph_ctx["adverse_alerts"].append(e)
                seen_eids.add(e.get("edge_id"))

    # Anchor binding superseding/overruling chunks relative to the authority they overrule
    ref_to_score: Dict[str, float] = {}
    for cid, ch in pool.items():
        if cid in set(expanded_chunk_ids):
            continue
        sc = float(scores_in.get(cid, 0.5))
        for r in (str(ch.get("citation", "")).strip(), str(ch.get("section_ref", "")).strip()):
            if r:
                ref_to_score[r] = max(ref_to_score.get(r, 0.0), sc)
    for e in graph_ctx.get("adverse_alerts", []):
        if e.get("relation") in {"overrules", "supersedes", "per_incuriam"} and e.get("binding_status") == "binding":
            target_sc = ref_to_score.get(str(e.get("to_ref", "")).strip(), 0.0)
            from_ref = str(e.get("from_ref", "")).strip()
            if target_sc > 0:
                for cid in expanded_chunk_ids:
                    ch = pool[cid]
                    if from_ref in (str(ch.get("citation", "")).strip(), str(ch.get("section_ref", "")).strip()):
                        scores_in[cid] = max(scores_in.get(cid, 0.48), target_sc)

    baseline_order = sorted(
        (cid for cid in pool if cid not in set(expanded_chunk_ids)),
        key=lambda cid: scores_in.get(cid, 0.0),
        reverse=True,
    )

    ranked_evidence: List[Dict[str, Any]] = []
    for cid, ch in pool.items():
        adj = compute_graph_ranking_adjustment(ch, graph_ctx)
        base_sc = round(float(scores_in.get(cid, 0.0)), 6)
        final_sc = round(base_sc + adj["graph_rank_delta"], 6)
        enriched = dict(ch)
        enriched.update({
            "id": cid,
            "baseline_score": base_sc,
            "graph_rank_delta": adj["graph_rank_delta"],
            "graph_adjusted_score": final_sc,
            "graph_treatment": adj["graph_treatment"],
            "is_superseding_authority": adj["is_superseding_authority"],
            "graph_adverse_alerts": adj["adverse_alerts"],
            "retrieved_via_graph": cid in set(expanded_chunk_ids),
        })
        ranked_evidence.append(enriched)

    ranked_evidence.sort(key=lambda item: (-item["graph_adjusted_score"], item["id"]))
    graph_order = [item["id"] for item in ranked_evidence]
    return {
        "ranked_evidence": ranked_evidence,
        "expanded_chunk_ids": expanded_chunk_ids,
        "graph_context": graph_ctx,
        "baseline_order": baseline_order,
        "graph_order": graph_order,
        "ranking_changed": baseline_order != [cid for cid in graph_order if cid in set(baseline_order)],
        "retrieval_expanded": len(expanded_chunk_ids) > 0,
    }

