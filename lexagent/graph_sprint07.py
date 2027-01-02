"""Sprint 07 Lane D: GraphRAG delta diagnosis + expansion wrapper.

Strict Rs.0, offline by default, publication_allowed=False, Gate 0 OPEN,
Level A 0. Treatment is never inferred from citation alone; this module
adds no treatment edge and applies no treatment demotion.

Diagnosis (stdlib only, reads frozen Sprint06 artefacts):
    python -m lexagent.graph_sprint07 --diagnose

Full measurement (genuine e5-small dense child via Sprint06 helpers;
tunes fusion/traversal on the 36 dev queries ONLY, then measures the
authentic 156 eval exactly once with the dev-chosen parameters):
    python -m lexagent.graph_sprint07 --measure

The Sprint06 corpus/queries/graph are never modified. Sprint07 graph
data lives in data/graph_sprint07/; candidate edges are excluded from
the verified Hybrid+Graph system and reported only as a labelled
sensitivity row.
"""
from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

REPO = Path(__file__).resolve().parent.parent
DATA06 = REPO / "data" / "benchmark_auth_sprint06"
GRAPH06 = REPO / "data" / "graph_sprint06" / "graph_sprint06.json"
GRAPH07 = REPO / "data" / "graph_sprint07" / "graph_sprint07.json"
RESULTS07 = REPO / "data" / "graph_sprint07" / "results_sprint07.json"

FAMILY_DECAY = {"citation": 0.92, "saving": 0.92, "amendment": 0.90,
                "temporal": 0.88, "repeal": 0.88, "hierarchy": 0.85,
                "structural": 0.95, "treatment": 0.80}
# Generic linked-provision intent phrases (EN/PA/HI), as Sprint04/06.
HOP_INTENT = ("linked", "subsequent provision", "also consider",
              "linked provision",
              "ਜੁੜੀ", "ਅਗਲੀ ਵਿਵਸਥਾ", "ਜੁੜਿਆ",
              "जुड़ा", "अगला प्रावधान", "जुड़ी")


def _load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]


def hop_intent(query: str) -> bool:
    q = (query or "").lower()
    return any(p in q for p in HOP_INTENT)


# ------------------------------------------------------------------ graph
def load_graph07(path: Path = GRAPH07) -> Dict[str, Any]:
    return _load_json(path)


def retrieval_pairs(graph: Dict[str, Any],
                    include_candidate: bool = False) -> List[Dict[str, Any]]:
    pairs = graph.get("retrieval_doc_pairs", [])
    if include_candidate:
        return list(pairs)
    return [p for p in pairs if p.get("status") == "verified"]


def expand_graph(ranked: Sequence[Tuple[str, float]], query: str,
                 pairs: Sequence[Dict[str, Any]],
                 decay_scale: float = 1.0,
                 hop_boost: bool = True) -> List[Tuple[str, float]]:
    """Verified-edge neighbour expansion over a hybrid ranking.

    Seeds are the hybrid top-10 with rank-scaled base scores
    (0.95 - 0.04*i, as Sprint03-06). A neighbour reached through a
    mapped pair scores seed_base * family_decay * decay_scale; docs
    keep the max of their scaled hybrid score and neighbour score.
    Traversal is undirected for retrieval only; the underlying legal
    relation stays directed in the graph data and no treatment is
    inferred. On linked-provision intent, neighbours of the hybrid
    top-1 anchor are placed immediately below it (Sprint04 hop boost).
    """
    if not ranked:
        return list(ranked)
    base = {cid: 0.95 - 0.04 * i for i, (cid, _) in enumerate(ranked[:10])}
    scores: Dict[str, float] = {cid: base.get(cid, 0.50 - 0.01 * i)
                                for i, (cid, _) in enumerate(ranked)}
    neighbours: Dict[str, List[str]] = defaultdict(list)
    for pair in pairs:
        src_doc, dst_doc = pair["from_doc"], pair["to_doc"]
        neighbours[src_doc].append(dst_doc)
        neighbours[dst_doc].append(src_doc)
        decay = FAMILY_DECAY.get(pair.get("family", ""), 0.85) * decay_scale
        for src, dst in ((src_doc, dst_doc), (dst_doc, src_doc)):
            if src in base:
                scores[dst] = max(scores.get(dst, 0.0),
                                  min(0.99, base[src] * decay))
    out = sorted(scores.items(), key=lambda x: (-x[1], x[0]))
    if hop_boost and hop_intent(query):
        anchor = ranked[0][0]
        nbrs = [n for n in dict.fromkeys(neighbours.get(anchor, []))
                if n != anchor and n in scores]
        if nbrs:
            rest = [x for x in out if x[0] not in nbrs]
            ids = [c for c, _ in rest]
            if anchor in ids:
                pos = ids.index(anchor)
                boosted = [(n, round(rest[pos][1] - 0.001 * (i + 1), 6))
                           for i, n in enumerate(nbrs)]
                out = rest[:pos + 1] + boosted + rest[pos + 1:]
    return [(c, round(s, 6)) for c, s in out]


