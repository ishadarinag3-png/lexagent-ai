"""Sprint 13 Lane A: evidence-linked advanced legal graph (stdlib only).

Extends, does not duplicate, the existing graph stack:

* :mod:`lexagent.legal_graph` -- SQLite ``legal_graph_nodes/edges``,
  judicial-voice treatment classification, bounded BFS, subsequent
  treatment.  This module is an in-memory, adapter-fed layer over that
  data (and over legacy ``citation_edges`` rows and the Sprint06-08
  graph JSON artefacts); it writes nothing to any database.
* :mod:`lexagent.graph_sprint07` / ``graph_sprint08`` -- verified vs
  candidate retrieval pairs and family decays.  Candidate edges here
  keep exactly that status: labelled, excluded by default, usable only
  in an explicitly requested sensitivity pass.
* :mod:`lexagent.runtime_pipeline` -- selective graph routing.  The
  activation decision here is a superset and can merge a base decision
  from ``graph_route_decision`` without ever downgrading it.

Patterns adapted (algorithms/data-models only, no dependency, no LLM
extraction; see docs/SPRINT13-GRAPH-REASONING.md for the exact
dependency/interface requirements of each source project):

* HippoRAG -- Personalized PageRank seeded by retrieval hits.
* LightRAG -- dual-level (entity/theme) routing, incremental updates.
* Microsoft GraphRAG -- local vs global search taxonomy only.
* Graphiti -- bi-temporal validity windows + provenance episodes.
* NetworkX -- adjacency/BFS/PPR algorithms reimplemented in stdlib.

Invariants (inherited, non-negotiable):

* Treatment is never inferred from citation existence.  A verified
  treatment edge requires evidence (text, or URL + provenance).
* Authenticated/verified edges only by default; candidate/unverified
  edges are labelled and never determine treatment/temporal status.
* Authority comes from court hierarchy/bench/jurisdiction only --
  NEVER from connectivity/degree/PageRank.
* Absence of verified evidence => ``unknown_incomplete``, never an
  assumption of good law or of a provision being in force.
* ``publication_allowed`` is ``False`` on every result.  Strict Rs.0,
  offline, deterministic, no live/paid API.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import defaultdict, deque
from datetime import date
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from lexagent.legal_graph import (
    GRAPH_RELATIONS, TREATMENT_RELATIONS, VERIFIED_TREATMENT_RELATIONS,
)

__all__ = [
    "ADVANCED_RELATIONS",
    "CLASSIFICATIONS",
    "AdvancedLegalGraph",
    "authority_score",
    "court_level",
    "graph_activation_decision",
    "temporal_status_from_events",
]

# Existing relations plus the typed relations the capability-gap audit
# found missing (commencement, proviso, read-with, larger-bench, ...).
ADVANCED_RELATIONS = tuple(dict.fromkeys(GRAPH_RELATIONS + (
    "commences_on", "notified_by", "proviso_to", "explains",
    "schedule_of", "read_with", "subject_to", "notwithstanding",
    "appeal_from", "referred_to_larger_bench", "bench_of",
    "cross_reference", "same_section_sibling", "same_article_sibling",
    "successor_of", "predecessor_of", "saving_for", "applies_in",
    "decided_in", "retrieval_pair",
)))

CLASSIFICATIONS = ("verified", "candidate", "unverified")
_CLASS_ALIASES = {
    "verified": "verified", "authenticated": "verified",
    "candidate": "candidate", "unverified": "unverified",
    "": "unverified",
}
_TEMPORAL_RELATIONS = ("commences_on", "amends", "repeals",
                       "supersedes", "saving_for")
_MAX_DEPTH = 6


def _norm_class(value: Any) -> str:
    key = str(value or "").strip().lower()
    if key not in _CLASS_ALIASES:
        raise ValueError(f"Unknown classification {value!r}.")
    return _CLASS_ALIASES[key]


def _valid_date(value: Any, field: str) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    try:
        date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"{field} must be ISO YYYY-MM-DD or empty, got {text!r}.")
    return text


def _hash(payload: Dict[str, Any]) -> str:
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _in_window(valid_from: str, valid_to: str, as_of: Optional[str]) -> bool:
    if not as_of:
        return True
    if valid_from and as_of < valid_from:
        return False
    if valid_to and as_of > valid_to:
        return False
    return True


# ------------------------------------------------------------ authority
# Court hierarchy weights.  Connectivity plays no part anywhere here.
_COURT_WEIGHTS = {
    "constitution": 1.0, "supreme_court": 1.0, "statute": 0.92,
    "high_court": 0.80, "tribunal": 0.50, "district_court": 0.48,
    "magistrate": 0.36, "unknown": 0.40,
}
_COURT_PATTERNS = (
    ("constitution", r"\bconstitution\b"),
    ("supreme_court", r"\bsupreme court\b|\bINSC\b|\bAIR \d{4} SC\b"),
    ("high_court", r"\bhigh court\b"),
    ("tribunal", r"\btribunal\b"),
    ("district_court", r"\bdistrict (?:and sessions )?court\b|\bsessions court\b"),
    ("magistrate", r"\bmagistrate\b"),
)


def court_level(node: Dict[str, Any]) -> str:
    """Deterministic court/statute level from explicit fields, else text."""
    explicit = str(node.get("court_level") or node.get("court") or "").lower()
    for level in _COURT_WEIGHTS:
        if explicit == level or explicit.replace(" ", "_") == level:
            return level
    if str(node.get("node_type") or "") in ("statute", "section", "rule",
                                            "order", "amendment"):
        return "statute"
    hay = " ".join(str(node.get(k) or "") for k in
                   ("court", "label", "ref", "jurisdiction"))
    for level, pat in _COURT_PATTERNS:
        if re.search(pat, hay, re.I):
            return level
    return "unknown"


def _bench_factor(bench_size: Optional[int]) -> float:
    if not bench_size:
        return 0.90  # unknown bench: labelled, not assumed large
    if bench_size >= 5:
        return 1.0
    if bench_size >= 3:
        return 0.96
    if bench_size == 2:
        return 0.92
    return 0.86


def authority_score(node: Dict[str, Any],
                    jurisdiction: Optional[str] = None) -> Dict[str, Any]:
    """Authority from hierarchy x bench x jurisdiction.  Never degree.

    ``node`` keys used: court/court_level, bench_size, jurisdiction,
    node_type, label, ref.  A High Court of another jurisdiction is
    persuasive only (factor 0.60); the Supreme Court / Constitution /
    central statute bind all-India (factor 1.0); unknown jurisdiction
    is discounted and labelled, never assumed binding.
    """
    level = court_level(node)
    base = _COURT_WEIGHTS[level]
    bench = node.get("bench_size")
    bench = int(bench) if bench else None
    bf = _bench_factor(bench) if level in (
        "supreme_court", "high_court", "district_court", "tribunal") else 1.0
    node_jur = str(node.get("jurisdiction") or "").strip()
    if level in ("constitution", "supreme_court", "statute") or not jurisdiction:
        jf, jnote = 1.0, "all_india_or_no_forum_given"
    elif not node_jur:
        jf, jnote = 0.85, "jurisdiction_unknown_discounted"
    elif node_jur.lower() in (jurisdiction.lower(), "india", "all india"):
        jf, jnote = 1.0, "same_jurisdiction"
    else:
        jf, jnote = 0.60, "other_jurisdiction_persuasive_only"
    return {
        "ref": node.get("ref", ""), "court_level": level,
        "hierarchy_weight": base, "bench_size": bench,
        "bench_factor": bf, "jurisdiction": node_jur,
        "jurisdiction_factor": jf, "jurisdiction_note": jnote,
        "score": round(base * bf * jf, 6),
        "connectivity_used": False,
        "basis": "court_hierarchy_bench_jurisdiction_only",
        "publication_allowed": False,
    }


# ------------------------------------------------------- temporal core
def temporal_status_from_events(events: Sequence[Dict[str, Any]],
                                on_date: str,
                                node_window: Tuple[str, str] = ("", "")
                                ) -> Dict[str, Any]:
    """Commencement/amendment/repeal applicability on a date.

    ``events``: dicts with relation in commences_on/amends/repeals/
    supersedes/saving_for, classification, valid_from (effective date),
    evidence fields.  Only verified events determine status; candidate
    events are returned labelled.  Unknown commencement is reported as
    unknown -- a provision is never assumed in force.
    """
    _valid_date(on_date, "on_date")
    if not on_date:
        raise ValueError("on_date is required.")
    verified = [e for e in events if e.get("classification") == "verified"]
    excluded = [e for e in events if e.get("classification") != "verified"]
    eff_from, eff_to = node_window
    basis: List[Dict[str, Any]] = []
    status, reason = "unknown_incomplete", "no_verified_temporal_evidence"
    repeals = [e for e in verified if e["relation"] in ("repeals", "supersedes")
               and e.get("valid_from") and e["valid_from"] <= on_date]
    savings = [e for e in verified if e["relation"] == "saving_for"
               and (not e.get("valid_from") or e["valid_from"] <= on_date)]
    commenced = [e for e in verified if e["relation"] == "commences_on"
                 and e.get("valid_from") and e["valid_from"] <= on_date]
    future_commence = [e for e in verified if e["relation"] == "commences_on"
                       and e.get("valid_from") and e["valid_from"] > on_date]
    amendments = [e for e in verified if e["relation"] == "amends"
                  and e.get("valid_from") and e["valid_from"] <= on_date]
    if eff_from and on_date < eff_from:
        status, reason = "not_yet_in_force", "before_recorded_effective_from"
    elif eff_to and on_date > eff_to:
        status, reason = "no_longer_in_force", "after_recorded_effective_to"
    elif repeals and not savings:
        status, reason = "repealed_or_superseded", "verified_repeal_effective"
        basis = repeals
    elif repeals and savings:
        status, reason = "repealed_with_saving", "verified_repeal_and_saving"
        basis = repeals + savings
    elif future_commence and not commenced and not eff_from:
        status, reason = "not_yet_in_force", "commencement_after_date"
        basis = future_commence
    elif commenced or (eff_from and eff_from <= on_date):
        basis = commenced + amendments
        if amendments:
            status = "in_force_as_amended"
            reason = "verified_commencement_and_amendment_effective"
        else:
            status, reason = "in_force", "verified_commencement_effective"
    elif amendments:
        # Amendment effective but commencement unproven: do not assume.
        status = "unknown_incomplete"
        reason = "amendment_effective_but_commencement_unverified"
        basis = amendments
    return {
        "on_date": on_date, "status": status, "reason": reason,
        "basis_edges": basis,
        "amendments_effective": amendments,
        "candidate_or_unverified_excluded": excluded,
        "assumed_in_force": False,
        "publication_allowed": False,
    }


# ---------------------------------------------------------------- graph
class AdvancedLegalGraph:
    """In-memory evidence-linked graph with incremental, idempotent adds.

    Node dict keys: ref, node_type, label, jurisdiction, court,
    court_level, bench_size, decision_date, effective_from/to, meta.
    Edge dict keys: from_ref, to_ref, relation, classification,
    evidence_text, evidence_chunk_id, evidence_url, provenance,
    source_id, anchor, confidence, valid_from, valid_to, recorded_at,
    relation_family, meta.  ``valid_from/valid_to`` are the Graphiti-
    style validity window; ``effective_from/to`` are accepted aliases.
    """

    def __init__(self) -> None:
        self.nodes: Dict[str, Dict[str, Any]] = {}
        self.edges: Dict[str, Dict[str, Any]] = {}  # edge_hash -> edge
        self._out: Dict[str, set] = defaultdict(set)
        self._in: Dict[str, set] = defaultdict(set)

    # -- incremental indexing (LightRAG pattern, deterministic) -------
    def add_node(self, ref: str, **fields: Any) -> Dict[str, Any]:
        ref = str(ref or "").strip()
        if not ref:
            raise ValueError("Node ref must be non-empty.")
        fields = {k: v for k, v in fields.items() if v not in (None, "", {})}
        for f in ("effective_from", "effective_to", "decision_date"):
            if f in fields:
                fields[f] = _valid_date(fields[f], f)
        existing = self.nodes.get(ref)
        if existing is None:
            node = {"ref": ref, "node_type": "unknown", "label": ref,
                    "jurisdiction": "", "court": "", "bench_size": None,
                    "meta": {}}
            node.update(fields)
            node["node_hash"] = _hash({k: node[k] for k in sorted(node)
                                       if k != "node_hash"})
            self.nodes[ref] = node
            return {"ref": ref, "created": True,
                    "node_hash": node["node_hash"],
                    "publication_allowed": False}
        changed = False
        for k, v in fields.items():
            if k == "meta":
                merged = {**existing.get("meta", {}), **v}
                if merged != existing.get("meta"):
                    existing["meta"] = merged
                    changed = True
            elif existing.get(k) in (None, "", "unknown") and v not in (None, ""):
                existing[k] = v
                changed = True
        if changed:
            existing["node_hash"] = _hash(
                {k: existing[k] for k in sorted(existing) if k != "node_hash"})
        return {"ref": ref, "created": False, "changed": changed,
                "node_hash": existing["node_hash"],
                "publication_allowed": False}

    def add_edge(self, from_ref: str, to_ref: str, relation: str,
                 **fields: Any) -> Dict[str, Any]:
        relation = str(relation or "").strip()
        if not re.fullmatch(r"[a-z][a-z0-9_]*", relation):
            raise ValueError(f"Unknown relation {relation!r}.")
        classification = _norm_class(fields.pop("classification", "unverified"))
        evidence_text = str(fields.get("evidence_text") or "").strip()
        evidence_url = str(fields.get("evidence_url") or "").strip()
        provenance = str(fields.get("provenance") or "").strip()
        if (classification == "verified"
                and relation in VERIFIED_TREATMENT_RELATIONS
                and not evidence_text
                and not (evidence_url and provenance)):
            raise ValueError(
                f"Verified '{relation}' edge requires evidence_text or "
                "evidence_url+provenance; treatment is never inferred "
                "from citation existence alone.")
        if (classification == "verified"
                and relation in _TEMPORAL_RELATIONS + ("supersedes",)
                and not (evidence_text or evidence_url or provenance)):
            raise ValueError(
                f"Verified '{relation}' edge requires evidence or "
                "provenance; temporal effect is never assumed.")
        valid_from = _valid_date(fields.pop("valid_from", "")
                                 or fields.pop("effective_from", ""),
                                 "valid_from")
        valid_to = _valid_date(fields.pop("valid_to", "")
                               or fields.pop("effective_to", ""), "valid_to")
        if valid_from and valid_to and valid_from > valid_to:
            raise ValueError("valid_from must be <= valid_to.")
        self.add_node(from_ref, **(fields.pop("from_node", {}) or {}))
        self.add_node(to_ref, **(fields.pop("to_node", {}) or {}))
        edge = {
            "from_ref": str(from_ref).strip(), "to_ref": str(to_ref).strip(),
            "relation": relation, "classification": classification,
            "evidence_text": evidence_text[:2000],
            "evidence_chunk_id": str(fields.get("evidence_chunk_id") or ""),
            "evidence_url": evidence_url, "provenance": provenance,
            "source_id": str(fields.get("source_id") or ""),
            "anchor": str(fields.get("anchor") or ""),
            "confidence": fields.get("confidence"),
            "valid_from": valid_from, "valid_to": valid_to,
            "recorded_at": str(fields.get("recorded_at") or ""),
            "relation_family": str(fields.get("relation_family") or ""),
            "meta": dict(fields.get("meta") or {}),
        }
        edge["edge_hash"] = _hash({k: edge[k] for k in sorted(edge)})
        edge["edge_id"] = "adv_" + edge["edge_hash"][:16]
        if edge["edge_hash"] in self.edges:
            return {**self.edges[edge["edge_hash"]], "created": False,
                    "publication_allowed": False}
        self.edges[edge["edge_hash"]] = edge
        self._out[edge["from_ref"]].add(edge["edge_hash"])
        self._in[edge["to_ref"]].add(edge["edge_hash"])
        return {**edge, "created": True, "publication_allowed": False}

    def add_edges(self, edges: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
        """Incremental bulk add; re-adding identical edges is a no-op."""
        added = duplicates = 0
        for raw in edges:
            e = dict(raw)
            result = self.add_edge(
                e.pop("from_ref", e.pop("from", "")),
                e.pop("to_ref", e.pop("to", "")),
                e.pop("relation", ""), **e)
            added += bool(result["created"])
            duplicates += not result["created"]
        return {"added": added, "duplicates": duplicates,
                "total_edges": len(self.edges),
                "total_nodes": len(self.nodes),
                "graph_hash": self.graph_hash(),
                "publication_allowed": False}

    def graph_hash(self) -> str:
        return _hash({"nodes": sorted(n["node_hash"]
                                      for n in self.nodes.values()),
                      "edges": sorted(self.edges)})

    def snapshot(self) -> Dict[str, Any]:
        return {"nodes": [dict(n) for n in self.nodes.values()],
                "edges": [dict(e) for e in self.edges.values()],
                "graph_hash": self.graph_hash(),
                "publication_allowed": False}

    # -- adapters over existing structures -----------------------------
    @classmethod
    def from_edge_dicts(cls, edges: Iterable[Dict[str, Any]],
                        nodes: Iterable[Dict[str, Any]] = ()
                        ) -> "AdvancedLegalGraph":
        g = cls()
        for n in nodes:
            n = dict(n)
            g.add_node(n.pop("ref", n.pop("id", "")), **n)
        g.add_edges(edges)
        return g

    @classmethod
    def from_graph_json(cls, data: Dict[str, Any]) -> "AdvancedLegalGraph":
        """Sprint06/07/08 artefact shape: edges/new_edges_*/pairs.

        ``status`` verified/candidate maps to classification; retrieval
        pairs become ``retrieval_pair`` edges labelled in meta -- they
        are a doc-mapping for retrieval, never a legal relation.
        """
        g = cls()
        raw_edges: List[Dict[str, Any]] = []
        for key, value in data.items():
            if key == "edges" or key.startswith("new_edges"):
                raw_edges.extend(value or [])
        for e in raw_edges:
            g.add_edge(e.get("from", ""), e.get("to", ""),
                       e.get("relation", "references"),
                       classification=e.get("status", "unverified"),
                       evidence_url=e.get("evidence_url", ""),
                       provenance=e.get("provenance", ""),
                       source_id=e.get("source_id", ""),
                       anchor=e.get("anchor", ""),
                       relation_family=e.get("relation_family", ""),
                       meta={"artefact_edge_id": e.get("edge_id", ""),
                             "qualifier": e.get("qualifier", "")})
        for p in data.get("retrieval_doc_pairs", []) or []:
            g.add_edge(p.get("from_doc", ""), p.get("to_doc", ""),
                       "retrieval_pair",
                       classification=p.get("status", "unverified"),
                       provenance="retrieval_doc_pair mapping; not a "
                                  "legal relation, no treatment inferred",
                       relation_family=p.get("family", ""),
                       meta={"artefact_edge_id": p.get("edge_id", ""),
                             "mapping": p.get("mapping", ""),
                             "retrieval_only": True})
        return g

    @classmethod
    def from_citation_edges(cls, rows: Iterable[Dict[str, Any]]
                            ) -> "AdvancedLegalGraph":
        """Legacy ``citation_edges`` rows: verified_by is the only
        authentication signal the legacy table carries."""
        g = cls()
        for r in rows:
            verified = bool(str(r.get("verified_by") or "").strip())
            g.add_edge(r.get("from_ref", ""), r.get("to_ref", ""),
                       r.get("relation", "cites"),
                       classification="verified" if verified else "unverified",
                       evidence_chunk_id=r.get("evidence_chunk_id", ""),
                       provenance=str(r.get("notes") or ""),
                       meta={"verified_by": r.get("verified_by", ""),
                             "legacy_citation_edge_id": r.get("id", "")})
        return g

    @classmethod
    def from_legal_graph(cls, graph: Any) -> "AdvancedLegalGraph":
        """Adapter over lexagent.legal_graph.LegalGraph (duck-typed DB)."""
        g = cls()
        for row in graph.db.query_all("SELECT * FROM legal_graph_nodes"):
            meta = {}
            try:
                meta = json.loads(row.get("meta_json") or "{}")
            except (TypeError, ValueError):
                meta = {}
            g.add_node(row["id"], node_type=row.get("node_type", "unknown"),
                       label=row.get("label", ""),
                       jurisdiction=row.get("jurisdiction", ""),
                       effective_from=row.get("effective_from", ""),
                       effective_to=row.get("effective_to", ""), meta=meta)
        for row in graph.db.query_all("SELECT * FROM legal_graph_edges"):
            g.add_edge(row["from_ref"], row["to_ref"], row["relation"],
                       classification=row.get("classification", "unverified"),
                       evidence_text=row.get("evidence_text", ""),
                       evidence_chunk_id=row.get("evidence_chunk_id", ""),
                       provenance=row.get("provenance", ""),
                       confidence=row.get("confidence"),
                       valid_from=row.get("effective_from", ""),
                       valid_to=row.get("effective_to", ""),
                       meta={"extractor": row.get("extractor", "")})
        return g

    # -- traversal ------------------------------------------------------
    def _neighbours(self, ref: str, direction: str) -> List[Dict[str, Any]]:
        hashes: set = set()
        if direction in ("out", "both"):
            hashes |= self._out.get(ref, set())
        if direction in ("in", "both"):
            hashes |= self._in.get(ref, set())
        return sorted((self.edges[h] for h in hashes),
                      key=lambda e: (e["relation"], e["from_ref"],
                                     e["to_ref"], e["edge_hash"]))

    @staticmethod
    def _step(edge: Dict[str, Any]) -> Dict[str, Any]:
        return {"from_ref": edge["from_ref"], "to_ref": edge["to_ref"],
                "relation": edge["relation"],
                "classification": edge["classification"],
                "candidate": edge["classification"] != "verified",
                "evidence_text": edge["evidence_text"],
                "evidence_chunk_id": edge["evidence_chunk_id"],
                "evidence_url": edge["evidence_url"],
                "provenance": edge["provenance"],
                "source_id": edge["source_id"], "anchor": edge["anchor"],
                "valid_from": edge["valid_from"],
                "valid_to": edge["valid_to"],
                "edge_id": edge["edge_id"]}

    def multi_hop(self, start_ref: str, *, max_depth: int = 3,
                  max_nodes: int = 100, direction: str = "both",
                  relations: Optional[Sequence[str]] = None,
                  include_candidate: bool = False,
                  jurisdiction: Optional[str] = None,
                  as_of: Optional[str] = None) -> Dict[str, Any]:
        """Evidence-linked BFS; verified edges only unless requested.

        Every reached node carries its full explainable path (steps with
        evidence/provenance).  Candidate steps, when explicitly
        included, label the whole path ``contains_candidate``.
        """
        if direction not in ("out", "in", "both"):
            raise ValueError(f"Unknown direction {direction!r}.")
        if as_of:
            _valid_date(as_of, "as_of")
        depth_cap = max(0, min(int(max_depth), _MAX_DEPTH))
        start = str(start_ref).strip()
        visited: Dict[str, Dict[str, Any]] = {start: {
            "ref": start, "depth": 0, "path_refs": [start], "steps": [],
            "contains_candidate": False}}
        queue: deque = deque([start])
        excluded_candidate = excluded_jurisdiction = 0
        truncated = False
        while queue:
            current = queue.popleft()
            depth = visited[current]["depth"]
            if depth >= depth_cap:
                continue
            for edge in self._neighbours(current, direction):
                if relations and edge["relation"] not in relations:
                    continue
                if edge["classification"] != "verified" and not include_candidate:
                    excluded_candidate += 1
                    continue
                if not _in_window(edge["valid_from"], edge["valid_to"], as_of):
                    continue
                neighbour = (edge["to_ref"] if edge["from_ref"] == current
                             else edge["from_ref"])
                if neighbour in visited:
                    continue
                node = self.nodes.get(neighbour, {})
                node_jur = str(node.get("jurisdiction") or "")
                if (jurisdiction and node_jur and node_jur.lower() not in
                        (jurisdiction.lower(), "india", "all india")):
                    excluded_jurisdiction += 1
                    continue
                if len(visited) >= max(1, int(max_nodes)):
                    truncated = True
                    continue
                steps = visited[current]["steps"] + [self._step(edge)]
                visited[neighbour] = {
                    "ref": neighbour, "depth": depth + 1,
                    "path_refs": visited[current]["path_refs"] + [neighbour],
                    "steps": steps,
                    "contains_candidate": any(s["candidate"] for s in steps),
                    "authority": authority_score(
                        node or {"ref": neighbour}, jurisdiction),
                }
                queue.append(neighbour)
        return {"start_ref": start, "nodes": list(visited.values()),
                "include_candidate": include_candidate,
                "excluded_candidate_edges": excluded_candidate,
                "excluded_other_jurisdiction": excluded_jurisdiction,
                "truncated": truncated, "max_depth": depth_cap,
                "publication_allowed": False}

    def explain_path(self, start_ref: str, target_ref: str, **kw: Any
                     ) -> Dict[str, Any]:
        """Shortest verified evidence path; candidate-only is labelled."""
        result = self.multi_hop(start_ref, **kw)
        for node in result["nodes"]:
            if node["ref"] == target_ref:
                return {"found": True, "verified_path": True, **node,
                        "explanation": " -> ".join(
                            [node["path_refs"][0]] + [
                                f"[{s['relation']}/{s['classification']}] "
                                f"{s['to_ref'] if s['from_ref'] == p else s['from_ref']}"
                                for s, p in zip(node["steps"],
                                                node["path_refs"])]),
                        "publication_allowed": False}
        if not kw.get("include_candidate"):
            cand = self.multi_hop(start_ref, include_candidate=True,
                                  **{k: v for k, v in kw.items()
                                     if k != "include_candidate"})
            for node in cand["nodes"]:
                if node["ref"] == target_ref:
                    return {"found": True, "verified_path": False,
                            "candidate_only_path": True, **node,
                            "explanation": "Path exists only through "
                                           "candidate/unverified edges; "
                                           "not evidence of the relation.",
                            "publication_allowed": False}
        return {"found": False, "verified_path": False,
                "start_ref": start_ref, "target_ref": target_ref,
                "reason": "no_path_within_depth_on_verified_edges",
                "publication_allowed": False}

    # -- HippoRAG pattern: Personalized PageRank (retrieval only) -----
    def personalized_pagerank(self, seeds: Any, *, alpha: float = 0.85,
                              iterations: int = 50,
                              include_candidate: bool = False
                              ) -> Dict[str, float]:
        """PPR over verified edges (both directions, retrieval only).

        ``seeds``: mapping ref->weight or iterable of refs.  Scores are
        a retrieval signal only -- never authority, never treatment.
        Hub damping is intrinsic (mass splits across out-neighbours).
        """
        if isinstance(seeds, dict):
            seed_w = {str(k): float(v) for k, v in seeds.items() if v > 0}
        else:
            seed_w = {str(s): 1.0 for s in seeds}
        total = sum(seed_w.values())
        if not total:
            return {}
        restart = {k: v / total for k, v in seed_w.items()}
        adjacency: Dict[str, List[str]] = defaultdict(list)
        for edge in self.edges.values():
            if edge["classification"] != "verified" and not include_candidate:
                continue
            adjacency[edge["from_ref"]].append(edge["to_ref"])
            adjacency[edge["to_ref"]].append(edge["from_ref"])
        rank = dict(restart)
        for _ in range(max(1, int(iterations))):
            nxt: Dict[str, float] = defaultdict(float)
            for ref, mass in rank.items():
                nxt[ref] += (1.0 - alpha) * restart.get(ref, 0.0)
                nbrs = adjacency.get(ref, [])
                if not nbrs:
                    for s, w in restart.items():
                        nxt[s] += alpha * mass * w
                else:
                    share = alpha * mass / len(nbrs)
                    for n in nbrs:
                        nxt[n] += share
            delta = sum(abs(nxt.get(k, 0.0) - rank.get(k, 0.0))
                        for k in set(nxt) | set(rank))
            rank = dict(nxt)
            if delta < 1e-10:
                break
        return {k: round(v, 8) for k, v in
                sorted(rank.items(), key=lambda kv: (-kv[1], kv[0]))}

    def expand_ranking(self, ranked: Sequence[Tuple[str, float]], *,
                       graph_weight: float = 0.30, alpha: float = 0.85,
                       include_candidate: bool = False, top_seeds: int = 10
                       ) -> List[Tuple[str, float]]:
        """Benchmark-lane fusion: hybrid ranking + PPR graph expansion.

        Seeds are the top-``top_seeds`` ranked refs (weight = their
        score, floored).  Final = max(original, graph_weight *
        top_score * ppr/max_ppr) for graph-reached refs; original
        scores are never reduced.  Candidate edges excluded by default.
        """
        if not ranked:
            return []
        seeds = {ref: max(float(score), 1e-6)
                 for ref, score in ranked[:top_seeds]}
        ppr = self.personalized_pagerank(
            seeds, alpha=alpha, include_candidate=include_candidate)
        if not ppr:
            return [(r, round(float(s), 6)) for r, s in ranked]
        top_score = max(float(s) for _, s in ranked)
        max_ppr = max(ppr.values()) or 1.0
        scores = {r: float(s) for r, s in ranked}
        for ref, mass in ppr.items():
            graph_score = graph_weight * top_score * (mass / max_ppr)
            scores[ref] = max(scores.get(ref, 0.0), graph_score)
        return sorted(((r, round(s, 6)) for r, s in scores.items()),
                      key=lambda x: (-x[1], x[0]))

    # -- treatment / temporal / provenance / contradictions -----------
    def precedent_treatment(self, ref: str, *,
                            jurisdiction: Optional[str] = None,
                            as_of: Optional[str] = None) -> Dict[str, Any]:
        """Subsequent treatment from verified, in-jurisdiction edges only.

        Other-jurisdiction treatment is reported as persuasive-only and
        does not set status; candidate/unverified never sets status.
        """
        incoming = [self.edges[h] for h in self._in.get(ref, set())
                    if self.edges[h]["relation"] in TREATMENT_RELATIONS
                    and _in_window(self.edges[h]["valid_from"],
                                   self.edges[h]["valid_to"], as_of)]
        determining, persuasive, labelled = [], [], []
        for e in sorted(incoming, key=lambda x: x["edge_hash"]):
            if e["classification"] != "verified":
                labelled.append(self._step(e))
                continue
            src = self.nodes.get(e["from_ref"], {})
            src_jur = str(src.get("jurisdiction") or "")
            level = court_level(src or {"ref": e["from_ref"]})
            if (jurisdiction and src_jur and level == "high_court"
                    and src_jur.lower() not in (jurisdiction.lower(),
                                                "india", "all india")):
                persuasive.append(self._step(e))
            else:
                determining.append(e)
        precedence = (("overrules", "overruled"), ("repeals", "repealed"),
                      ("supersedes", "superseded"), ("amends", "amended"),
                      ("distinguishes", "distinguished"),
                      ("follows", "followed"), ("affirms", "followed"))
        rels = {e["relation"] for e in determining}
        status = next((label for rel, label in precedence if rel in rels),
                      "unknown_incomplete")
        return {"ref": ref, "status": status,
                "determining_edges": [self._step(e) for e in determining],
                "persuasive_only_edges": persuasive,
                "candidate_or_unverified_edges": labelled,
                "jurisdiction": jurisdiction or "",
                "note": "Status rests only on verified treatment edges "
                        "with evidence; absence is unknown_incomplete, "
                        "never good law.",
                "publication_allowed": False}

    def statutory_applicability(self, ref: str, on_date: str
                                ) -> Dict[str, Any]:
        node = self.nodes.get(ref, {})
        events = []
        for h in self._in.get(ref, set()) | self._out.get(ref, set()):
            e = self.edges[h]
            if e["relation"] in _TEMPORAL_RELATIONS:
                # Temporal event must target the provision (incoming),
                # except saving_for recorded on the provision itself.
                if e["to_ref"] == ref:
                    events.append({**self._step(e),
                                   "classification": e["classification"]})
        out = temporal_status_from_events(
            events, on_date,
            (str(node.get("effective_from") or ""),
             str(node.get("effective_to") or "")))
        return {"ref": ref, **out}

    def provenance_report(self, ref: Optional[str] = None) -> Dict[str, Any]:
        edges = [e for e in self.edges.values()
                 if ref is None or ref in (e["from_ref"], e["to_ref"])]
        by_class: Dict[str, int] = defaultdict(int)
        missing = []
        for e in edges:
            by_class[e["classification"]] += 1
            gaps = [f for f in ("provenance", "source_id")
                    if not e[f]] + ([] if (e["evidence_text"]
                                           or e["evidence_url"]
                                           or e["evidence_chunk_id"])
                                    else ["evidence"])
            if gaps:
                missing.append({"edge_id": e["edge_id"],
                                "from_ref": e["from_ref"],
                                "to_ref": e["to_ref"],
                                "relation": e["relation"],
                                "classification": e["classification"],
                                "missing": gaps})
        return {"ref": ref or "", "edges": len(edges),
                "by_classification": dict(by_class),
                "edges_missing_provenance": missing,
                "graph_hash": self.graph_hash(),
                "publication_allowed": False}

    def contradictions(self) -> List[Dict[str, Any]]:
        """Verified-edge contradictions; reported, never auto-resolved."""
        out: List[Dict[str, Any]] = []
        verified = [e for e in self.edges.values()
                    if e["classification"] == "verified"]
        by_pair: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
        for e in verified:
            by_pair[(e["from_ref"], e["to_ref"])].append(e)
        opposed = [({"overrules", "follows"}, "overrules_and_follows"),
                   ({"overrules", "affirms"}, "overrules_and_affirms"),
                   ({"amends", "repeals"}, "amends_and_repeals")]
        for (src, dst), edges in sorted(by_pair.items()):
            rels = {e["relation"] for e in edges}
            for pair, kind in opposed:
                if pair <= rels:
                    # amends+repeals only contradict at same effective date
                    if kind == "amends_and_repeals" and len(
                            {e["valid_from"] for e in edges
                             if e["relation"] in pair}) > 1:
                        continue
                    out.append({"kind": kind, "from_ref": src, "to_ref": dst,
                                "edges": [self._step(e) for e in edges
                                          if e["relation"] in pair],
                                "resolution": "human_review_required",
                                "publication_allowed": False})
        for node in self.nodes.values():
            ef, et = node.get("effective_from", ""), node.get("effective_to", "")
            if ef and et and ef > et:
                out.append({"kind": "inverted_node_window",
                            "from_ref": node["ref"], "to_ref": node["ref"],
                            "edges": [], "resolution": "human_review_required",
                            "publication_allowed": False})
        return out

    def authority_ranking(self, refs: Sequence[str],
                          jurisdiction: Optional[str] = None
                          ) -> List[Dict[str, Any]]:
        scored = [authority_score(self.nodes.get(r, {"ref": r}), jurisdiction)
                  for r in refs]
        return sorted(scored, key=lambda a: (-a["score"], a["ref"]))


# ------------------------------------------------- activation decision
_SIGNALS = (
    ("amendment", r"\b(amend\w*|substitut\w*|inserted|omitted|repeal\w*)\b|ਸੋਧ|संशोधन"),
    ("treatment", r"\b(overrul\w*|distinguish\w*|per incuriam|good law|subsequent treatment|followed|affirmed|larger bench|split bench)\b"),
    ("temporal", r"\b(as of|in force|commencement|commences|retrospective|prospective|transitional|saving clause|old law|new code|applicable on|governs on)\b|ਲਾਗੂ|प्रारंभ"),
    ("conflict", r"\b(conflict\w*|contrary|inconsistent|contradictor\w*)\b|ਵਿਰੋਧੀ|विरोधी"),
    ("multi_hop", r"\b(read with|together with|impacted chapters?|which chapters?|cross[- ]reference|chain of|linked provision)\b"),
    ("authority", r"\b(binding|persuasive|precedent|hierarchy|bench strength|which court)\b"),
    ("proviso", r"\b(proviso|exception|provided that|notwithstanding|subject to)\b"),
    ("jurisdiction", r"\b(punjab|haryana|jurisdiction|territorial)\b"),
)
_THEME_RE = re.compile(
    r"\b(doctrine|principles?|scheme|framework|overview|evolution|"
    r"jurisprudence|policy)\b", re.I)
_CITATION_RE = re.compile(
    r"\b(20\d{2}\s+INSC\s+\d+|AIR\s+(?:19|20)\d{2}\s+SC\s+\d+|"
    r"\(\d{4}\)\s+\d+\s+SCC\s+\d+)\b", re.I)
_LEGACY_RE = re.compile(r"\b(IPC|Cr\.?\s*P\.?\s*C\.?|IEA)\b")
_SECTION_RE = re.compile(r"\b(?:section|sec\.?|article|order)\s*[0-9IVXLC]+",
                         re.I)


def graph_activation_decision(query: str, *,
                              seed_refs: Optional[Sequence[str]] = None,
                              base_decision: Optional[Dict[str, Any]] = None
                              ) -> Dict[str, Any]:
    """Query-dependent graph activation (selective, LightRAG dual-level).

    Plain statutory statements stay graph-free (prior graph delta was
    0.0 always-on; selective routing avoids harm).  ``level`` is
    ``low`` (entity-specific) or ``high`` (theme/doctrine, MS GraphRAG
    global-style) -- high level here still returns evidence-linked
    local paths, never an LLM community summary.  A supplied
    ``base_decision`` (runtime_pipeline.graph_route_decision) is merged
    and never downgraded.
    """
    text = query or ""
    reasons = [name for name, pat in _SIGNALS if re.search(pat, text, re.I)]
    if _CITATION_RE.search(text) and "treatment" not in reasons:
        reasons.append("treatment")
    if _LEGACY_RE.search(text) and "temporal" not in reasons:
        reasons.append("temporal")
    if len({m.lower() for m in _SECTION_RE.findall(text)}) >= 2 \
            and "multi_hop" not in reasons:
        reasons.append("multi_hop")
    if base_decision:
        for r in base_decision.get("reasons", []):
            if r not in reasons:
                reasons.append(r)
    use = bool(reasons) or bool(base_decision and base_decision.get("use_graph"))
    if not use:
        mode, depth = "none", 0
    elif "temporal" in reasons:
        mode, depth = "temporal", 2
    elif "treatment" in reasons or "conflict" in reasons:
        mode, depth = "treatment", 3
    elif "multi_hop" in reasons:
        mode, depth = "multi_hop", 3
    else:
        mode, depth = "local", 2
    seeds = list(seed_refs or [])
    if not seeds:
        try:
            from lexagent.legal_graph import extract_references
            seeds = [r["ref"] for r in extract_references(text)]
        except Exception:
            seeds = []
    return {"use_graph": use, "mode": mode,
            "level": "high" if _THEME_RE.search(text) else "low",
            "reasons": reasons, "seed_refs": seeds,
            "suggested_max_depth": depth,
            "include_candidate": False,
            "policy": "selective_sprint13",
            "publication_allowed": False}
