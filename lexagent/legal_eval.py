"""Hybrid RAG evaluation lane for LexAgent Sprint 01 (strict ₹0, offline).

Measures the existing ``HybridLegalRAG`` retrieval paths and the
``IndependentLegalVerifier`` against a small, explicitly synthetic fixture
(``tests/fixtures/legal_eval_fixture.json``). The only real legal text in the
fixture is the short exact text of Constitution of India Articles 14 and 21
(public legal text); every other chunk is an invented paraphrase labelled
[SYNTHETIC], and the judgment citations (2099 INSC 9001/9002) are obviously
fictional. Nothing here is publishable law: ``publication_allowed`` is False.

Honesty constraints baked into this lane:

- Documents are ingested with ``authenticity_confirmed=False`` (Gate 0): the
  fixture corpus is NOT authenticated primary-source evidence. Note that
  ``HybridLegalRAG.search(evidence_only=True)`` filters on collection
  (``authoritative_source``) only; it does not filter on
  ``authenticity_confirmed``. The verifier therefore reports supported claims
  as ``verified_local_corpus_pending_authenticity``, never
  ``verified_primary_source``, for this corpus.
- The dense path is the local ``SubwordDenseEmbedder``
  (``neural_transformer=False``). No neural transformer embedding is executed:
  fastembed is not installed/pinned in this environment, and this lane makes
  no neural-embedding claim.
- Per-path rankings (bm25 / tfidf / dense) re-sort the candidate set returned
  by the hybrid search (``limit=10``) by that path's component score. They are
  therefore rankings *within the hybrid-returned candidate set*, not
  independent full-corpus rankings for each path.
- No live API, no network, no paid service is used anywhere in this module.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from lexagent.db import Database
from lexagent.legal_rag import HybridLegalRAG
from lexagent.legal_verifier import IndependentLegalVerifier

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_FIXTURE_PATH = REPO_ROOT / "tests" / "fixtures" / "legal_eval_fixture.json"

# Retrieval paths evaluated, mapped to the component score key returned by
# HybridLegalRAG.search in each result's "scores" dict.
RETRIEVAL_PATHS: Dict[str, str] = {
    "bm25": "fts_bm25",
    "tfidf": "semantic_tfidf",
    "dense": "dense_vector",
    "hybrid": "hybrid",
}

SEARCH_LIMIT = 10
RECALL_CUTOFFS = (1, 5, 10)

# Transparent mapping from IndependentLegalVerifier adjudicator outcomes
# (result["status"], i.e. stage3 outcome) to evaluation predictions.
# Observed status values in legal_verifier._stage3_adjudicate:
#   verified_primary_source, verified_local_corpus_pending_authenticity,
#   rejected_contradicted, outdated_law_flagged, discrepancy_detected,
#   abstained_insufficient_evidence, quarantined_disagreement.
SUPPORTED_STATUSES = frozenset(
    {"verified_primary_source", "verified_local_corpus_pending_authenticity"}
)
ABSTAIN_STATUSES = frozenset(
    {"abstained_insufficient_evidence", "quarantined_disagreement"}
)
# Every other status (rejected_contradicted, outdated_law_flagged,
# discrepancy_detected, and any future unknown status) is predicted
# "not_supported": the verifier did not support the claim and did not abstain.


def load_fixture(path: Optional[Path | str] = None) -> Dict[str, Any]:
    """Load the synthetic evaluation fixture JSON."""
    fixture_path = Path(path) if path is not None else DEFAULT_FIXTURE_PATH
    with fixture_path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def recall_at_k(ranked_keys: Sequence[str], expected_keys: Sequence[str], k: int) -> float:
    """Fraction of expected keys present in the top-k of ``ranked_keys``."""
    expected = list(dict.fromkeys(expected_keys))
    if not expected or k <= 0:
        return 0.0
    top = set(ranked_keys[:k])
    return sum(1 for key in expected if key in top) / len(expected)


def reciprocal_rank(ranked_keys: Sequence[str], expected_keys: Sequence[str]) -> float:
    """Reciprocal rank of the first expected key (0.0 if none is ranked)."""
    expected = set(expected_keys)
    for idx, key in enumerate(ranked_keys, start=1):
        if key in expected:
            return 1.0 / idx
    return 0.0


def build_eval_rag(db: Database, fixture: Dict[str, Any]) -> Dict[str, Any]:
    """Ingest the fixture corpus into a fresh HybridLegalRAG.

    Documents go into collection ``authoritative_source`` (the only collection
    ``search(evidence_only=True)`` reads) with
    ``authenticity_confirmed=False`` — Gate 0 honesty: this synthetic corpus
    is not authenticated evidence of law.

    Returns a dict with the rag instance plus chunk_key <-> chunk_id maps.
    Chunk ids follow the rag's ``f"{doc_id}_c{idx:04d}"`` scheme (1-based).
    """
    rag = HybridLegalRAG(db)
    chunk_id_by_key: Dict[str, str] = {}
    chunk_key_by_id: Dict[str, str] = {}
    for doc in fixture["documents"]:
        joined_text = "\n".join(str(ch["text"]) for ch in doc["chunks"])
        sha256 = hashlib.sha256(
            f"{doc['key']}\n{joined_text}".encode("utf-8")
        ).hexdigest()
        chunk_type = "paragraph" if doc["doc_kind"] == "judgment" else "section"
        chunks = [
            {
                "chunk_type": chunk_type,
                "section_ref": ch.get("section_ref", ""),
                "page_no": idx,
                "text": ch["text"],
            }
            for idx, ch in enumerate(doc["chunks"], start=1)
        ]
        doc_id = rag.add_document_chunks(
            canonical_key=f"legal_eval:{doc['key']}",
            sha256=sha256,
            source_code=doc.get("source_code", "synthetic_fixture"),
            title=doc["title"],
            doc_kind=doc["doc_kind"],
            collection="authoritative_source",
            chunks=chunks,
            jurisdiction="India",
            citation=doc.get("citation", ""),
            effective_date=doc.get("effective_date", ""),
            hierarchy_rank=int(doc.get("hierarchy_rank", 10)),
            authenticity_confirmed=False,
        )
        for idx, ch in enumerate(doc["chunks"], start=1):
            chunk_id = f"{doc_id}_c{idx:04d}"
            chunk_id_by_key[ch["chunk_key"]] = chunk_id
            chunk_key_by_id[chunk_id] = ch["chunk_key"]
    return {
        "rag": rag,
        "chunk_id_by_key": chunk_id_by_key,
        "chunk_key_by_id": chunk_key_by_id,
    }


def _rank_keys_by_path(
    results: List[Dict[str, Any]], chunk_key_by_id: Dict[str, str]
) -> Dict[str, List[str]]:
    """Re-sort hybrid-returned results by each path's component score.

    Ties break by hybrid score, then chunk_key, so rankings are deterministic.
    """
    rankings: Dict[str, List[str]] = {}
    for path, score_key in RETRIEVAL_PATHS.items():
        ordered = sorted(
            results,
            key=lambda r: (
                -float(r["scores"].get(score_key, 0.0)),
                -float(r["scores"].get("hybrid", 0.0)),
                chunk_key_by_id.get(r["id"], r["id"]),
            ),
        )
        rankings[path] = [chunk_key_by_id.get(r["id"], r["id"]) for r in ordered]
    return rankings


def evaluate_retrieval(
    rag: HybridLegalRAG,
    fixture: Dict[str, Any],
    chunk_key_by_id: Dict[str, str],
) -> Dict[str, Any]:
    """Recall@1/5/10 + MRR per retrieval path, plus citation accuracy.

    Each query is searched once with ``evidence_only=True, limit=10``; the
    bm25/tfidf/dense rankings re-sort that returned candidate set by the
    path's component score (see module docstring for the limitation).
    """
    queries = fixture["queries"]
    per_path: Dict[str, Dict[str, List[float]]] = {
        path: {f"recall@{k}": [] for k in RECALL_CUTOFFS} | {"mrr": []}
        for path in RETRIEVAL_PATHS
    }
    citation_hits: Dict[str, List[float]] = {path: [] for path in RETRIEVAL_PATHS}
    detail: List[Dict[str, Any]] = []

    for query in queries:
        results = rag.search(query["query"], evidence_only=True, limit=SEARCH_LIMIT)
        rankings = _rank_keys_by_path(results, chunk_key_by_id)
        expected = list(query["expected_chunk_keys"])
        row: Dict[str, Any] = {
            "id": query["id"],
            "kind": query["kind"],
            "language": query.get("language", "en"),
            "query": query["query"],
            "expected_chunk_keys": expected,
            "rankings": rankings,
            "top1": {
                path: (ranked[0] if ranked else None)
                for path, ranked in rankings.items()
            },
            "metrics": {},
        }
        for path, ranked in rankings.items():
            row_metrics: Dict[str, float] = {}
            for k in RECALL_CUTOFFS:
                value = recall_at_k(ranked, expected, k)
                per_path[path][f"recall@{k}"].append(value)
                row_metrics[f"recall@{k}"] = round(value, 4)
            rr = reciprocal_rank(ranked, expected)
            per_path[path]["mrr"].append(rr)
            row_metrics["reciprocal_rank"] = round(rr, 4)
            row["metrics"][path] = row_metrics
            if query["kind"] == "exact_citation":
                citation_hits[path].append(
                    1.0 if ranked and ranked[0] in expected else 0.0
                )
        detail.append(row)

    def _mean(values: List[float]) -> float:
        return round(sum(values) / len(values), 4) if values else 0.0

    paths = {
        path: {metric: _mean(values) for metric, values in metrics.items()}
        for path, metrics in per_path.items()
    }
    citation_accuracy = {
        path: _mean(hits) for path, hits in citation_hits.items()
    }
    return {
        "query_count": len(queries),
        "search_limit": SEARCH_LIMIT,
        "paths": paths,
        "citation_accuracy": citation_accuracy,
        "citation_query_count": len(citation_hits["hybrid"]),
        "per_query": detail,
        "note": (
            "bm25/tfidf/dense rankings re-sort the hybrid search candidate set "
            f"(limit={SEARCH_LIMIT}) by component score; they are not independent "
            "full-corpus rankings. Dense path is the local subword embedder "
            "(neural_transformer=False), not a neural transformer."
        ),
    }


def _predicted_label(status: str) -> str:
    if status in SUPPORTED_STATUSES:
        return "supported"
    if status in ABSTAIN_STATUSES:
        return "abstain"
    return "not_supported"


def evaluate_verification(
    verifier: IndependentLegalVerifier, fixture: Dict[str, Any]
) -> Dict[str, Any]:
    """Verify each fixture claim (persist=False) and score the outcomes.

    Prediction mapping (see SUPPORTED_STATUSES / ABSTAIN_STATUSES above):
    supported statuses -> "supported"; abstention statuses -> "abstain";
    anything else -> "not_supported".
    """
    claims = fixture["claims"]
    confusion: Dict[str, Dict[str, int]] = {
        "supported": {"supported": 0, "not_supported": 0, "abstain": 0},
        "not_supported": {"supported": 0, "not_supported": 0, "abstain": 0},
    }
    detail: List[Dict[str, Any]] = []
    status_counts: Dict[str, int] = {}

    for claim in claims:
        result = verifier.verify_claim(claim["claim"], persist=False)
        status = str(result["status"])
        predicted = _predicted_label(status)
        expected = str(claim["expected"])
        confusion[expected][predicted] += 1
        status_counts[status] = status_counts.get(status, 0) + 1
        detail.append(
            {
                "id": claim["id"],
                "kind": claim["kind"],
                "claim": claim["claim"],
                "expected": expected,
                "status": status,
                "stage1_verdict": str(result["stage1"].get("verdict", "")),
                "stage2_verdict": str(result["stage2"].get("verdict", "")),
                "predicted": predicted,
            }
        )

    total = len(claims)
    supported_total = sum(confusion["supported"].values())
    not_supported_total = sum(confusion["not_supported"].values())
    abstentions = (
        confusion["supported"]["abstain"] + confusion["not_supported"]["abstain"]
    )
    false_verifications = confusion["not_supported"]["supported"]

    def _rate(numerator: int, denominator: int) -> float:
        return round(numerator / denominator, 4) if denominator else 0.0

    return {
        "claim_count": total,
        "supported_claim_count": supported_total,
        "not_supported_claim_count": not_supported_total,
        "confusion": confusion,
        "status_counts": status_counts,
        "false_verification_rate": _rate(false_verifications, not_supported_total),
        "abstention_rate": _rate(abstentions, total),
        "supported_recall": _rate(
            confusion["supported"]["supported"], supported_total
        ),
        "per_claim": detail,
        "prediction_mapping": {
            "supported_statuses": sorted(SUPPORTED_STATUSES),
            "abstain_statuses": sorted(ABSTAIN_STATUSES),
            "other_statuses": "not_supported",
        },
    }


def run_evaluation(
    db_path: Optional[Path | str] = None,
    fixture_path: Optional[Path | str] = None,
) -> Dict[str, Any]:
    """Run the full evaluation on a fresh DB (tempfile unless db_path given).

    Deterministic: random document/claim ids generated during ingestion and
    verification are never included in the returned dict.
    """
    fixture = load_fixture(fixture_path)

    def _run(path: Path) -> Dict[str, Any]:
        db = Database(path)
        built = build_eval_rag(db, fixture)
        rag: HybridLegalRAG = built["rag"]
        verifier = IndependentLegalVerifier(rag, db)
        retrieval = evaluate_retrieval(rag, fixture, built["chunk_key_by_id"])
        verification = evaluate_verification(verifier, fixture)
        return {
            "fixture": fixture["metadata"],
            "corpus": {
                "document_count": len(fixture["documents"]),
                "chunk_count": len(built["chunk_id_by_key"]),
                "collection": "authoritative_source",
                "authenticity_confirmed": False,
                "note": (
                    "Synthetic fixture corpus ingested with "
                    "authenticity_confirmed=False (Gate 0). evidence_only search "
                    "filters by collection only, not by authenticity."
                ),
            },
            "embedder": {
                "model_name": getattr(rag.embedder, "model_name", "unknown"),
                "neural_transformer": bool(
                    getattr(rag.embedder, "neural_transformer", False)
                ),
            },
            "retrieval": retrieval,
            "citation_accuracy": retrieval["citation_accuracy"],
            "verification": verification,
            "neural_embedding": {
                "executed": False,
                "reason": (
                    "fastembed not installed/pinned; subword dense only "
                    "(SubwordDenseEmbedder, neural_transformer=False)"
                ),
            },
            "publication_allowed": False,
        }

    if db_path is not None:
        return _run(Path(db_path))
    with tempfile.TemporaryDirectory(prefix="lexagent-legal-eval-") as tmp:
        return _run(Path(tmp) / "legal_eval.db")


def format_markdown_report(results: Dict[str, Any]) -> str:
    """Render evaluation results as a Markdown report with metric tables."""
    fixture = results["fixture"]
    retrieval = results["retrieval"]
    verification = results["verification"]
    lines: List[str] = [
        "# LexAgent Hybrid RAG Evaluation (synthetic fixture)",
        "",
        f"- Fixture: {fixture['name']} v{fixture['version']} "
        f"(synthetic={str(fixture['synthetic']).lower()}, "
        f"publication_allowed={str(results['publication_allowed']).lower()})",
        f"- Corpus: {results['corpus']['document_count']} documents, "
        f"{results['corpus']['chunk_count']} chunks, "
        "authenticity_confirmed=false (Gate 0)",
        f"- Embedder: {results['embedder']['model_name']} "
        f"(neural_transformer={str(results['embedder']['neural_transformer']).lower()}); "
        f"neural embedding executed: {str(results['neural_embedding']['executed']).lower()} "
        f"— {results['neural_embedding']['reason']}",
        "",
        f"## Retrieval ({retrieval['query_count']} queries, "
        f"search limit={retrieval['search_limit']})",
        "",
        "| Path | Recall@1 | Recall@5 | Recall@10 | MRR | Citation top-1 accuracy |",
        "|---|---|---|---|---|---|",
    ]
    for path in RETRIEVAL_PATHS:
        metrics = retrieval["paths"][path]
        lines.append(
            f"| {path} | {metrics['recall@1']:.4f} | {metrics['recall@5']:.4f} | "
            f"{metrics['recall@10']:.4f} | {metrics['mrr']:.4f} | "
            f"{retrieval['citation_accuracy'][path]:.4f} |"
        )
    lines += [
        "",
        f"Citation accuracy is over {retrieval['citation_query_count']} "
        "exact_citation queries (top-1 in expected set).",
        "",
        f"## Verification ({verification['claim_count']} claims: "
        f"{verification['supported_claim_count']} supported, "
        f"{verification['not_supported_claim_count']} not_supported)",
        "",
        "| Metric | Value |",
        "|---|---|",
        f"| False-verification rate | {verification['false_verification_rate']:.4f} |",
        f"| Abstention rate | {verification['abstention_rate']:.4f} |",
        f"| Supported recall | {verification['supported_recall']:.4f} |",
        "",
        "| Expected \\ Predicted | supported | not_supported | abstain |",
        "|---|---|---|---|",
    ]
    for expected in ("supported", "not_supported"):
        row = verification["confusion"][expected]
        lines.append(
            f"| {expected} | {row['supported']} | {row['not_supported']} | "
            f"{row['abstain']} |"
        )
    lines += [
        "",
        "Verifier status counts: "
        + ", ".join(
            f"{status}={count}"
            for status, count in sorted(verification["status_counts"].items())
        ),
        "",
        "| Claim | Kind | Expected | Status | Predicted |",
        "|---|---|---|---|---|",
    ]
    for row in verification["per_claim"]:
        lines.append(
            f"| {row['id']} | {row['kind']} | {row['expected']} | "
            f"{row['status']} | {row['predicted']} |"
        )
    lines.append("")
    return "\n".join(lines)
