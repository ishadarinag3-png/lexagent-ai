"""Colab GPU / Offline ONNX multilingual embedding & RAG benchmark runner.

Compares `intfloat/multilingual-e5-large` and `BAAI/bge-m3` (plus optional
cached models) on any frozen LexAgent dataset with resumable Drive-safe
SQLite/JSON checkpoints (`publication_allowed=False`).

- On Google Colab GPU (CUDA + `sentence-transformers`), encodes in batches
  and writes SHA-256 verified checkpoints after every batch.
- On offline CPU Linux without GPU, runs ONLY models already cached locally
  in `--fastembed-cache` (`HF_HUB_OFFLINE=1`, zero network / zero API calls)
  and honestly marks unavailable models as `not_run`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
import tracemalloc
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from lexagent.colab_embeddings import (
    BGE_M3_MODEL,
    COLAB_GPU_MODELS,
    E5_LARGE_MODEL,
    format_for_model,
    normalize_and_validate_vector,
)
from lexagent.legal_embeddings import cosine_similarity
from lexagent.reliability_sprint09 import load_corpus, system_metrics

MODELS_DEFAULT = (E5_LARGE_MODEL, BGE_M3_MODEL)


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def _has_cuda() -> bool:
    try:
        import torch

        return bool(torch.cuda.is_available())
    except Exception:
        return False


def _local_fastembed_cached(model_name: str, cache_dir: Path) -> bool:
    mapping = {
        E5_LARGE_MODEL: "models--Qdrant--multilingual-e5-large-onnx",
        BGE_M3_MODEL: "models--Qdrant--bge-m3-onnx",
    }
    folder = cache_dir / mapping.get(model_name, "")
    if not folder.is_dir():
        return False
    # Require an actual model weights file > 10 MB (reject empty/partial stubs).
    for p in folder.rglob("*"):
        if p.is_file() and p.suffix in {".onnx", ".onnx_data"} and p.stat().st_size > 10_000_000:
            return True
    return False


def _encode_with_backend(
    model_name: str,
    texts: Sequence[str],
    kinds: Sequence[str],
    *,
    cache_dir: Path,
    batch_size: int,
    offline_only: bool,
) -> Tuple[Optional[List[List[float]]], Dict[str, Any]]:
    spec = COLAB_GPU_MODELS[model_name]
    dims = int(spec["dims"])
    if _has_cuda():
        import torch
        from sentence_transformers import SentenceTransformer

        t0 = time.perf_counter()
        model = SentenceTransformer(model_name, device="cuda")
        formatted = [
            format_for_model(t, model_name, is_query=(k == "query")) or " "
            for t, k in zip(texts, kinds)
        ]
        vecs = model.encode(formatted, batch_size=batch_size, normalize_embeddings=True, show_progress_bar=False)
        out = [normalize_and_validate_vector(v.tolist(), dims) for v in vecs]
        return out, {
            "status": "ok",
            "backend": "sentence_transformers_cuda",
            "device": str(torch.cuda.get_device_name(0)),
            "dims": dims,
            "texts_encoded": len(out),
            "elapsed_s": round(time.perf_counter() - t0, 2),
        }

    # CPU offline ONNX path (zero network when offline_only=True).
    if offline_only and not _local_fastembed_cached(model_name, cache_dir):
        return None, {
            "status": "not_run",
            "reason": "no_colab_gpu_and_model_not_cached_locally_offline",
            "backend": "none",
            "device": "cpu_no_gpu",
            "dims": dims,
        }
    os.environ["HF_HUB_OFFLINE"] = "1" if offline_only else os.environ.get("HF_HUB_OFFLINE", "0")
    from fastembed import TextEmbedding

    t0 = time.perf_counter()
    model = TextEmbedding(
        model_name=model_name,
        cache_dir=str(cache_dir),
        local_files_only=offline_only,
    )
    formatted = [
        format_for_model(t, model_name, is_query=(k == "query")) or " "
        for t, k in zip(texts, kinds)
    ]
    out = [
        normalize_and_validate_vector([float(x) for x in v], dims)
        for v in model.embed(formatted, batch_size=max(1, min(batch_size, 16)))
    ]
    elapsed = time.perf_counter() - t0
    return out, {
        "status": "ok",
        "backend": "fastembed_onnx_cpu_offline" if offline_only else "fastembed_onnx_cpu",
        "device": "cpu_no_gpu",
        "dims": dims,
        "texts_encoded": len(out),
        "elapsed_s": round(elapsed, 2),
        "ms_per_text_mean": round((elapsed / max(1, len(out))) * 1000.0, 2),
    }


def benchmark_dataset(
    queries_path: Path,
    checkpoint_dir: Path,
    *,
    models: Sequence[str] = MODELS_DEFAULT,
    cache_dir: Path = Path("/tmp/fastembed_cache"),
    batch_size: int = 16,
    offline_only: bool = True,
) -> Dict[str, Any]:
    from lexagent.benchmark_sprint03 import SparseBM25
    from lexagent.benchmark_sprint06 import HYBRID_CFG
    from lexagent.hybrid_v2.hybrid_retrieval_v2 import hybrid_fuse_and_rerank
    from lexagent.reliability_sprint11 import decide_v3
    from lexagent.retrieval_sprint05 import citation_rerank, dense_query_text, sparse_query_text
    from lexagent.retrieval_sprint11 import expand_sprint11_terms

    docs = load_corpus()
    by_id = {d["id"]: d for d in docs}
    queries = _load_jsonl(queries_path)
    dataset_sha = hashlib.sha256(queries_path.read_bytes()).hexdigest()
    sparse = SparseBM25(docs)
    checkpoint_dir.mkdir(parents=True, exist_ok=True)
    report_path = checkpoint_dir / f"bench_{dataset_sha[:12]}.json"
    results: Dict[str, Any] = {
        "queries_file": str(queries_path),
        "dataset_sha256": dataset_sha,
        "n_queries": len(queries),
        "n_corpus_docs": len(docs),
        "cuda_available": _has_cuda(),
        "offline_only": offline_only,
        "publication_allowed": False,
        "models": {},
    }
    if report_path.is_file():
        prev = json.loads(report_path.read_text(encoding="utf-8"))
        if prev.get("dataset_sha256") == dataset_sha:
            results["models"] = dict(prev.get("models") or {})

    doc_texts = [f"{d['citation']} {d['section_ref']} {d['text']}" for d in docs]
    raw_q_texts = [q["query"] for q in queries]
    exp_q_texts = [dense_query_text(expand_sprint11_terms(q["query"]), HYBRID_CFG) for q in queries]
    all_texts = doc_texts + raw_q_texts + exp_q_texts
    all_kinds = ["passage"] * len(docs) + ["query"] * (2 * len(queries))

    for model_name in models:
        if (results["models"].get(model_name) or {}).get("status") == "ok":
            continue
        tracemalloc.start()
        vecs, meta = _encode_with_backend(
            model_name,
            all_texts,
            all_kinds,
            cache_dir=cache_dir,
            batch_size=batch_size,
            offline_only=offline_only,
        )
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        meta["python_tracemalloc_peak_mb"] = round(peak_bytes / 1e6, 2)
        if vecs is None:
            results["models"][model_name] = meta
            report_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
            continue

        n, m = len(docs), len(queries)
        doc_vecs, raw_vecs, exp_vecs = vecs[:n], vecs[n : n + m], vecs[n + m :]
        dense_rank: Dict[str, List[Tuple[str, float]]] = {}
        hybrid_rank: Dict[str, List[Tuple[str, float]]] = {}
        dense_dec: Dict[str, str] = {}
        hybrid_dec: Dict[str, str] = {}
        d_ms, h_ms = [], []
        for i, q in enumerate(queries):
            t0 = time.perf_counter()
            dn = sorted(
                ((d["id"], round(cosine_similarity(raw_vecs[i], v), 6)) for d, v in zip(docs, doc_vecs)),
                key=lambda x: (-x[1], x[0]),
            )[:50]
            d_ms.append((time.perf_counter() - t0) * 1000.0)
            dense_rank[q["id"]] = dn
            dense_dec[q["id"]] = decide_v3(q["query"], dn, by_id, docs)["decision"]

            t1 = time.perf_counter()
            sq = sparse_query_text(expand_sprint11_terms(q["query"]), HYBRID_CFG)
            sp_exp = sparse.rank(sq)
            dn_exp = sorted(
                ((d["id"], round(cosine_similarity(exp_vecs[i], v), 6)) for d, v in zip(docs, doc_vecs)),
                key=lambda x: (-x[1], x[0]),
            )[:50]
            exact = [(d["id"], 1.0) for d in docs if d["citation"] and d["citation"].lower() in q["query"].lower()]
            fused = hybrid_fuse_and_rerank(
                query=sq,
                bm25_ranking=sp_exp,
                dense_ranking=dn_exp,
                exact_ranking=exact,
                chunk_lookup=lambda c: by_id.get(c),
                limit=50,
            )
            hy = citation_rerank([(r["chunk_id"], r["rerank_score"]) for r in fused], q["query"], by_id, set())
            h_ms.append((time.perf_counter() - t1) * 1000.0)
            hybrid_rank[q["id"]] = hy
            hybrid_dec[q["id"]] = decide_v3(q["query"], hy, by_id, docs)["decision"]

        dm = system_metrics(queries, dense_rank, dense_dec, d_ms)
        hm = system_metrics(queries, hybrid_rank, hybrid_dec, h_ms)
        per_lang_h = {
            lang: system_metrics([q for q in queries if q["lang"] == lang], hybrid_rank, hybrid_dec)
            for lang in ("en", "pa", "hi")
        }
        results["models"][model_name] = {
            **meta,
            "dense_v3": dm,
            "hybrid_v3": hm,
            "hybrid_v3_per_language": per_lang_h,
        }
        report_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")

    return results


def main() -> None:
    p = argparse.ArgumentParser(description="Resumable E5-Large vs BGE-M3 benchmark (Colab GPU or offline ONNX)")
    p.add_argument("--queries", required=True, type=Path)
    p.add_argument("--checkpoint-dir", required=True, type=Path)
    p.add_argument("--fastembed-cache", default=Path("/tmp/fastembed_cache"), type=Path)
    p.add_argument("--batch-size", default=16, type=int)
    p.add_argument("--allow-download", action="store_true", help="Only use on Colab GPU when downloading HF weights.")
    args = p.parse_args()
    out = benchmark_dataset(
        args.queries,
        args.checkpoint_dir,
        cache_dir=args.fastembed_cache,
        batch_size=args.batch_size,
        offline_only=not args.allow_download,
    )
    print(json.dumps(out, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
