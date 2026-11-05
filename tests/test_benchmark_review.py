from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.deblind_benchmark_v2_review import deblind


def _write_jsonl(path: Path, records: list[dict[str, object]]) -> None:
    path.write_text(
        "".join(json.dumps(record) + "\n" for record in records),
        encoding="utf-8",
    )


class BenchmarkReviewTest(unittest.TestCase):
    def test_deblind_emits_normalized_judgment_without_patent_text(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            key_path = directory / "key.jsonl"
            review_path = directory / "review.jsonl"
            output_path = directory / "judgments.jsonl"
            _write_jsonl(
                key_path,
                [
                    {
                        "blind_candidate_id": "candidate-1",
                        "patent_id": "US1",
                        "query_id": "q1",
                        "source_ranks": {"bm25": 1},
                    }
                ],
            )
            _write_jsonl(
                review_path,
                [
                    {
                        "abstract": "public text excluded from output",
                        "annotator_id": "reviewer-a",
                        "blind_candidate_id": "candidate-1",
                        "grade": "not_relevant",
                        "hard_negative": True,
                        "query": "public query excluded from output",
                        "rationale": "Same terminology but a different purpose.",
                        "title": "public title excluded from output",
                    }
                ],
            )
            count = deblind(
                review_paths=[review_path],
                key_path=key_path,
                output_path=output_path,
            )
            judgment = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(count, 1)
        self.assertEqual(judgment["patent_id"], "US1")
        self.assertNotIn("abstract", judgment)
        self.assertNotIn("query", judgment)
        self.assertNotIn("title", judgment)

    def test_deblind_rejects_relevant_hard_negative(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            key_path = directory / "key.jsonl"
            review_path = directory / "review.jsonl"
            _write_jsonl(
                key_path,
                [
                    {
                        "blind_candidate_id": "candidate-1",
                        "patent_id": "US1",
                        "query_id": "q1",
                    }
                ],
            )
            _write_jsonl(
                review_path,
                [
                    {
                        "annotator_id": "reviewer-a",
                        "blind_candidate_id": "candidate-1",
                        "grade": "highly_relevant",
                        "hard_negative": True,
                        "rationale": "Invalid combination for validation.",
                    }
                ],
            )
            with self.assertRaisesRegex(ValueError, "Hard negative"):
                deblind(
                    review_paths=[review_path],
                    key_path=key_path,
                    output_path=directory / "output.jsonl",
                )


if __name__ == "__main__":
    unittest.main()
