from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.evaluate_retrieval import evaluate


class _FakeEmbeddingClient:
    expected_dimension = 2
    model = "fake"

    def __init__(self) -> None:
        self._responses = [
            [[1.0, 0.0], [0.0, 1.0]],
            [[1.0, 0.0]],
        ]

    def health_check(self) -> None:
        return None

    def embed_many(self, texts: object) -> list[list[float]]:
        del texts
        return self._responses.pop(0)


class RankOnlyEvaluationTest(unittest.TestCase):
    def test_rank_only_does_not_require_judgments(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_dir = Path(temporary_directory)
            patents = [
                {
                    "abstract": "first public abstract",
                    "patent_id": "A",
                    "source_url": "https://example.test/A",
                    "title": "First patent",
                },
                {
                    "abstract": "second public abstract",
                    "patent_id": "B",
                    "source_url": "https://example.test/B",
                    "title": "Second patent",
                },
            ]
            queries = [{"query": "find the first patent", "query_id": "q1"}]
            (data_dir / "patents.jsonl").write_text(
                "".join(json.dumps(item) + "\n" for item in patents),
                encoding="utf-8",
            )
            (data_dir / "queries.jsonl").write_text(
                "".join(json.dumps(item) + "\n" for item in queries),
                encoding="utf-8",
            )
            report = evaluate(
                batch_size=10,
                client=_FakeEmbeddingClient(),
                data_dir=data_dir,
                output_path=data_dir / "report.json",
                query_mode="plain",
                rank_only=True,
            )

        self.assertNotIn("metrics", report)
        self.assertEqual(report["queries"][0]["ranked_ids"], ["A", "B"])
        self.assertNotIn(
            "relevance_grade", report["queries"][0]["top_5"][0]
        )


if __name__ == "__main__":
    unittest.main()
