from __future__ import annotations

import hashlib
import math
import random
from collections import Counter
from collections.abc import Mapping, Sequence
from statistics import fmean


GRADE_VALUES = {
    "not_relevant": 0,
    "partially_relevant": 1,
    "highly_relevant": 2,
}


def bootstrap_mean_interval(
    values: Sequence[float],
    *,
    samples: int = 10_000,
    confidence: float = 0.95,
    seed: int = 20261105,
) -> dict[str, float]:
    """Return a deterministic percentile bootstrap interval for a mean."""
    if not values:
        raise ValueError("values must not be empty")
    if samples <= 0:
        raise ValueError("samples must be positive")
    if not 0 < confidence < 1:
        raise ValueError("confidence must be between zero and one")
    if any(not math.isfinite(value) for value in values):
        raise ValueError("values must be finite")

    rng = random.Random(seed)
    count = len(values)
    means = sorted(
        fmean(values[rng.randrange(count)] for _ in range(count))
        for _ in range(samples)
    )
    alpha = (1 - confidence) / 2
    return {
        "confidence": confidence,
        "lower": _percentile(means, alpha),
        "mean": fmean(values),
        "upper": _percentile(means, 1 - alpha),
    }


def paired_bootstrap_delta_interval(
    left: Sequence[float],
    right: Sequence[float],
    *,
    samples: int = 10_000,
    confidence: float = 0.95,
    seed: int = 20261105,
) -> dict[str, float]:
    """Bootstrap the paired mean difference ``left - right`` by query."""
    if len(left) != len(right) or not left:
        raise ValueError("paired inputs must have the same non-zero length")
    deltas = [a - b for a, b in zip(left, right, strict=True)]
    return bootstrap_mean_interval(
        deltas,
        samples=samples,
        confidence=confidence,
        seed=seed,
    )


def win_loss_tie(
    left: Sequence[float],
    right: Sequence[float],
    *,
    tolerance: float = 1e-12,
) -> dict[str, int]:
    """Count paired query wins, losses, and ties for the left system."""
    if len(left) != len(right):
        raise ValueError("paired inputs must have the same length")
    counts = Counter[str]()
    for left_value, right_value in zip(left, right, strict=True):
        delta = left_value - right_value
        if delta > tolerance:
            counts["wins"] += 1
        elif delta < -tolerance:
            counts["losses"] += 1
        else:
            counts["ties"] += 1
    return {name: counts[name] for name in ("wins", "losses", "ties")}


def weighted_cohens_kappa(
    left: Sequence[int],
    right: Sequence[int],
    *,
    grade_count: int = 3,
) -> float:
    """Return linearly weighted Cohen's kappa for ordinal relevance grades."""
    if len(left) != len(right) or not left:
        raise ValueError("ratings must have the same non-zero length")
    if grade_count < 2:
        raise ValueError("grade_count must be at least two")
    if any(
        not isinstance(value, int)
        or isinstance(value, bool)
        or not 0 <= value < grade_count
        for value in (*left, *right)
    ):
        raise ValueError("ratings must be integer grades in range")

    count = len(left)
    observed = sum(
        abs(a - b) / (grade_count - 1)
        for a, b in zip(left, right, strict=True)
    ) / count
    left_counts = Counter(left)
    right_counts = Counter(right)
    expected = sum(
        (abs(a - b) / (grade_count - 1))
        * (left_counts[a] / count)
        * (right_counts[b] / count)
        for a in range(grade_count)
        for b in range(grade_count)
    )
    if expected == 0:
        return 1.0 if observed == 0 else 0.0
    return 1 - observed / expected


def reviewer_agreement(
    ratings_by_reviewer: Mapping[str, Mapping[tuple[str, str], int]],
) -> list[dict[str, int | float | str]]:
    """Summarize pairwise agreement over query-patent pairs rated by both."""
    reviewers = sorted(ratings_by_reviewer)
    summaries: list[dict[str, int | float | str]] = []
    for index, left_name in enumerate(reviewers):
        for right_name in reviewers[index + 1 :]:
            left_ratings = ratings_by_reviewer[left_name]
            right_ratings = ratings_by_reviewer[right_name]
            shared = sorted(set(left_ratings) & set(right_ratings))
            if not shared:
                continue
            left = [left_ratings[pair] for pair in shared]
            right = [right_ratings[pair] for pair in shared]
            summaries.append(
                {
                    "exact_agreement": sum(
                        a == b for a, b in zip(left, right, strict=True)
                    )
                    / len(shared),
                    "left_reviewer": left_name,
                    "pair_count": len(shared),
                    "right_reviewer": right_name,
                    "weighted_cohens_kappa": weighted_cohens_kappa(left, right),
                }
            )
    return summaries


def build_blind_pool(
    *,
    query_ids: Sequence[str],
    rankings_by_system: Mapping[str, Mapping[str, Sequence[str]]],
    top_k: int = 10,
    seed: int = 20261105,
) -> dict[str, list[dict[str, object]]]:
    """Build a deterministic shuffled union without exposing system names."""
    if top_k <= 0:
        raise ValueError("top_k must be positive")
    if len(rankings_by_system) < 2:
        raise ValueError("at least two systems are required for pooling")

    pool: dict[str, list[dict[str, object]]] = {}
    for query_id in query_ids:
        candidates: dict[str, dict[str, int]] = {}
        for system_name, rankings in rankings_by_system.items():
            if query_id not in rankings:
                raise ValueError(f"Missing ranking for {system_name} {query_id}")
            for rank, patent_id in enumerate(rankings[query_id][:top_k], start=1):
                candidates.setdefault(patent_id, {})[system_name] = rank

        patent_ids = sorted(candidates)
        random.Random(f"{seed}:{query_id}").shuffle(patent_ids)
        pool[query_id] = [
            {
                "blind_candidate_id": _blind_id(seed, query_id, patent_id),
                "patent_id": patent_id,
                "source_ranks": candidates[patent_id],
            }
            for patent_id in patent_ids
        ]
    return pool


def _blind_id(seed: int, query_id: str, patent_id: str) -> str:
    value = f"{seed}:{query_id}:{patent_id}".encode()
    return f"candidate-{hashlib.sha256(value).hexdigest()[:12]}"


def _percentile(sorted_values: Sequence[float], probability: float) -> float:
    position = probability * (len(sorted_values) - 1)
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[lower]
    fraction = position - lower
    return sorted_values[lower] * (1 - fraction) + sorted_values[upper] * fraction
