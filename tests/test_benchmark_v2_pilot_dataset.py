from __future__ import annotations

import json
import unittest
from collections import Counter
from pathlib import Path
from typing import Any

from scripts.validate_benchmark_v2_pilot import validate


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data" / "public_patents_v2" / "pilot"


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


class BenchmarkV2PilotDatasetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.patents = _read_jsonl(DATA_DIR / "patents.jsonl")
        cls.queries = _read_jsonl(DATA_DIR / "queries.jsonl")
        cls.metadata = json.loads(
            (DATA_DIR / "metadata.json").read_text(encoding="utf-8")
        )

    def test_fixed_pilot_shape(self) -> None:
        self.assertEqual(len(self.patents), 60)
        self.assertEqual(len(self.queries), 12)
        self.assertEqual(
            set(Counter(item["domain"] for item in self.patents).values()),
            {10},
        )
        self.assertEqual(
            set(Counter(item["domain"] for item in self.queries).values()),
            {2},
        )

    def test_patents_have_public_title_abstract_and_provenance(self) -> None:
        for patent in self.patents:
            self.assertTrue(patent["patent_id"].startswith("US"))
            self.assertGreater(len(patent["title"]), 5)
            self.assertGreaterEqual(len(patent["abstract"]), 80)
            self.assertEqual(patent["source_dataset"], "HUPD/hupd")
            self.assertEqual(
                patent["source_url"],
                f"https://patents.google.com/patent/{patent['patent_id']}/en",
            )
            self.assertTrue(patent["cpc_codes"])

    def test_no_exact_duplicate_titles(self) -> None:
        titles = [patent["title"].casefold() for patent in self.patents]
        self.assertEqual(len(titles), len(set(titles)))

    def test_queries_were_frozen_before_rankings(self) -> None:
        self.assertEqual(
            self.metadata["benchmark_status"],
            "pilot_corpus_and_queries_frozen",
        )
        self.assertEqual(
            self.metadata["selection_method"],
            "Predeclared CPC prefixes and query-term scoring",
        )
        self.assertEqual(
            [query["query_id"] for query in self.queries],
            [f"p{index:02d}" for index in range(1, 13)],
        )
        self.assertTrue(all(not query["failure_types"] for query in self.queries))

    def test_pilot_validator_passes_before_review(self) -> None:
        result = validate(DATA_DIR)
        self.assertEqual(result["patent_count"], 60)
        self.assertEqual(result["query_count"], 12)
        self.assertEqual(result["judgment_status"], "not_started")


if __name__ == "__main__":
    unittest.main()
