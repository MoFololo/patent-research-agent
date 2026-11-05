from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from patent_agent.bm25 import bm25_top_k, tokenize  # noqa: E402


class BM25Test(unittest.TestCase):
    def test_tokenize_normalizes_case_and_punctuation(self) -> None:
        self.assertEqual(
            tokenize("Blockchain-based ID 2.0"),
            ["blockchain", "based", "id", "2", "0"],
        )

    def test_bm25_ranks_matching_document_first(self) -> None:
        results = bm25_top_k(
            "secure device enrollment",
            [
                "digital currency payment network",
                "secure enrollment of connected devices",
                "distributed storage integrity",
            ],
            ["A", "B", "C"],
            top_k=2,
        )

        self.assertEqual([result.patent_id for result in results], ["B", "A"])
        self.assertGreater(results[0].score, results[1].score)

    def test_bm25_rejects_invalid_parameters(self) -> None:
        with self.assertRaisesRegex(ValueError, "between zero and one"):
            bm25_top_k("query", ["document"], ["A"], b=2.0)


if __name__ == "__main__":
    unittest.main()