# ---------------------------------------------------------------- metrics
def recall_at_k(ranked_ids: Sequence[str], relevance: Dict[str, float],
                k: int) -> float:
    """Fraction of gold docs in top-k (Sprint06 definition)."""
    if not relevance or k <= 0:
        return 0.0
    top = set(ranked_ids[:k])
    return sum(1 for d in relevance if d in top) / len(relevance)


def reciprocal_rank(ranked_ids: Sequence[str],
                    relevance: Dict[str, float]) -> float:
    for i, cid in enumerate(ranked_ids, start=1):
        if cid in relevance:
            return 1.0 / i
    return 0.0


def ndcg_at_k(ranked_ids: Sequence[str], relevance: Dict[str, float],
              k: int = 10) -> float:
    dcg = sum(relevance.get(cid, 0.0) / math.log2(i + 2)
              for i, cid in enumerate(ranked_ids[:k]))
    ideal = sorted(relevance.values(), reverse=True)[:k]
    idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal))
    return dcg / idcg if idcg else 0.0


def evaluate_rankings(queries: Sequence[Dict[str, Any]],
                      rankings: Dict[str, List[Tuple[str, float]]]
                      ) -> Dict[str, Any]:
    ans = [q for q in queries if q.get("relevance")]

    def mean(vals: List[float]) -> float:
        return round(sum(vals) / len(vals), 4) if vals else 0.0

    ids = {q["id"]: [c for c, _ in rankings[q["id"]]] for q in ans}
    out: Dict[str, Any] = {
        "n_answerable": len(ans),
        "recall@1": mean([recall_at_k(ids[q["id"]], q["relevance"], 1)
                          for q in ans]),
        "recall@5": mean([recall_at_k(ids[q["id"]], q["relevance"], 5)
                          for q in ans]),
        "recall@10": mean([recall_at_k(ids[q["id"]], q["relevance"], 10)
                           for q in ans]),
        "mrr": mean([reciprocal_rank(ids[q["id"]], q["relevance"])
                     for q in ans]),
        "ndcg@10": mean([ndcg_at_k(ids[q["id"]], q["relevance"])
                         for q in ans]),
    }
    by_cat: Dict[str, Any] = {}
    for cat in sorted({q["category"] for q in ans}):
        sub = [q for q in ans if q["category"] == cat]
        by_cat[cat] = {
            "n": len(sub),
            "recall@1": mean([recall_at_k(ids[q["id"]], q["relevance"], 1)
                              for q in sub]),
            "recall@5": mean([recall_at_k(ids[q["id"]], q["relevance"], 5)
                              for q in sub]),
            "ndcg@10": mean([ndcg_at_k(ids[q["id"]], q["relevance"])
                             for q in sub]),
        }
    out["by_category"] = by_cat
    return out


