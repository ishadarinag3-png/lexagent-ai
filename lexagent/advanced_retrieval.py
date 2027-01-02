"""Sprint 12 advanced retrieval facade reusing existing LexAgent RAG infrastructure.

Deliberately NOT a parallel RAG engine — reuses:
  - `lexagent.hybrid_v2.hybrid_retrieval_v2.reciprocal_rank_fusion` (same RRF math as PR #55 `fusion.py`)
  - `lexagent.colab_embeddings` (dense/sparse/multi-vector schemas + compatibility guard)
  - `lexagent.legal_embeddings` (`cosine_similarity`, `unpack_vector`)
  - `lexagent.retrieval_sprint11.expand_query_v3` (EN/PA/HI expansion)
  - `lexagent.graph_sprint11.expand_graph_multihop` & `multihop_evidence_pack`
  - `lexagent.reliability_sprint12.decide_v4` (evidence sufficiency & abstention)
  - `lexagent.legal_rag.HybridLegalRAG` (FTS5 BM25 + TF-IDF + filters)
"""

from __future__ import annotations

import json
import math
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from lexagent.colab_embeddings import (
    BGE_M3_MODEL,
    COLAB_GPU_MODELS,
    assert_compatible_embeddings,
    ensure_extended_embeddings_schema,
    unpack_multivector,
)
from lexagent.db import Database
from lexagent.graph_sprint08 import retrieval_pairs08
from lexagent.graph_sprint11 import expand_graph_multihop, multihop_evidence_pack
from lexagent.hybrid_v2.hybrid_retrieval_v2 import reciprocal_rank_fusion
from lexagent.legal_embeddings import cosine_similarity, unpack_vector
from lexagent.reliability_sprint09 import _norm as legal_norm
from lexagent.reliability_sprint11 import _refs_in_v3
from lexagent.reliability_sprint12 import decide_v4
from lexagent.retrieval_sprint11 import expand_query_v3

_TOKEN_RE = re.compile(r"[a-z0-9\u0a00-\u0a7f\u0900-\u097f]{2,}", re.I)
_STOP = {"the", "and", "for", "with", "under", "that", "this", "from", "what", "which", "does", "are", "was", "has"}
_CURRENT_WORDS = ("current", "today", "now", "present", "still", "ਅੱਜ", "ਹੁਣ", "आज", "अभी", "वर्तमान")


def sparse_lexical_score(query_weights: Dict[str, float], doc_weights: Dict[str, float]) -> float:
    """Native BGE-M3 sparse lexical inner product (exact term weight overlap)."""
    if not query_weights or not doc_weights:
        return 0.0
    # Iterate smaller dict for speed.
    if len(query_weights) > len(doc_weights):
        query_weights, doc_weights = doc_weights, query_weights
    total = 0.0
    for tok, qw in query_weights.items():
        dw = doc_weights.get(tok)
        if dw is not None:
            total += float(qw) * float(dw)
    return round(max(0.0, total), 6)


def multivector_maxsim(
    query_vecs: Sequence[Sequence[float]],
    doc_vecs: Sequence[Sequence[float]],
) -> float:
    """ColBERT-style late-interaction MaxSim normalized by query token count."""
    if not query_vecs or not doc_vecs:
        return 0.0
    total = 0.0
    for qv in query_vecs:
        best = -1.0
        for dv in doc_vecs:
            sim = cosine_similarity(qv, dv)
            if sim > best:
                best = sim
        total += best
    return round(total / max(1, len(query_vecs)), 6)


def _content_tokens(text: str) -> set[str]:
    return {t for t in _TOKEN_RE.findall(legal_norm(text)) if t not in _STOP}


def _char_ngrams(text: str, n: int = 3) -> set[str]:
    s = re.sub(r"\s+", " ", legal_norm(text)).strip()
    if len(s) < n:
        return {s} if s else set()
    return {s[i : i + n] for i in range(len(s) - n + 1)}


