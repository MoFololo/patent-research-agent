from __future__ import annotations

import hashlib
import json
import unittest
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data" / "public_patents"


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class PublicPatentDatasetTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.patents = _read_jsonl(DATA_DIR / "patents.jsonl")
        cls.queries = _read_jsonl(DATA_DIR / "queries.jsonl")
        cls.metadata = json.loads(
            (DATA_DIR / "metadata.json").read_text(encoding="utf-8")
        )

    def test_expected_dataset_size_and_unique_ids(self) -> None:
        patent_ids = [patent["patent_id"] for patent in self.patents]
        query_ids = [query["query_id"] for query in self.queries]

        self.assertEqual(len(self.patents), 30)
        self.assertEqual(len(set(patent_ids)), 30)
        self.assertEqual(len(self.queries), 10)
        self.assertEqual(len(set(query_ids)), 10)

    def test_patent_records_have_required_public_fields(self) -> None:
        required_fields = {
            "patent_id",
            "title",
            "abstract",
            "source_url",
            "source_dataset",
            "source_row_index",
        }
        excluded_abstract_markers = (
            "###",
            "inventors:",
            "assignee:",
            "what is claimed",
        )

        for patent in self.patents:
            self.assertEqual(set(patent), required_fields)
            self.assertTrue(patent["patent_id"].startswith("US"))
            self.assertGreater(len(patent["title"]), 5)
            self.assertGreater(len(patent["abstract"]), 80)
            self.assertEqual(
                patent["source_url"],
                f"https://patents.google.com/patent/{patent['patent_id']}/en",
            )
            abstract_lower = patent["abstract"].lower()
            for marker in excluded_abstract_markers:
                self.assertNotIn(marker, abstract_lower)

    def test_query_labels_reference_known_patents(self) -> None:
        patent_ids = {patent["patent_id"] for patent in self.patents}

        for query in self.queries:
            relevant_ids = query["relevant_patent_ids"]
            self.assertGreater(len(query["query"]), 10)
            self.assertEqual(len(relevant_ids), 3)
            self.assertEqual(len(set(relevant_ids)), 3)
            self.assertTrue(set(relevant_ids).issubset(patent_ids))

    def test_metadata_declares_public_non_confidential_scope(self) -> None:
        self.assertFalse(self.metadata["contains_confidential_data"])
        self.assertEqual(self.metadata["patent_count"], len(self.patents))
        self.assertEqual(self.metadata["query_count"], len(self.queries))
        self.assertEqual(
            self.metadata["labeling_method"],
            "Manual title-and-abstract relevance review",
        )

    def test_graded_judgments_are_complete_and_well_formed(self) -> None:
        patent_ids = {patent["patent_id"] for patent in self.patents}
        query_ids = {query["query_id"] for query in self.queries}
        valid_grades = {
            "highly_relevant",
            "partially_relevant",
            "not_relevant",
        }
        seen_pairs: set[tuple[str, str]] = set()
        grade_counts = {grade: 0 for grade in valid_grades}

        for path in sorted(DATA_DIR.glob("graded_judgments*.jsonl")):
            for item in _read_jsonl(path):
                query_id = item["query_id"]
                self.assertIn(query_id, query_ids)
                for judgment in item["judgments"]:
                    pair = (query_id, judgment["patent_id"])
                    self.assertNotIn(pair, seen_pairs)
                    seen_pairs.add(pair)
                    self.assertIn(judgment["patent_id"], patent_ids)
                    self.assertIn(judgment["grade"], valid_grades)
                    self.assertGreater(len(judgment["rationale"]), 20)
                    grade_counts[judgment["grade"]] += 1

        self.assertEqual(len(seen_pairs), 108)
        self.assertEqual(grade_counts["highly_relevant"], 37)
        self.assertEqual(grade_counts["partially_relevant"], 31)
        self.assertEqual(grade_counts["not_relevant"], 40)

    def test_v1_judgments_are_immutable(self) -> None:
        expected_hashes = {
            "graded_judgments.jsonl": (
                "1c95d225aea2777a27f45344fb2eeb26874085730a1414eaf811b63890f649f7"
            ),
            "graded_judgments_variants.jsonl": (
                "c7e778d42081a996b1632dfe8f3ba1dc5781a1b912ad0ea3b5121a0b20238603"
            ),
        }
        for filename, expected_hash in expected_hashes.items():
            with self.subTest(filename=filename):
                digest = hashlib.sha256((DATA_DIR / filename).read_bytes()).hexdigest()
                self.assertEqual(digest, expected_hash)


if __name__ == "__main__":
    unittest.main()
