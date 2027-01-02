"""Sprint 08 Lane C: GraphRAG destination documents + honest delta.

Strict Rs.0, publication_allowed=False, Gate 0 OPEN, Level A 0,
human validation 0/156. India Code was NOT fetched (automated access
prohibited by its terms); CPC destination text is an exact substring
of the already-captured Gate0 register excerpt G0-DOC-010.
Treatment is never inferred from citation alone: no treatment edge
exists, and citation/amendment/hierarchy/structural/saving/temporal
families stay distinct.

Corpus v-next = frozen Sprint06 corpus (22, hash-verified, unchanged)
+ 10 Sprint08 destination docs (data/graph_sprint08/). The Sprint06
benchmark queries/gold are frozen and unchanged; destination docs are
non-gold additions, so Hybrid on v-next is NOT comparable to Sprint07
Hybrid as a graph effect -- only Hybrid vs Hybrid+Graph *within*
v-next is the graph delta. Parameters are tuned on dev 36 only
(Sprint07 protocol reused), eval 156 measured once.

    python -m lexagent.graph_sprint08 --diagnose   # stdlib only
    python -m lexagent.graph_sprint08 --measure    # dense child, offline
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from lexagent.graph_sprint07 import (
    evaluate_rankings, expand_graph, measure, tune_on_dev,
)

REPO = Path(__file__).resolve().parent.parent
DATA06 = REPO / "data" / "benchmark_auth_sprint06"
DATA08 = REPO / "data" / "graph_sprint08"
GRAPH08 = DATA08 / "graph_sprint08.json"
RESULTS08 = DATA08 / "results_sprint08.json"
RESULTS07 = REPO / "data" / "graph_sprint07" / "results_sprint07.json"

TREATMENT_RELATIONS = {"overrules", "follows", "distinguishes",
                       "affirms", "supersedes", "treatment"}


def _load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_graph08() -> Dict[str, Any]:
    return _load_json(GRAPH08)


def load_destination_docs() -> List[Dict[str, Any]]:
    return _load_jsonl(DATA08 / "destination_corpus.jsonl")


def load_corpus_vnext() -> List[Dict[str, Any]]:
    """Frozen Sprint06 corpus (hash-verified) + destination docs."""
    manifest06 = _load_json(DATA06 / "corpus_manifest.json")
    for name, expected in manifest06["sha256"].items():
        path = (DATA06 / name) if name != "graph_sprint06.json" else (
            REPO / "data" / "graph_sprint06" / name)
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        assert actual == expected, f"frozen Sprint06 file changed: {name}"
    frozen = _load_jsonl(DATA06 / "corpus.jsonl")
    dest = load_destination_docs()
    ids = [d["id"] for d in frozen] + [d["id"] for d in dest]
    assert len(ids) == len(set(ids)), "duplicate doc id in corpus v-next"
    return frozen + dest


def retrieval_pairs08(include_candidate: bool = False
                      ) -> List[Dict[str, Any]]:
    pairs = load_graph08()["retrieval_doc_pairs"]
    if include_candidate:
        return list(pairs)
    return [p for p in pairs if p["status"] == "verified"]


def validate_integrity() -> Dict[str, Any]:
    """Provenance / integrity / no-treatment-from-citation checks."""
    graph = load_graph08()
    dest = load_destination_docs()
    corpus = load_corpus_vnext()
    corpus_ids = {d["id"] for d in corpus}
    register = _load_json(REPO / "data" / "gate0" / "source_register.json")
    reg_by_id = {d["source_id"]: d for d in register["documents"]}

    for doc in dest:
        assert doc["publication_allowed"] is False
        assert doc["level_a_claim"] is False
        assert doc["gate0_status"] == "OPEN"
        assert doc["url"].startswith("https://"), doc["id"]
        assert doc["retrieval_date"] == "2027-01-02"
        assert _sha256_text(doc["text"]) == doc["text_sha256"], doc["id"]
        # No India Code fetch this sprint: CPC docs must be exact
        # substrings of the pre-captured register excerpt.
        if doc["source_id"] == "G0-DOC-010":
            excerpt = reg_by_id["G0-DOC-010"]["excerpt"]
            assert _sha256_text(excerpt) == reg_by_id["G0-DOC-010"]["sha256"]
            assert doc["text"] in excerpt, doc["id"]
        # Byte-hash claim only where bytes were actually fetched and
        # matched Sprint04 BH-001 (Constitution PDF).
        if doc["source_byte_sha256"] is not None:
            assert doc["source_id"] == "S08-LEGISLATIVE-CONST"
            assert doc["source_byte_sha256"] == (
                "c2e0f5f7a670d362038190d6792a688a37c25b3918b62f924cb7"
                "fe7444ae2608")
    manifest = _load_json(DATA08 / "corpus_manifest_vnext.json")
    dest_file = (DATA08 / "destination_corpus.jsonl").read_text(
        encoding="utf-8")
    assert _sha256_text(dest_file) == manifest["destination_corpus_sha256"]

    for edge in graph["new_edges_sprint08"]:
        assert edge["status"] == "verified"
        assert edge["publication_allowed"] is False
        assert edge["level_a_claim"] is False
        assert edge["relation_family"] != "treatment"
        assert edge["relation"] not in TREATMENT_RELATIONS
        assert "no treatment" in edge["provenance"].lower() or \
            "structural" in edge["provenance"].lower()
    counts = graph["counts"]
    assert counts["after"]["treatment_verified"] == 0
    assert counts["after"]["total_edges"] == 42
    assert counts["after"]["verified"] == 23
    for pair in graph["retrieval_doc_pairs"]:
        assert pair["from_doc"] in corpus_ids, pair
        assert pair["to_doc"] in corpus_ids, pair
        assert pair["family"] != "treatment", pair
        assert pair["from_doc"] != pair["to_doc"], pair
    return {
        "destination_docs": len(dest),
        "corpus_docs_vnext": len(corpus),
        "verified_pairs": len(retrieval_pairs08()),
        "all_pairs": len(retrieval_pairs08(include_candidate=True)),
        "treatment_edges": 0,
        "publication_allowed": False,
        "gate0_status": "OPEN",
        "level_a_count": 0,
    }


def diagnose() -> Dict[str, Any]:
    graph = load_graph08()
    integrity = validate_integrity()
    verified = retrieval_pairs08()
    endpoints = {p["from_doc"] for p in verified} | \
        {p["to_doc"] for p in verified}
    return {
        "publication_allowed": False,
        "gate0_status": "OPEN",
        "level_a_count": 0,
        "human_validation": "0/156",
        "integrity": integrity,
        "counts": graph["counts"],
        "verified_pair_families": dict(Counter(
            p["family"] for p in verified)),
        "verified_endpoint_docs": sorted(endpoints),
        "destination_obtained": graph["destination_documents_obtained"],
        "destination_blocked": [
            {"destination": b["destination"], "status": b["status"],
             "needed_by_edges": b["needed_by_edges"]}
            for b in graph["destination_documents_blocked"]],
    }


def _hybrid_rankings_vnext() -> Tuple[List[Dict[str, Any]],
                                      List[Dict[str, Any]],
                                      Dict[str, List[Tuple[str, float]]]]:
    """Sprint06 hybrid recipe, unchanged, over corpus v-next.

    Lazy dense import (genuine e5-small via Sprint06 helpers, offline);
    identical fusion/citation-rerank code path as Sprint07 measurement,
    only the corpus grows by the 10 destination docs.
    """
    from lexagent import benchmark_sprint06 as b06

    docs = load_corpus_vnext()
    _frozen, eval_q, dev_q, _manifest = b06.load_dataset()
    by_id = {d["id"]: d for d in docs}
    sparse = b06.SparseBM25(docs)
    all_q = dev_q + eval_q
    texts = [f"{d['citation']} {d['section_ref']} {d['text']}"
             for d in docs]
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
            ((d["id"],
              round(b06.cosine_similarity(exp_vec[q["id"]], v), 6))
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
    """Dev-tune (36) then measure frozen eval (156) once, on v-next."""
    pairs_verified = retrieval_pairs08(include_candidate=False)
    pairs_all = retrieval_pairs08(include_candidate=True)
    dev_q, eval_q, hybrid = _hybrid_rankings_vnext()
    tuning = tune_on_dev(dev_q, hybrid, pairs_verified)
    params = tuning["chosen"]
    eval_result = measure(eval_q, hybrid, pairs_verified, pairs_all,
                          params)
    # Corpus-growth effect (NOT a graph delta): Sprint07 Hybrid was on
    # the 22-doc corpus; v-next Hybrid adds 10 non-gold destination
    # docs that can outrank gold. Reported separately, never blended.
    sprint07 = _load_json(RESULTS07)
    hybrid07 = sprint07["eval_156_single_measurement"]["hybrid"]
    keys = ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10")
    result = {
        "benchmark": "lexagent_sprint08_graph_destination_docs",
        "corpus_version": "v-next-sprint08 (22 frozen + 10 destination)",
        "benchmark_frozen": "Sprint06 dev36/eval156 queries+gold unchanged "
                            "(hash-verified); destination docs non-gold",
        "diagnosis": diagnose(),
        "dev_tuning": tuning,
        "eval_156_single_measurement_vnext": eval_result,
        "corpus_growth_effect_hybrid_vnext_vs_sprint07_hybrid_22doc": {
            k: round(eval_result["hybrid"][k] - hybrid07[k], 4)
            for k in keys},
        "sprint07_hybrid_22doc_reference": {
            k: hybrid07[k] for k in keys},
        "graph_counts": load_graph08()["counts"],
        "publication_allowed": False,
        "gate0_status": "OPEN",
        "level_a_count": 0,
        "human_validation": "0/156",
        "note": "Graph delta is Hybrid+Graph vs Hybrid WITHIN corpus "
                "v-next only. Candidate pairs only in labelled "
                "sensitivity row. Frozen abstention gold for Art.141/"
                "RBD is stale on v-next (empty relevance, excluded "
                "from answerable metrics; not relabelled).",
    }
    if write_results:
        RESULTS08.write_text(json.dumps(result, indent=2,
                                        ensure_ascii=False),
                             encoding="utf-8")
    return result


# Re-exported for tests / callers that check the expansion arithmetic.
__all__ = ["diagnose", "evaluate_rankings", "expand_graph",
           "load_corpus_vnext", "load_destination_docs",
           "load_graph08", "retrieval_pairs08", "run_measurement",
           "validate_integrity"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--diagnose", action="store_true",
                        help="stdlib-only integrity/diagnosis")
    parser.add_argument("--measure", action="store_true",
                        help="dev-tune then single eval measurement "
                             "on corpus v-next (dense child, offline)")
    args = parser.parse_args()
    if args.measure:
        result = run_measurement()
        print(json.dumps(
            {"dev_chosen": result["dev_tuning"]["chosen"],
             "eval_vnext": result["eval_156_single_measurement_vnext"],
             "corpus_growth_effect": result[
                 "corpus_growth_effect_hybrid_vnext_vs_sprint07_hybrid_22doc"]},
            indent=2, ensure_ascii=False))
    else:
        print(json.dumps(diagnose(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
