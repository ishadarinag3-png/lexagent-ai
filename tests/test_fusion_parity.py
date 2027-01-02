"""Master Order: runtime/benchmark RRF fusion parity."""
import pytest

from lexagent.fusion import fuse_signal_scores, rank_signal
from lexagent.hybrid_v2.hybrid_retrieval_v2 import reciprocal_rank_fusion


def test_fusion_matches_benchmark_rrf_exactly():
    bm25 = {"a": 0.9, "b": 0.5, "c": 0.1}
    dense = {"b": 0.95, "a": 0.4}
    exact = {"c": 1.0}
    got = fuse_signal_scores([bm25, dense, exact], k=60, weights=[1.0, 1.15, 1.35])
    want = reciprocal_rank_fusion(
        [rank_signal(bm25), rank_signal(dense), rank_signal(exact)],
        k=60, weights=[1.0, 1.15, 1.35],
    )
    assert got == want


def test_rank_signal_deterministic_and_positive_only():
    assert rank_signal({"b": 0.5, "a": 0.5, "z": 0.0, "y": -1.0}) == [("a", 0.5), ("b", 0.5)]


def test_fuse_rejects_bad_k():
    with pytest.raises(ValueError):
        fuse_signal_scores([{"a": 1.0}], k=0)


def test_rrf_rewards_cross_signal_agreement():
    # 'b' is second in both signals; 'a' first in one, absent in other.
    fused = fuse_signal_scores([{"a": 1.0, "b": 0.9}, {"c": 1.0, "b": 0.9}], k=60)
    assert fused["b"] > fused["a"]