def tune_on_dev(dev_queries: Sequence[Dict[str, Any]],
                dev_hybrid: Dict[str, List[Tuple[str, float]]],
                pairs: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Choose fusion/traversal parameters on dev ONLY.

    Predeclared rule: maximise mean(nDCG@10, MRR) on dev answerable
    queries (R@1 is ceiling-bound for two-gold queries, so it cannot
    discriminate graph orderings); tie-break toward decay_scale=1.0
    and hop_boost=True (the Sprint06 configuration). Eval queries are
    never passed to this function.
    """
    grid = []
    for decay_scale in (0.85, 0.92, 1.0, 1.05):
        for hop in (True, False):
            ranked = {q["id"]: expand_graph(dev_hybrid[q["id"]], q["query"],
                                            pairs, decay_scale, hop)
                      for q in dev_queries}
            m = evaluate_rankings(dev_queries, ranked)
            score = round((m["ndcg@10"] + m["mrr"]) / 2, 6)
            grid.append({"decay_scale": decay_scale, "hop_boost": hop,
                         "dev_score": score, "dev_metrics": m})
    grid.sort(key=lambda g: (-g["dev_score"],
                             abs(g["decay_scale"] - 1.0),
                             not g["hop_boost"]))
    return {"rule": "max mean(nDCG@10,MRR) on dev answerable only; "
                    "tie-break decay_scale=1.0, hop_boost=True",
            "chosen": {"decay_scale": grid[0]["decay_scale"],
                       "hop_boost": grid[0]["hop_boost"]},
            "grid": grid}


def measure(queries: Sequence[Dict[str, Any]],
            hybrid: Dict[str, List[Tuple[str, float]]],
            pairs_verified: Sequence[Dict[str, Any]],
            pairs_all: Sequence[Dict[str, Any]],
            params: Dict[str, Any]) -> Dict[str, Any]:
    """Single Hybrid vs Hybrid+Graph measurement with fixed params."""
    graph_ranked = {q["id"]: expand_graph(
        hybrid[q["id"]], q["query"], pairs_verified,
        params["decay_scale"], params["hop_boost"]) for q in queries}
    cand_ranked = {q["id"]: expand_graph(
        hybrid[q["id"]], q["query"], pairs_all,
        params["decay_scale"], params["hop_boost"]) for q in queries}
    hybrid_m = evaluate_rankings(queries, hybrid)
    graph_m = evaluate_rankings(queries, graph_ranked)
    cand_m = evaluate_rankings(queries, cand_ranked)
    keys = ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10")
    return {
        "hybrid": hybrid_m,
        "hybrid_graph_verified": graph_m,
        "hybrid_graph_candidate_sensitivity": cand_m,
        "delta_verified_vs_hybrid": {
            k: round(graph_m[k] - hybrid_m[k], 4) for k in keys},
        "delta_candidate_sensitivity_vs_hybrid": {
            k: round(cand_m[k] - hybrid_m[k], 4) for k in keys},
        "params_from_dev_only": params,
        "publication_allowed": False,
        "gate0_status": "OPEN",
        "level_a_count": 0,
    }


# --------------------------------------------------------------- diagnosis
def _pair_set(pairs: Sequence[Dict[str, Any]]) -> set:
    return {frozenset((p["from_doc"], p["to_doc"])) for p in pairs}


def _gold_pair_coverage(queries: Sequence[Dict[str, Any]],
                        verified_pairs: Sequence[Dict[str, Any]],
                        candidate_pairs: Sequence[Dict[str, Any]]
                        ) -> Dict[str, Any]:
    vset, cset = _pair_set(verified_pairs), _pair_set(candidate_pairs)
    out: Dict[str, Any] = {}
    for cat in sorted({q["category"] for q in queries}):
        sub = [q for q in queries if q["category"] == cat
               and len(q.get("relevance", {})) == 2]
        if not sub:
            continue
        v = sum(1 for q in sub
                if frozenset(q["relevance"]) in vset)
        c = sum(1 for q in sub
                if frozenset(q["relevance"]) in cset
                and frozenset(q["relevance"]) not in vset)
        out[cat] = {"two_gold_queries": len(sub),
                    "gold_pair_verified_edge": v,
                    "gold_pair_candidate_edge_only": c,
                    "gold_pair_no_edge": len(sub) - v - c}
    return out


def diagnose() -> Dict[str, Any]:
    """Instrument the negligible Sprint06 graph delta from artefacts.

    Counts only: destination-doc absence, traversable relation
    families, gold-pair edge coverage, metric ceilings/headroom,
    query distribution, and fusion-score slot arithmetic. No tuning
    and no eval-derived parameter choice happens here.
    """
    graph06 = _load_json(GRAPH06)
    graph07 = load_graph07()
    corpus = _load_jsonl(DATA06 / "corpus.jsonl")
    eval_q = _load_jsonl(DATA06 / "eval_queries.jsonl")
    dev_q = _load_jsonl(DATA06 / "dev_queries.jsonl")
    results06 = _load_json(DATA06 / "results.json")
    corpus_ids = {d["id"] for d in corpus}

    def pair_stats(graph: Dict[str, Any]) -> Dict[str, Any]:
        pairs = graph.get("retrieval_doc_pairs", [])
        verified = [p for p in pairs if p["status"] == "verified"]
        candidate = [p for p in pairs if p["status"] == "candidate"]
        edges = graph.get("edges", [])
        counts = graph.get("counts", {})
        # Sprint07 graph carries counts + new edges only (carried
        # Sprint06 edges stay in their hash-frozen file).
        total = len(edges) if edges else counts.get("total_edges", 0)
        n_verified = (sum(1 for e in edges if e["status"] == "verified")
                      if edges else
                      counts.get("by_status", {}).get("verified", 0))
        endpoints = {p["from_doc"] for p in verified} | \
                    {p["to_doc"] for p in verified}
        return {
            "edges_total": total,
            "edges_verified": n_verified,
            "edges_candidate": total - n_verified,
            "verified_edges_with_corpus_pair": len(verified),
            "verified_edges_without_corpus_pair":
                n_verified - len(verified),
            "candidate_pairs": len(candidate),
            "verified_pair_families":
                dict(Counter(p["family"] for p in verified)),
            "verified_pair_endpoint_docs": sorted(endpoints),
            "verified_pair_endpoint_doc_count": len(endpoints),
            "corpus_docs": len(corpus_ids),
            "pairs_endpoints_all_in_corpus":
                all(p["from_doc"] in corpus_ids
                    and p["to_doc"] in corpus_ids for p in pairs),
        }

    pairs06 = graph06.get("retrieval_doc_pairs", [])
    pairs07 = graph07.get("retrieval_doc_pairs", [])
    ans_eval = [q for q in eval_q if q.get("relevance")]
    ceiling_r1 = (sum(1.0 / len(q["relevance"]) for q in ans_eval)
                  / len(ans_eval)) if ans_eval else 0.0
    hybrid06 = results06["eval"]["hybrid"]
    graph06_m = results06["eval"]["hybrid_graph"]
    # Fusion slot arithmetic: neighbour of a rank-1 anchor under the
    # Sprint06 citation decay, versus rank-scaled seed bases.
    seed_bases = [round(0.95 - 0.04 * i, 4) for i in range(10)]
    neighbour_of_rank1 = round(seed_bases[0] * FAMILY_DECAY["citation"], 4)
    slot = 1 + sum(1 for b in seed_bases if b > neighbour_of_rank1)

    return {
        "publication_allowed": False,
        "gate0_status": "OPEN",
        "level_a_count": 0,
        "sprint06_pairs": pair_stats(graph06),
        "sprint07_pairs": pair_stats(graph07),
        "eval_queries": len(eval_q),
        "eval_answerable": len(ans_eval),
        "dev_queries": len(dev_q),
        "eval_category_counts": dict(Counter(q["category"]
                                             for q in eval_q)),
        "multi_hop_share_of_eval": round(
            sum(1 for q in eval_q if q["category"] == "multi_hop")
            / len(eval_q), 4) if eval_q else 0.0,
        "hop_intent_queries_eval": sum(1 for q in eval_q
                                       if hop_intent(q["query"])),
        "hop_intent_queries_dev": sum(1 for q in dev_q
                                      if hop_intent(q["query"])),
        "recall_at_1_ceiling_eval_answerable": round(ceiling_r1, 4),
        "sprint06_hybrid_eval": {k: hybrid06[k] for k in
                                 ("recall@1", "recall@5", "recall@10",
                                  "mrr", "ndcg@10")},
        "sprint06_hybrid_graph_eval": {k: graph06_m[k] for k in
                                       ("recall@1", "recall@5",
                                        "recall@10", "mrr", "ndcg@10")},
        "sprint06_hybrid_by_category": hybrid06["by_category"],
        "gold_pair_coverage_eval_sprint06": _gold_pair_coverage(
            eval_q,
            [p for p in pairs06 if p["status"] == "verified"],
            [p for p in pairs06 if p["status"] == "candidate"]),
        "gold_pair_coverage_eval_sprint07": _gold_pair_coverage(
            eval_q,
            [p for p in pairs07 if p["status"] == "verified"],
            [p for p in pairs07 if p["status"] == "candidate"]),
        "gold_pair_coverage_dev_sprint07": _gold_pair_coverage(
            dev_q,
            [p for p in pairs07 if p["status"] == "verified"],
            [p for p in pairs07 if p["status"] == "candidate"]),
        "fusion_arithmetic": {
            "seed_bases_top10": seed_bases,
            "citation_decay": FAMILY_DECAY["citation"],
            "neighbour_score_of_rank1_anchor": neighbour_of_rank1,
            "best_rank_by_score_without_hop_boost": slot,
            "note": "Without hop boost a citation neighbour of the "
                    "rank-1 anchor scores below the rank-2 seed base "
                    "(0.91) and above rank-3 (0.87): best slot is "
                    "rank 3, so it cannot create a new top-1 or "
                    "displace the anchor; with hop intent it is "
                    "placed at rank 2. R@1 for two-gold queries is "
                    "ceiling-bound at 0.5 regardless.",
        },
    }


# ------------------------------------------------------- full measurement
def _hybrid_rankings() -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]],
                                Dict[str, List[Tuple[str, float]]]]:
    """Recompute Sprint06 hybrid rankings (dense child, offline).

    Lazy import: the diagnosis/unit-test path stays stdlib-only and
    never loads the embedding stack.
    """
    from lexagent import benchmark_sprint06 as b06

    docs, eval_q, dev_q, _manifest = b06.load_dataset()
    by_id = {d["id"]: d for d in docs}
    sparse = b06.SparseBM25(docs)
    all_q = dev_q + eval_q
    texts = [f"{d['citation']} {d['section_ref']} {d['text']}" for d in docs]
    kinds = ["passage"] * len(docs)
    texts += [b06.dense_query_text(q["query"], b06.HYBRID_CFG)
              for q in all_q]
    kinds += ["query"] * len(all_q)
    vecs, _dense_info = b06.dense_vectors(texts, kinds)
    doc_vecs = vecs[:len(docs)]
    exp_vec = {q["id"]: vecs[len(docs) + i] for i, q in enumerate(all_q)}

    def hybrid(q: Dict[str, Any]) -> List[Tuple[str, float]]:
        sq = b06.sparse_query_text(q["query"], b06.HYBRID_CFG)
        sp_exp = sparse.rank(sq)
        dn_exp = sorted(
            ((d["id"], round(b06.cosine_similarity(exp_vec[q["id"]], v), 6))
             for d, v in zip(docs, doc_vecs)),
            key=lambda x: (-x[1], x[0]))[:50]
        exact = [(d["id"], 1.0) for d in docs
                 if d["citation"]
                 and d["citation"].lower() in q["query"].lower()]
        fused = b06.hybrid_fuse_and_rerank(
            query=sq, bm25_ranking=sp_exp, dense_ranking=dn_exp,
            exact_ranking=exact,
            chunk_lookup=lambda c: by_id.get(c), limit=50)
        hy = [(r["chunk_id"], r["rerank_score"]) for r in fused]
        return b06.citation_rerank(hy, q["query"], by_id, set())

    return dev_q, eval_q, {q["id"]: hybrid(q) for q in all_q}


def run_measurement(write_results: bool = True) -> Dict[str, Any]:
    """Dev-tune (36) then measure authentic eval (156) exactly once."""
    graph07 = load_graph07()
    pairs_verified = retrieval_pairs(graph07, include_candidate=False)
    pairs_all = retrieval_pairs(graph07, include_candidate=True)
    dev_q, eval_q, hybrid = _hybrid_rankings()
    tuning = tune_on_dev(dev_q, hybrid, pairs_verified)
    params = tuning["chosen"]
    result = {
        "benchmark": "lexagent_sprint07_graph_delta",
        "diagnosis": diagnose(),
        "dev_tuning": tuning,
        "eval_156_single_measurement": measure(
            eval_q, hybrid, pairs_verified, pairs_all, params),
        "graph_counts": graph07.get("counts", {}),
        "publication_allowed": False,
        "gate0_status": "OPEN",
        "level_a_count": 0,
        "human_validation": "0/156",
        "note": "Fusion/traversal parameters chosen on dev 36 only; "
                "eval 156 measured once with those parameters; "
                "candidate edges only in the labelled sensitivity row.",
    }
    if write_results:
        RESULTS07.parent.mkdir(parents=True, exist_ok=True)
        RESULTS07.write_text(json.dumps(result, indent=2,
                                        ensure_ascii=False),
                             encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--diagnose", action="store_true",
                        help="stdlib-only diagnosis from frozen artefacts")
    parser.add_argument("--measure", action="store_true",
                        help="dev-tune then single eval measurement "
                             "(dense child, offline)")
    args = parser.parse_args()
    if args.measure:
        result = run_measurement()
        print(json.dumps(
            {"dev_chosen": result["dev_tuning"]["chosen"],
             "eval": result["eval_156_single_measurement"]},
            indent=2, ensure_ascii=False))
    else:
        print(json.dumps(diagnose(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
