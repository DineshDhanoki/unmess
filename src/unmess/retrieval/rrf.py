"""Transparent reciprocal-rank fusion independent of raw score scales."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class FusedRank:
    point_id: str
    score: float
    dense_rank: int | None
    sparse_rank: int | None


def reciprocal_rank_fusion(
    dense_ids: Sequence[str], sparse_ids: Sequence[str], *, k: int
) -> list[FusedRank]:
    """Fuse zero-based positions using score = sum(1 / (k + position))."""
    if k <= 0:
        raise ValueError("RRF k must be positive")
    dense_ranks = {point_id: rank for rank, point_id in enumerate(dense_ids, 1)}
    sparse_ranks = {point_id: rank for rank, point_id in enumerate(sparse_ids, 1)}
    point_ids = set(dense_ranks) | set(sparse_ranks)
    fused = [
        FusedRank(
            point_id=point_id,
            score=(
                (1 / (k + dense_ranks[point_id] - 1) if point_id in dense_ranks else 0)
                + (1 / (k + sparse_ranks[point_id] - 1) if point_id in sparse_ranks else 0)
            ),
            dense_rank=dense_ranks.get(point_id),
            sparse_rank=sparse_ranks.get(point_id),
        )
        for point_id in point_ids
    ]
    return sorted(fused, key=lambda item: (-item.score, item.point_id))
