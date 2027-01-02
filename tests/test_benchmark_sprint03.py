"""Sprint 03 benchmark160: dataset counts, metric toy, runner smoke (offline)."""
import json, os
from collections import Counter
from pathlib import Path

import pytest

from lexagent.benchmark_sprint03 import (
    CATEGORIES, DATA, fabricated_citation, load_dataset, ndcg_at_k, run_benchmark)
from lexagent.legal_eval import recall_at_k, reciprocal_rank


def test_dataset_counts_and_freeze():
    docs, eval_q, dev_q, edges, manifest = load_dataset()  # verifies frozen hashes
    assert len(eval_q) == 162 and len(dev_q) == 36
    assert Counter(q["lang"] for q in eval_q) == {"en": 54, "pa": 54, "hi": 54}
    for cat, per_lang in CATEGORIES.items():
        assert sum(1 for q in eval_q if q["category"] == cat) == per_lang * 3
    assert all(q["provenance"] in {"manuscript-topic", "ZIP-heldout", "synthetic-adversarial"}
               for q in eval_q)
    assert all(q["human_reviewed"] is False and q["publication_allowed"] is False for q in eval_q)
    assert manifest["human_review"] == "0/162" and manifest["publication_allowed"] is False
    # dev/eval separate: no identical query text, disjoint ids
    assert not ({q["query"] for q in dev_q} & {q["query"] for q in eval_q})
    assert not ({q["id"] for q in dev_q} & {q["id"] for q in eval_q})
    # corpus labelled real/synthetic per doc; only Art.14/21 real
    assert {d["label"] for d in docs} == {"real", "synthetic"}
    assert sum(1 for d in docs if d["label"] == "real") == 2
    doc_ids = {d["id"] for d in docs}
    assert all(set(q["relevance"]) <= doc_ids for q in eval_q + dev_q)
    assert edges and all(e["relation"] in {"cites", "supersedes", "overrules", "follows"} for e in edges)


def test_metric_toy():
    ranked = ["a", "b", "c", "d"]
    assert recall_at_k(ranked, ["b", "d"], 1) == 0.0
    assert recall_at_k(ranked, ["b", "d"], 5) == 1.0
    assert reciprocal_rank(ranked, ["c"]) == pytest.approx(1 / 3)
    assert ndcg_at_k(["a", "b"], {"a": 2, "b": 1}) == pytest.approx(1.0)
    assert ndcg_at_k(["b", "a"], {"a": 2, "b": 1}) < 1.0
    assert ndcg_at_k([], {"a": 2}) == 0.0
    assert fabricated_citation("2098 INSC 7777 held bail", {"2099 insc 9001"})
    assert not fabricated_citation("[SYN-S03-BAIL] bail", {"[syn-s03-bail]"})


def test_runner_smoke_subword_labelled(tmp_path, monkeypatch):
    monkeypatch.setenv("BENCHMARK160_NO_NEURAL", "1")  # smoke must not need neural venv
    import shutil
    for name in ("corpus.jsonl", "eval_queries.jsonl", "dev_queries.jsonl",
                 "graph_edges.jsonl", "manifest.json"):
        shutil.copy(DATA / name, tmp_path / name)
    r = run_benchmark(tmp_path, write_results=True)
    assert r["dense"]["backend"] == "subword_non_neural_fallback"
    assert r["dense"]["neural"] is False
    assert set(r["eval"]) == {"sparse", "dense", "hybrid", "hybrid_graph"}
    for m in r["eval"].values():
        for k in ("recall@1", "recall@5", "recall@10", "mrr", "ndcg@10",
                  "citation_accuracy", "correct_abstention", "fp_rate", "fn_rate"):
            assert 0.0 <= m[k] <= 1.0
        assert m["answerable_queries"] == 141
    assert (tmp_path / "results.json").exists()
    assert r["human_review"] == "0/162" and r["publication_allowed"] is False