def multilingual_token_rerank(
    query: str,
    candidates: Sequence[Tuple[str, float]],
    docs_by_id: Dict[str, Dict[str, Any]],
    *,
    as_of_date: Optional[str] = None,
) -> List[Tuple[str, float]]:
    """Deterministic zero-cost EN/PA/HI reranker (labeled neural_cross_encoder=False).

    Combines base RRF score with:
      - Exact citation/section/sub-section tuple pin (`_refs_in_v3`, EN/PA/HI).
      - Cross-script token + character trigram overlap (using expanded glosses).
      - Jurisdiction alignment & explicit 1928 historical-vs-current demotion.
      - Superseded document demotion when `as_of_date` is post-amendment.
    """
    if not candidates:
        return []
    exp_q = str(expand_query_v3(query).get("expanded") or query)
    q_refs = {(k, c) for k, c, _, _ in _refs_in_v3(query)}
    q_toks = _content_tokens(exp_q)
    q_tris = _char_ngrams(query, 3)
    ql = legal_norm(query)
    wants_current = any(w in ql for w in _CURRENT_WORDS)

    scored: List[Tuple[str, float]] = []
    for doc_id, base_score in candidates:
        doc = docs_by_id.get(doc_id)
        if not doc:
            scored.append((doc_id, round(float(base_score), 6)))
            continue
        header = f"{doc.get('citation', '')} {doc.get('section_ref', '')} {doc.get('title', '')}"
        full = f"{header} {doc.get('text', '')}"
        d_refs = {(k, c) for k, c, _, _ in _refs_in_v3(header)}

        bonus = 0.0
        # Exact/parent citation pin (most discriminative legal signal).
        if q_refs and d_refs:
            exact_hits = sum(1 for r in q_refs if r in d_refs)
            parent_hits = sum(
                1 for k, c in q_refs if any(dk == k and (dc[: len(c)] == c or c[: len(dc)] == dc) for dk, dc in d_refs)
            )
            if exact_hits:
                bonus += 0.025 * exact_hits
            elif parent_hits:
                bonus += 0.010 * parent_hits

        # Token & char-trigram overlap.
        d_toks = _content_tokens(full)
        if q_toks and d_toks:
            bonus += 0.012 * (len(q_toks & d_toks) / min(len(q_toks), 12))
        d_tris = _char_ngrams(full[:1200], 3)
        if q_tris and d_tris:
            bonus += 0.005 * (len(q_tris & d_tris) / max(1, len(q_tris)))

        # Historical 1928 notification demoted on current-law queries.
        eff = str(doc.get("effective_date") or "")
        if wants_current and ("1928" in doc_id or (eff and eff < "1930-01-01")):
            bonus -= 0.015
        if as_of_date and eff and eff > as_of_date:
            bonus -= 0.040
        if doc.get("supersedes_id") == "__superseded__" or str(doc.get("treatment_status") or "").lower() == "overruled":
            bonus -= 0.030

        scored.append((doc_id, round(float(base_score) + bonus, 6)))
    scored.sort(key=lambda x: (-x[1], x[0]))
    return scored


def calibrated_sufficiency(
    query: str,
    ranked: Sequence[Tuple[str, float]],
    decision_out: Dict[str, Any],
) -> Dict[str, Any]:
    """Calibrated abstention confidence [0.0, 1.0]. Never overrides a hard abstain."""
    if not ranked:
        return {
            "decision": "abstain",
            "confidence": 0.0,
            "margin_top1_top2": 0.0,
            "hard_reasons": list(decision_out.get("reasons") or ["empty_ranking"]),
            "publication_allowed": False,
        }
    top1 = float(ranked[0][1])
    top2 = float(ranked[1][1]) if len(ranked) > 1 else 0.0
    margin = max(0.0, top1 - top2)
    # Smooth saturating confidence proxy from score + relative margin.
    base_conf = 1.0 - math.exp(-max(0.0, top1) * 12.0)
    margin_boost = min(0.25, margin * 8.0)
    conf = round(min(0.99, max(0.05, 0.72 * base_conf + margin_boost)), 4)
    hard_reasons = list(decision_out.get("reasons") or [])
    if decision_out.get("decision") == "abstain" or hard_reasons:
        return {
            "decision": "abstain",
            "confidence": round(min(conf, 0.35), 4),
            "margin_top1_top2": round(margin, 6),
            "hard_reasons": hard_reasons,
            "publication_allowed": False,
        }
    return {
        "decision": "answer",
        "confidence": conf,
        "margin_top1_top2": round(margin, 6),
        "hard_reasons": [],
        "publication_allowed": False,
    }


def _load_sparse_map(db: Database, collection: str, model_name: str) -> Dict[str, Dict[str, float]]:
    rows = db.query_all(
        "SELECT chunk_id, weights_json FROM legal_chunk_sparse_weights WHERE collection = ? AND model_name = ?",
        (collection, model_name),
    )
    out: Dict[str, Dict[str, float]] = {}
    for r in rows:
        try:
            out[r["chunk_id"]] = json.loads(r["weights_json"])
        except Exception:
            continue
    return out


def _load_multivector_map(db: Database, collection: str, model_name: str) -> Dict[str, List[Tuple[float, ...]]]:
    rows = db.query_all(
        "SELECT chunk_id, dims, token_count, vec_blob FROM legal_chunk_multivectors WHERE collection = ? AND model_name = ?",
        (collection, model_name),
    )
    out: Dict[str, List[Tuple[float, ...]]] = {}
    for r in rows:
        try:
            out[r["chunk_id"]] = unpack_multivector(r["vec_blob"], int(r["dims"]), int(r["token_count"]))
        except Exception:
            continue
    return out


