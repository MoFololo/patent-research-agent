from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Mapping, Sequence

import numpy as np
from numpy.typing import ArrayLike, NDArray


@dataclass(frozen=True)
class SearchResult:
    rank: int
    patent_id: str
    score: float


def cosine_top_k(
    query_vector: ArrayLike,
    document_vectors: ArrayLike,
    patent_ids: Sequence[str],
    *,
    top_k: int = 5,
) -> list[SearchResult]:
    """Return exact cosine-similarity results in descending score order."""
    query = np.asarray(query_vector, dtype=np.float64)
    documents = np.asarray(document_vectors, dtype=np.float64)

    if query.ndim != 1:
        raise ValueError("query_vector must be one-dimensional")
    if documents.ndim != 2:
        raise ValueError("document_vectors must be two-dimensional")
    if documents.shape[0] != len(patent_ids):
        raise ValueError("patent_ids must match the document vector count")
    if documents.shape[1] != query.shape[0]:
        raise ValueError("query and document dimensions must match")
    if top_k <= 0:
        raise ValueError("top_k must be positive")
    if not np.all(np.isfinite(query)) or not np.all(np.isfinite(documents)):
        raise ValueError("vectors must contain only finite values")

    query_norm = np.linalg.norm(query)
    document_norms = np.linalg.norm(documents, axis=1)
    if query_norm == 0 or np.any(document_norms == 0):
        raise ValueError("cosine similarity is undefined for zero vectors")

    scores: NDArray[np.float64] = (documents @ query) / (
        document_norms * query_norm
    )
    result_count = min(top_k, len(patent_ids))
    # Stable sorting makes tied results deterministic in dataset order.
    ranked_indexes = np.argsort(-scores, kind="stable")[:result_count]

    return [
        SearchResult(
            rank=rank,
            patent_id=patent_ids[int(index)],
            score=float(scores[int(index)]),
        )
        for rank, index in enumerate(ranked_indexes, start=1)
    ]


def recall_at_k(ranked_ids: Sequence[str], relevant_ids: Iterable[str], k: int) -> float:
    """Return the fraction of relevant documents present in the first k results."""
    if k <= 0:
        raise ValueError("k must be positive")
    relevant = set(relevant_ids)
    if not relevant:
        raise ValueError("relevant_ids must not be empty")
    return len(set(ranked_ids[:k]) & relevant) / len(relevant)


def reciprocal_rank(
    ranked_ids: Sequence[str], relevant_ids: Iterable[str]
) -> float:
    """Return the reciprocal rank of the first relevant result, or zero."""
    relevant = set(relevant_ids)
    if not relevant:
        raise ValueError("relevant_ids must not be empty")
    for rank, patent_id in enumerate(ranked_ids, start=1):
        if patent_id in relevant:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(
    ranked_ids: Sequence[str],
    relevance_by_id: Mapping[str, int | float],
    k: int,
) -> float:
    """Return graded normalized discounted cumulative gain at rank k.

    Duplicate ranked IDs are removed after their first occurrence, allowing
    later unique documents to move up into the first k positions. Unjudged IDs
    have relevance grade zero.
    """
    if k <= 0:
        raise ValueError("k must be positive")

    for patent_id, grade in relevance_by_id.items():
        if (
            not isinstance(patent_id, str)
            or not isinstance(grade, (int, float))
            or isinstance(grade, bool)
            or not math.isfinite(grade)
            or grade < 0
        ):
            raise ValueError("relevance grades must be finite non-negative numbers")

    seen: set[str] = set()
    unique_ranked_ids: list[str] = []
    for patent_id in ranked_ids:
        if patent_id in seen:
            continue
        seen.add(patent_id)
        unique_ranked_ids.append(patent_id)
        if len(unique_ranked_ids) == k:
            break

    dcg = sum(
        (2 ** relevance_by_id.get(patent_id, 0) - 1) / math.log2(rank + 1)
        for rank, patent_id in enumerate(unique_ranked_ids, start=1)
    )
    ideal_grades = sorted(relevance_by_id.values(), reverse=True)[:k]
    idcg = sum(
        (2**grade - 1) / math.log2(rank + 1)
        for rank, grade in enumerate(ideal_grades, start=1)
    )
    if idcg == 0:
        raise ValueError("IDCG is zero; query has no relevant judgments")
    return dcg / idcg
