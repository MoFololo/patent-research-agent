from __future__ import annotations

import sys
import unittest
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from patent_agent.retrieval import (  # noqa: E402
    cosine_top_k,
    ndcg_at_k,
    recall_at_k,
    reciprocal_rank,
)


class RetrievalTest(unittest.TestCase):
    def test_cosine_top_k_returns_expected_ranking(self) -> None:
        results = cosine_top_k(
            [1.0, 0.0],
            np.array(
                [
                    [0.0, 1.0],
                    [1.0, 0.0],
                    [1.0, 1.0],
                ]
            ),
            ["US-A", "US-B", "US-C"],
            top_k=2,
        )

        self.assertEqual([result.patent_id for result in results], ["US-B", "US-C"])
        self.assertEqual([result.rank for result in results], [1, 2])
        self.assertAlmostEqual(results[0].score, 1.0)

    def test_metrics_with_multiple_relevant_documents(self) -> None:
        ranked = ["A", "B", "C", "D", "E"]
        relevant = {"B", "D", "Z"}

        self.assertEqual(recall_at_k(ranked, relevant, 1), 0.0)
        self.assertAlmostEqual(recall_at_k(ranked, relevant, 5), 2 / 3)
        self.assertEqual(reciprocal_rank(ranked, relevant), 0.5)

    def test_recall_at_10_uses_first_ten_results(self) -> None:
        ranked = [f"D{index}" for index in range(1, 13)]
        relevant = {"D2", "D10", "D11"}
        self.assertAlmostEqual(recall_at_k(ranked, relevant, 10), 2 / 3)

    def test_rejects_zero_vectors(self) -> None:
        with self.assertRaisesRegex(ValueError, "zero vectors"):
            cosine_top_k([0.0, 0.0], [[1.0, 0.0]], ["A"])

    def test_ndcg_ideal_ranking_is_one(self) -> None:
        score = ndcg_at_k(
            ["high", "partial", "none"],
            {"high": 2, "partial": 1, "none": 0},
            3,
        )
        self.assertAlmostEqual(score, 1.0)

    def test_ndcg_at_10_ideal_ranking_is_one(self) -> None:
        relevance = {
            **{f"high-{index}": 2 for index in range(4)},
            **{f"partial-{index}": 1 for index in range(6)},
            "none": 0,
        }
        ranked = [
            *(f"high-{index}" for index in range(4)),
            *(f"partial-{index}" for index in range(6)),
            "none",
        ]
        self.assertAlmostEqual(ndcg_at_k(ranked, relevance, 10), 1.0)

    def test_ndcg_highly_relevant_first_beats_fifth(self) -> None:
        grades = {"high": 2, "a": 0, "b": 0, "c": 0, "d": 0}
        first = ndcg_at_k(["high", "a", "b", "c", "d"], grades, 5)
        fifth = ndcg_at_k(["a", "b", "c", "d", "high"], grades, 5)
        self.assertGreater(first, fifth)

    def test_ndcg_partial_gain_is_lower_than_high_gain(self) -> None:
        grades = {"high": 2, "partial": 1}
        high_first = ndcg_at_k(["high"], grades, 1)
        partial_first = ndcg_at_k(["partial"], grades, 1)
        self.assertGreater(high_first, partial_first)

    def test_ndcg_all_not_relevant_raises_value_error(self) -> None:
        with self.assertRaisesRegex(ValueError, "IDCG is zero"):
            ndcg_at_k(["a", "b"], {"a": 0, "b": 0}, 2)

    def test_ndcg_duplicate_id_does_not_receive_gain_twice(self) -> None:
        score = ndcg_at_k(
            ["high", "high", "partial"],
            {"high": 2, "partial": 1},
            2,
        )
        self.assertAlmostEqual(score, 1.0)

    def test_ndcg_rejects_non_positive_k(self) -> None:
        with self.assertRaisesRegex(ValueError, "k must be positive"):
            ndcg_at_k(["high"], {"high": 2}, 0)


if __name__ == "__main__":
    unittest.main()