def advanced_db_search(
    db: Database,
    query: str,
    *,
    collection: str = "authoritative_source",
    model_name: str = BGE_M3_MODEL,
    query_dense_vec: Optional[Sequence[float]] = None,
    query_sparse_weights: Optional[Dict[str, float]] = None,
    query_multivectors: Optional[Sequence[Sequence[float]]] = None,
    jurisdiction: Optional[str] = None,
    as_of_date: Optional[str] = None,
    use_rrf: bool = True,
    use_rerank: bool = True,
    use_graph: bool = True,
    rrf_k: int = 60,
    limit: int = 8,
) -> Dict[str, Any]:
    """Unified DB-backed search reusing HybridLegalRAG schema, RRF, rerank, GraphRAG & decide_v4."""
    from lexagent.legal_rag import HybridLegalRAG

    ensure_extended_embeddings_schema(db)
    spec = COLAB_GPU_MODELS.get(model_name, {"dims": 1024})
    compat = assert_compatible_embeddings(db, collection=collection, model_name=model_name, dims=int(spec["dims"]))

    # Pull candidate chunks with jurisdiction & temporal filters enforced in SQL.
    sql = (
        "SELECT c.id, c.doc_id, c.collection, c.section_ref, c.paragraph_no, c.page_no, "
        "c.jurisdiction, c.effective_date, c.hierarchy_rank, c.text, "
        "d.title, d.citation, d.source_code, d.sha256, d.authenticity_confirmed, d.treatment_status, d.supersedes_id "
        "FROM legal_chunks c JOIN legal_documents d ON d.id = c.doc_id "
        "WHERE c.collection = ? AND d.collection = ?"
    )
    params: List[Any] = [collection, collection]
    if jurisdiction:
        sql += " AND (c.jurisdiction = ? OR c.jurisdiction = 'India')"
        params.append(jurisdiction)
    if as_of_date:
        sql += " AND (c.effective_date = '' OR c.effective_date <= ?)"
        params.append(as_of_date)
    rows = db.query_all(sql, tuple(params))
    if not rows or not (query or "").strip():
        return {
            "hits": [],
            "signals_used": [],
            "fusion": "rrf" if use_rrf else "linear",
            "sufficiency": calibrated_sufficiency(query, [], {"decision": "abstain", "reasons": ["empty_corpus_or_query"]}),
            "compatibility": compat,
            "publication_allowed": False,
        }

    by_id = {r["id"]: dict(r) for r in rows}
    doc_to_chunk = {r["doc_id"]: r["id"] for r in rows}
    chunk_to_doc = {r["id"]: r["doc_id"] for r in rows}

    # 1. Existing HybridLegalRAG (BM25 + TF-IDF + exact citation/section)
    rag = HybridLegalRAG(db)
    bm25_hits = rag.search(
        query,
        collection=collection,
        evidence_only=(collection == "authoritative_source"),
        jurisdiction=jurisdiction,
        as_of_date=as_of_date,
        limit=min(40, len(rows)),
    )
    rankings: List[List[Tuple[str, float]]] = []
    weights: List[float] = []
    signals_used: List[str] = []

    if bm25_hits:
        r_bm25 = [(h["id"], float(h["scores"]["hybrid"])) for h in bm25_hits if h["id"] in by_id]
        if r_bm25:
            rankings.append(r_bm25)
            weights.append(1.0)
            signals_used.append("hybrid_rag_sparse_bm25")

    # 2. Dense embeddings (model-isolated; never mixes dims or models)
    if query_dense_vec is not None:
        vec_rows = db.query_all(
            "SELECT chunk_id, dims, vec_blob FROM legal_chunk_embeddings WHERE collection = ? AND model_name = ?",
            (collection, model_name),
        )
        r_dense: List[Tuple[str, float]] = []
        for vr in vec_rows:
            cid = vr["chunk_id"]
            if cid not in by_id:
                continue
            dv = unpack_vector(vr["vec_blob"], int(vr["dims"]))
            r_dense.append((cid, cosine_similarity(query_dense_vec, dv)))
        if r_dense:
            r_dense.sort(key=lambda x: (-x[1], x[0]))
            rankings.append(r_dense)
            weights.append(1.2)
            signals_used.append(f"dense:{model_name}")

    # 3. BGE-M3 native sparse lexical weights
    if query_sparse_weights:
        sp_map = _load_sparse_map(db, collection, model_name)
        r_sp = [(cid, sparse_lexical_score(query_sparse_weights, w)) for cid, w in sp_map.items() if cid in by_id]
        r_sp = [(cid, sc) for cid, sc in r_sp if sc > 0.0]
        if r_sp:
            r_sp.sort(key=lambda x: (-x[1], x[0]))
            rankings.append(r_sp)
            weights.append(0.95)
            signals_used.append(f"native_sparse:{model_name}")

    # 4. BGE-M3 ColBERT multi-vector MaxSim
    if query_multivectors:
        mv_map = _load_multivector_map(db, collection, model_name)
        r_mv = [(cid, multivector_maxsim(query_multivectors, mat)) for cid, mat in mv_map.items() if cid in by_id]
        if r_mv:
            r_mv.sort(key=lambda x: (-x[1], x[0]))
            rankings.append(r_mv)
            weights.append(1.1)
            signals_used.append(f"multivector_maxsim:{model_name}")

    if not rankings:
        return {
            "hits": [],
            "signals_used": [],
            "fusion": "rrf" if use_rrf else "linear",
            "sufficiency": calibrated_sufficiency(query, [], {"decision": "abstain", "reasons": ["no_matching_signals"]}),
            "compatibility": compat,
            "publication_allowed": False,
        }

    if use_rrf:
        fused = reciprocal_rank_fusion(rankings, k=rrf_k, weights=weights)
        ranked = sorted(fused.items(), key=lambda x: (-x[1], x[0]))
    else:
        acc: Dict[str, float] = {}
        for rk, w in zip(rankings, weights):
            for cid, sc in rk:
                acc[cid] = acc.get(cid, 0.0) + w * sc
        ranked = sorted(acc.items(), key=lambda x: (-x[1], x[0]))

    if use_rerank:
        ranked = multilingual_token_rerank(query, ranked[: max(20, limit * 2)], by_id, as_of_date=as_of_date)

    graph_pack: Optional[Dict[str, Any]] = None
    if use_graph and ranked:
        doc_best_chunk: Dict[str, str] = {}
        doc_ranked: List[Tuple[str, float]] = []
        for cid, sc in ranked:
            did = chunk_to_doc.get(cid)
            if did and did not in doc_best_chunk:
                doc_best_chunk[did] = cid
                doc_ranked.append((did, sc))
        pairs = retrieval_pairs08(include_candidate=False)
        expanded_docs = expand_graph_multihop(doc_ranked, query, pairs, max_hops=2, selective=True)
        orig_order = [d for d, _ in doc_ranked]
        exp_order = [d for d, _ in expanded_docs]
        if exp_order != orig_order:
            seen_chunks: set[str] = set()
            rebuilt: List[Tuple[str, float]] = []
            for did, sc in expanded_docs:
                best_cid = doc_best_chunk.get(did) or doc_to_chunk.get(did)
                if best_cid and best_cid not in seen_chunks:
                    seen_chunks.add(best_cid)
                    rebuilt.append((best_cid, sc))
            for cid, sc in ranked:
                if cid not in seen_chunks:
                    seen_chunks.add(cid)
                    rebuilt.append((cid, sc))
            ranked = rebuilt
        graph_pack = multihop_evidence_pack(query, orig_order[:5], max_hops=2)

    decision = decide_v4(query, ranked, by_id, docs=list(by_id.values()))
    sufficiency = calibrated_sufficiency(query, ranked, decision)
    hits = [{**by_id[cid], "score": round(float(sc), 6), "rank": idx} for idx, (cid, sc) in enumerate(ranked[:limit], start=1)]
    return {
        "hits": hits,
        "signals_used": signals_used,
        "fusion": "rrf" if use_rrf else "linear",
        "neural_cross_encoder": False,
        "graph_evidence": graph_pack,
        "decision_v4": decision,
        "sufficiency": sufficiency,
        "compatibility": compat,
        "publication_allowed": False,
    }


def build_cross_encoder_rerank_fn(
    model_name: str = "BAAI/bge-reranker-v2-m3",
    *,
    device: Optional[str] = None,
) -> Callable[[str, Sequence[Tuple[str, float]], Dict[str, Dict[str, Any]]], List[Tuple[str, float]]]:
    """Optional lazy GPU multilingual cross-encoder hook (Colab T4/L4 only; zero CPU import)."""
    from sentence_transformers import CrossEncoder  # type: ignore[import-not-found]
    import torch

    chosen_device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    model = CrossEncoder(model_name, device=chosen_device)

    def _rerank(query: str, candidates: Sequence[Tuple[str, float]], docs_by_id: Dict[str, Dict[str, Any]]) -> List[Tuple[str, float]]:
        pairs = [(query, f"{docs_by_id[cid].get('citation', '')} {docs_by_id[cid].get('text', '')[:1200]}") for cid, _ in candidates if cid in docs_by_id]
        ids = [cid for cid, _ in candidates if cid in docs_by_id]
        if not pairs:
            return list(candidates)
        scores = model.predict(pairs)
        out = [(cid, round(float(sc), 6)) for cid, sc in zip(ids, scores)]
        out.sort(key=lambda x: (-x[1], x[0]))
        return out

    return _rerank
