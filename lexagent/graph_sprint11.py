"""Sprint 11 multi-hop verified-only GraphRAG (cycle-safe bounded BFS, max 2 hops).

Builds on Sprint 08's verified graph pairs (zero treatment edges; NEVER infers
judicial treatment from citation alone). Selective activation keeps non-relational
single-section queries untouched so GraphRAG never degrades MRR with neighbour noise.
"""
from __future__ import annotations

from collections import defaultdict, deque
from typing import Any, Dict, List, Sequence, Set, Tuple

from lexagent.graph_sprint07 import FAMILY_DECAY, hop_intent
from lexagent.graph_sprint08 import load_graph08, retrieval_pairs08

MAX_HOPS = 2
HOP_DECAY = {1: 1.0, 2: 0.45}
MULTIHOP_CUES = (
    "read with", "together with", "along with", "chain of", "cross-reference",
    "cross reference", "linked", "connected", "amended by", "substituted by",
    "saving clause", "repeal", "schedule", "also consider", "next provision",
    "ਨਾਲ ਪੜ੍ਹੋ", "ਜੁੜੀ", "ਜੁੜਿਆ", "ਸੋਧ", "ਰੱਦ", "ਅਨੁਸੂਚੀ", "ਅਗਲੀ ਵਿਵਸਥਾ",
    "के साथ पढ़ें", "जुड़ी", "जुड़ा", "संशोधन", "निरसित", "अनुसूची", "अगला प्रावधान",
)
DISALLOWED_FAMILIES = {"treatment"}


def should_expand_multihop(query: str) -> bool:
    q = (query or "").lower()
    return hop_intent(query) or any(cue in q for cue in MULTIHOP_CUES)


def build_adjacency(
    pairs: Sequence[Dict[str, Any]],
) -> Dict[str, List[Tuple[str, Dict[str, Any]]]]:
    """Build undirected retrieval adjacency over verified non-treatment edges only."""
    adj: Dict[str, List[Tuple[str, Dict[str, Any]]]] = defaultdict(list)
    for pair in pairs:
        if pair.get("status") != "verified":
            continue
        fam = str(pair.get("family") or "").lower()
        if fam in DISALLOWED_FAMILIES:
            continue
        src, dst = str(pair.get("from_doc") or ""), str(pair.get("to_doc") or "")
        if not src or not dst or src == dst:
            continue
        adj[src].append((dst, pair))
        adj[dst].append((src, pair))
    return adj


def traverse_multihop(
    seed_docs: Sequence[str],
    pairs: Sequence[Dict[str, Any]],
    *,
    max_hops: int = MAX_HOPS,
    max_nodes: int = 24,
) -> Dict[str, Any]:
    """Cycle-safe bounded BFS returning hop-by-hop paths and skipped cycle counts."""
    eff_hops = max(1, min(3, int(max_hops)))
    adj = build_adjacency(pairs)
    visited: Set[str] = set()
    queue: deque[Tuple[str, int, List[str], List[Dict[str, Any]]]] = deque()
    paths: Dict[str, Dict[str, Any]] = {}
    cycles_skipped = 0

    for seed in seed_docs:
        if seed and seed not in visited:
            visited.add(seed)
            queue.append((seed, 0, [seed], []))

    while queue and len(visited) < max_nodes:
        node, hop, doc_path, edge_path = queue.popleft()
        if hop >= eff_hops:
            continue
        for nbr, pair in adj.get(node, []):
            if nbr in doc_path:
                cycles_skipped += 1
                continue
            next_hop = hop + 1
            next_doc_path = doc_path + [nbr]
            next_edge_path = edge_path + [
                {
                    "edge_id": pair.get("edge_id", ""),
                    "family": pair.get("family", ""),
                    "from_doc": pair.get("from_doc", ""),
                    "to_doc": pair.get("to_doc", ""),
                    "hop": next_hop,
                }
            ]
            if nbr not in paths or next_hop < paths[nbr]["hops"]:
                paths[nbr] = {
                    "doc_id": nbr,
                    "hops": next_hop,
                    "doc_path": next_doc_path,
                    "edge_path": next_edge_path,
                    "families": sorted({e["family"] for e in next_edge_path}),
                }
            if nbr not in visited:
                visited.add(nbr)
                queue.append((nbr, next_hop, next_doc_path, next_edge_path))
            else:
                cycles_skipped += 1

    return {
        "max_hops": eff_hops,
        "reached": sorted(paths.values(), key=lambda x: (x["hops"], x["doc_id"])),
        "cycles_skipped": cycles_skipped,
        "treatment_edges_used": 0,
        "caveat": "Verified non-treatment edges only; judicial treatment is never inferred from citation.",
        "publication_allowed": False,
    }


