from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence


RANK_CONSTANT = 60


@dataclass(frozen=True)
class RRFResult:
    rank: int
    patent_id: str
    score: float


def reciprocal_rank_fusion(
    rankings: Sequence[Sequence[str]],
    document_order: Sequence[str],
    *,
    top_k: int,
) -> list[RRFResult]:
    """Fuse rankings with fixed-k Reciprocal Rank Fusion.

    Each document receives ``1 / (60 + rank)`` from every ranking containing
    it. Duplicate IDs within one ranking contribute only at their first
    occurrence. Equal scores are resolved by ``document_order``.
    """
    if top_k <= 0:
        raise ValueError("top_k must be positive")
    if not rankings:
        raise ValueError("At least one ranking is required")
    if not document_order:
        raise ValueError("document_order must not be empty")
    if any(
        not isinstance(patent_id, str) or not patent_id
        for patent_id in document_order
    ):
        raise ValueError("document_order must contain non-empty string IDs")
    if len(set(document_order)) != len(document_order):
        raise ValueError("document_order must not contain duplicate IDs")

    known_ids = set(document_order)
    scores: dict[str, float] = {}
    for ranking in rankings:
        if not ranking:
            raise ValueError("Rankings must not be empty")
        seen: set[str] = set()
        unique_rank = 0
        for patent_id in ranking:
            if not isinstance(patent_id, str) or not patent_id:
                raise ValueError("Rankings must contain non-empty string IDs")
            if patent_id not in known_ids:
                raise ValueError(f"Ranking contains unknown document ID: {patent_id}")
            if patent_id in seen:
                continue
            seen.add(patent_id)
            unique_rank += 1
            scores[patent_id] = scores.get(patent_id, 0.0) + 1.0 / (
                RANK_CONSTANT + unique_rank
            )

    stable_index = {
        patent_id: index for index, patent_id in enumerate(document_order)
    }
    ranked_ids = sorted(
        scores,
        key=lambda patent_id: (-scores[patent_id], stable_index[patent_id]),
    )[: min(top_k, len(scores))]
    return [
        RRFResult(rank=rank, patent_id=patent_id, score=scores[patent_id])
        for rank, patent_id in enumerate(ranked_ids, start=1)
    ]
