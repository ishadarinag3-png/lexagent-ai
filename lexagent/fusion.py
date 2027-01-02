"""Runtime fusion parity (Master Order, Muse lane).

Benchmarks (hybrid_v2) fuse per-signal rankings with Reciprocal Rank
Fusion, while the runtime historically served a hand-weighted linear
blend -- reported metrics therefore did not describe served ranking
(Sprint08/09 audit, Lane C gap matrix). This module exposes the exact
benchmark RRF implementation to the runtime so both paths share one
fusion definition. It is additive and flag-gated in legal_rag.search
(fusion_mode="linear" remains the default until an ablation on frozen
held-out data proves RRF benefit without FP regression).
"""
from __future__ import annotations

from typing import Dict, List, Sequence, Tuple

from lexagent.hybrid_v2.hybrid_retrieval_v2 import reciprocal_rank_fusion

__all__ = ["reciprocal_rank_fusion", "rank_signal", "fuse_signal_scores"]


def rank_signal(scores: Dict[str, float]) -> List[Tuple[str, float]]:
    """Deterministic ranking from a score dict (score desc, id asc)."""
    return sorted(
        ((str(k), float(v)) for k, v in scores.items() if float(v) > 0.0),
        key=lambda kv: (-kv[1], kv[0]),
    )


def fuse_signal_scores(
    signal_scores: Sequence[Dict[str, float]],
    *,
    k: int = 60,
    weights: Sequence[float] | None = None,
) -> Dict[str, float]:
    """RRF over per-signal score dicts, identical math to benchmark path."""
    if k <= 0:
        raise ValueError("rrf k must be positive")
    rankings = [rank_signal(s) for s in signal_scores]
    return reciprocal_rank_fusion(rankings, k=k, weights=list(weights) if weights else None)