def expand_graph_multihop(
    ranked: Sequence[Tuple[str, float]],
    query: str,
    pairs: Sequence[Dict[str, Any]],
    *,
    max_hops: int = MAX_HOPS,
    decay_scale: float = 1.0,
    selective: bool = True,
) -> List[Tuple[str, float]]:
    """Selective 2-hop verified-edge expansion over a hybrid ranking.

    When `selective=True` and the query has no relational/multi-hop/temporal/
    amendment intent, returns the exact Hybrid ranking untouched (zero noise).
    """
    if not ranked:
        return list(ranked)
    if selective and not should_expand_multihop(query):
        return [(c, round(float(s), 6)) for c, s in ranked]

    base = {cid: 0.95 - 0.04 * i for i, (cid, _) in enumerate(ranked[:8])}
    scores: Dict[str, float] = {
        cid: base.get(cid, 0.50 - 0.01 * i) for i, (cid, _) in enumerate(ranked)
    }
    adj = build_adjacency(pairs)

    for seed, seed_score in list(base.items()):
        seen: Set[str] = {seed}
        q: deque[Tuple[str, int, float]] = deque([(seed, 0, seed_score)])
        while q:
            node, hop, path_score = q.popleft()
            if hop >= max_hops:
                continue
            for nbr, pair in adj.get(node, []):
                if nbr in seen:
                    continue
                next_hop = hop + 1
                fam_decay = FAMILY_DECAY.get(str(pair.get("family") or ""), 0.85)
                hop_w = HOP_DECAY.get(next_hop, 0.25)
                cand_score = min(0.98, path_score * fam_decay * hop_w * decay_scale)
                if cand_score > scores.get(nbr, 0.0):
                    scores[nbr] = cand_score
                seen.add(nbr)
                q.append((nbr, next_hop, cand_score))

    out = sorted(scores.items(), key=lambda x: (-x[1], x[0]))
    if hop_intent(query):
        anchor = ranked[0][0]
        direct_nbrs = [n for n, _ in dict.fromkeys((n, "") for n, _ in adj.get(anchor, [])) if n != anchor and n in scores]
        if direct_nbrs:
            rest = [x for x in out if x[0] not in direct_nbrs]
            ids = [c for c, _ in rest]
            if anchor in ids:
                pos = ids.index(anchor)
                boosted = [(n, round(rest[pos][1] - 0.001 * (i + 1), 6)) for i, n in enumerate(direct_nbrs)]
                out = rest[: pos + 1] + boosted + rest[pos + 1 :]
    return [(c, round(s, 6)) for c, s in out]


def multihop_evidence_pack(query: str, seed_docs: Sequence[str], *, max_hops: int = MAX_HOPS) -> Dict[str, Any]:
    """Return verified 2-hop provenance + blocked destination alerts from Sprint 08 graph."""
    pairs = retrieval_pairs08(include_candidate=False)
    graph = load_graph08()
    traversal = traverse_multihop(seed_docs, pairs, max_hops=max_hops)
    ql = (query or "").lower()
    blocked_alerts = [
        {"destination": b.get("destination", ""), "status": b.get("status", ""), "needed_by_edges": b.get("needed_by_edges", [])}
        for b in graph.get("destination_documents_blocked", [])
        if any(tok in ql for tok in str(b.get("destination", "")).lower().split()[:2] if len(tok) >= 3)
    ]
    return {
        **traversal,
        "seed_docs": list(seed_docs),
        "blocked_destinations_relevant": blocked_alerts,
        "verified_pairs_available": len(pairs),
        "publication_allowed": False,
    }
