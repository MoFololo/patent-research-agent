from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from patent_agent.rrf import reciprocal_rank_fusion  # noqa: E402


class ReciprocalRankFusionTest(unittest.TestCase):
    def test_jointly_supported_document_ranks_first(self) -> None:
        results = reciprocal_rank_fusion(
            [["A", "C"], ["B", "C"]],
            ["A", "B", "C"],
            top_k=3,
        )
        self.assertEqual(results[0].patent_id, "C")

    def test_document_in_only_one_ranking_receives_score(self) -> None:
        results = reciprocal_rank_fusion(
            [["A"], ["B"]],
            ["A", "B"],
            top_k=2,
        )
        self.assertEqual({result.patent_id for result in results}, {"A", "B"})
        self.assertTrue(all(result.score > 0 for result in results))

    def test_equal_scores_use_stable_document_order(self) -> None:
        results = reciprocal_rank_fusion(
            [["A"], ["B"]],
            ["B", "A"],
            top_k=2,
        )
        self.assertEqual([result.patent_id for result in results], ["B", "A"])

    def test_duplicate_document_does_not_receive_duplicate_gain(self) -> None:
        results = reciprocal_rank_fusion(
            [["A", "A", "B"], ["B"]],
            ["A", "B"],
            top_k=2,
        )
        by_id = {result.patent_id: result for result in results}
        self.assertEqual(results[0].patent_id, "B")
        self.assertAlmostEqual(by_id["A"].score, 1 / 61)

    def test_invalid_ranking_raises_value_error(self) -> None:
        invalid_cases = [
            ([], ["A"]),
            ([[]], ["A"]),
            ([["missing"]], ["A"]),
        ]
        for rankings, document_order in invalid_cases:
            with self.subTest(rankings=rankings):
                with self.assertRaises(ValueError):
                    reciprocal_rank_fusion(
                        rankings,
                        document_order,
                        top_k=1,
                    )

    def test_top_k_larger_than_document_count_is_safe(self) -> None:
        results = reciprocal_rank_fusion(
            [["A", "B"], ["B", "A"]],
            ["A", "B"],
            top_k=10,
        )
        self.assertEqual(len(results), 2)


if __name__ == "__main__":
    unittest.main()
