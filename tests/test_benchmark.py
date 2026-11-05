from __future__ import annotations

import sys
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from patent_agent.benchmark import (  # noqa: E402
    bootstrap_mean_interval,
    build_blind_pool,
    paired_bootstrap_delta_interval,
    reviewer_agreement,
    weighted_cohens_kappa,
    win_loss_tie,
)


class BenchmarkStatisticsTest(unittest.TestCase):
    def test_bootstrap_interval_is_deterministic_and_contains_mean(self) -> None:
        first = bootstrap_mean_interval([0.0, 0.5, 1.0], samples=500, seed=7)
        second = bootstrap_mean_interval([0.0, 0.5, 1.0], samples=500, seed=7)
        self.assertEqual(first, second)
        self.assertLessEqual(first["lower"], first["mean"])
        self.assertLessEqual(first["mean"], first["upper"])

    def test_paired_delta_and_win_counts(self) -> None:
        left = [1.0, 0.5, 0.5]
        right = [0.5, 0.5, 1.0]
        interval = paired_bootstrap_delta_interval(
            left, right, samples=500, seed=11
        )
        self.assertAlmostEqual(interval["mean"], 0.0)
        self.assertEqual(
            win_loss_tie(left, right),
            {"wins": 1, "losses": 1, "ties": 1},
        )

    def test_weighted_kappa_and_reviewer_summary(self) -> None:
        self.assertEqual(weighted_cohens_kappa([0, 1, 2], [0, 1, 2]), 1.0)
        summaries = reviewer_agreement(
            {
                "a": {("q1", "p1"): 2, ("q1", "p2"): 0},
                "b": {("q1", "p1"): 1, ("q1", "p2"): 0},
            }
        )
        self.assertEqual(summaries[0]["pair_count"], 2)
        self.assertEqual(summaries[0]["exact_agreement"], 0.5)

    def test_pool_is_top_ten_union_and_hides_sources_from_blind_id(self) -> None:
        rankings = {
            "bm25": {"q1": ["A", "B", "C"]},
            "embedding_plain": {"q1": ["B", "D", "A"]},
            "embedding_instructed": {"q1": ["D", "E", "B"]},
        }
        pool = build_blind_pool(
            query_ids=["q1"], rankings_by_system=rankings, top_k=2, seed=4
        )
        self.assertEqual(
            {item["patent_id"] for item in pool["q1"]},
            {"A", "B", "D", "E"},
        )
        self.assertTrue(
            all(
                str(item["blind_candidate_id"]).startswith("candidate-")
                for item in pool["q1"]
            )
        )


if __name__ == "__main__":
    unittest.main()
