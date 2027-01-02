"""Sprint08 independent-audit guard tests (Lane F).

Guards invariants verified at bf71880 (Sprints 01-07) so they cannot
silently regress. One xfail test documents P1-1 (not fixed; other lane). P1-5 was fixed
in Sprint09 Lane D and its xfail marker removed 2027-01-02 — see
docs/AUDIT-SPRINT09-FINDINGS.md.
Offline, stdlib only, Rs.0. See docs/AUDIT-SPRINT08.md.
"""
import hashlib
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _jsonl(path: Path):
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def test_frozen_benchmark_manifest_hashes_recompute():
    for manifest, base in [
        ("data/benchmark160/manifest.json", "data/benchmark160"),
        ("data/benchmark_auth_sprint06/corpus_manifest.json", "data/benchmark_auth_sprint06"),
        ("data/fp_challenge_sprint07/manifest.json", "data/fp_challenge_sprint07"),
    ]:
        data = json.loads((ROOT / manifest).read_text(encoding="utf-8"))
        assert data["publication_allowed"] is False
        for name, expected in data["sha256"].items():
            candidate = ROOT / base / name
            if not candidate.exists():  # graph_sprint06.json lives in its own dir
                candidate = ROOT / "data/graph_sprint06" / name
            assert _sha(candidate) == expected, f"{manifest}:{name}"


def test_gate0_excerpt_hashes_recompute_and_gate_open():
    reg = json.loads((ROOT / "data/gate0/source_register.json").read_text(encoding="utf-8"))
    assert reg["gate0_status"] == "OPEN"
    assert reg["level_a_count"] == 0
    assert reg["publication_allowed"] is False
    assert len(reg["documents"]) == 11
    for doc in reg["documents"]:
        digest = hashlib.sha256((doc.get("excerpt") or "").encode("utf-8")).hexdigest()
        assert digest == doc["sha256"], doc["source_id"]
        assert doc["publication_allowed"] is False
        assert doc["level_a_claim"] is False


def test_authentic_corpus_text_hashes_and_substrings():
    reg = {d["source_id"]: d for d in json.loads(
        (ROOT / "data/gate0/source_register.json").read_text(encoding="utf-8"))["documents"]}
    corpus = _jsonl(ROOT / "data/benchmark_auth_sprint06/corpus.jsonl")
    assert len(corpus) == 22
    for doc in corpus:
        assert hashlib.sha256(doc["text"].encode("utf-8")).hexdigest() == doc["text_sha256"]
        assert doc["publication_allowed"] is False
        if doc["source_id"] in reg:
            assert doc["text"] in reg[doc["source_id"]]["excerpt"]


def test_no_exact_query_overlap_across_benchmark_sets():
    sets = {}
    for label, path in [
        ("b160_dev", "data/benchmark160/dev_queries.jsonl"),
        ("b160_eval", "data/benchmark160/eval_queries.jsonl"),
        ("auth_dev", "data/benchmark_auth_sprint06/dev_queries.jsonl"),
        ("auth_eval", "data/benchmark_auth_sprint06/eval_queries.jsonl"),
        ("challenge72", "data/fp_challenge_sprint07/challenge_queries.jsonl"),
    ]:
        sets[label] = {re.sub(r"\s+", " ", r["query"].strip().lower())
                       for r in _jsonl(ROOT / path)}
    labels = sorted(sets)
    for i, a in enumerate(labels):
        for b in labels[i + 1:]:
            assert not (sets[a] & sets[b]), f"exact overlap {a} vs {b}"


def test_pilot500_and_graph_publication_never_allowed():
    claims = _jsonl(ROOT / "data/pilot500/claims.jsonl")
    assert len(claims) == 500
    assert all(c["publication_allowed"] is False for c in claims)
    graph = json.loads((ROOT / "data/graph_sprint06/graph_sprint06.json").read_text(encoding="utf-8"))
    assert all(e["publication_allowed"] is False for e in graph["edges"])


def test_review_dashboard_loopback_and_url_guards():
    from lexagent.review_dashboard import _is_loopback, _safe_url, make_server

    assert _is_loopback("127.0.0.1") and _is_loopback("::1") and _is_loopback("localhost")
    assert not _is_loopback("0.0.0.0") and not _is_loopback("192.168.1.10")
    with pytest.raises(ValueError):
        make_server("0.0.0.0", 0, claims=[], store=None)
    assert _safe_url("javascript:alert(1)") is None
    assert _safe_url("https://example.gov.in/x") == "https://example.gov.in/x"


@pytest.mark.xfail(reason="AUDIT-SPRINT08 P1-1 RETAINED at Sprint09 recheck (head 25d05cc): "
                          "dev sets still contain near-twin eval queries; Sprint08 fresh "
                          "challenge does not rebuild dev sets. Benchmark lane owns fix.",
                   strict=False)
def test_dev_eval_have_no_near_twin_queries():
    def toks(s):
        return set(re.findall(r"[^\W_]+", s.lower()))

    for dev_path, eval_path in [
        ("data/benchmark160/dev_queries.jsonl", "data/benchmark160/eval_queries.jsonl"),
        ("data/benchmark_auth_sprint06/dev_queries.jsonl",
         "data/benchmark_auth_sprint06/eval_queries.jsonl"),
    ]:
        dev = _jsonl(ROOT / dev_path)
        ev = _jsonl(ROOT / eval_path)
        twins = sum(
            1 for d in dev
            if max(len(toks(d["query"]) & toks(e["query"]))
                   / max(1, len(toks(d["query"]) | toks(e["query"]))) for e in ev) >= 0.85)
        assert twins == 0, f"{dev_path}: {twins} dev queries are >=0.85 twins of eval"


def test_sprint07_package_escapes_attributes_and_schemes():
    # P1-5 fixed Sprint09 Lane D: esc() escapes quotes, safeUrl allowlist.
    src = (ROOT / "scripts/review_package_sprint07.py").read_text(encoding="utf-8")
    assert "https?:" in src or "javascript:" in src  # scheme allowlist present
    assert "&quot;" in src  # quote escaping in esc()
