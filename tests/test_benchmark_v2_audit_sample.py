from __future__ import annotations

import json
import tempfile
import unittest
from collections import Counter
from pathlib import Path

from scripts.build_benchmark_v2_audit_sample import build_audit_sample


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data" / "public_patents_v2" / "pilot"


def _read_jsonl(path: Path) -> list[dict[str, object]]:
    return [json.loads(line) for line in path.read_text().splitlines() if line]


class BenchmarkV2AuditSampleTest(unittest.TestCase):
    def test_sample_is_blind_balanced_and_deterministic(self) -> None:
        with tempfile.TemporaryDirectory() as first_dir, tempfile.TemporaryDirectory() as second_dir:
            first_review = Path(first_dir) / "review.jsonl"
            first_key = Path(first_dir) / "key.jsonl"
            second_review = Path(second_dir) / "review.jsonl"
            second_key = Path(second_dir) / "key.jsonl"
            result = build_audit_sample(
                data_dir=DATA_DIR,
                source_annotator="reviewer-ai-pilot",
                review_path=first_review,
                key_path=first_key,
            )
            build_audit_sample(
                data_dir=DATA_DIR,
                source_annotator="reviewer-ai-pilot",
                review_path=second_review,
                key_path=second_key,
            )

            review = _read_jsonl(first_review)
            key = _read_jsonl(first_key)
            self.assertEqual(result, (48, 12, 12))
            self.assertEqual(first_review.read_bytes(), second_review.read_bytes())
            self.assertEqual(first_key.read_bytes(), second_key.read_bytes())
            self.assertEqual(
                Counter(item["query_id"] for item in review),
                Counter({f"p{index:02d}": 4 for index in range(1, 13)}),
            )
            self.assertTrue(
                all(item["grade"] is None for item in review)
            )
            self.assertTrue(
                all("audit_stratum" not in item for item in review)
            )
            self.assertEqual(
                Counter(item["audit_stratum"] for item in key),
                Counter({"representative_random": 36, "hard_negative_stress": 12}),
            )


if __name__ == "__main__":
    unittest.main()
