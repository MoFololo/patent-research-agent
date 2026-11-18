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
            "pilot_partial_second_review_complete",
        )
        self.assertEqual(
            self.metadata["selection_method"],
            "Predeclared CPC prefixes and query-term scoring",
        )
        self.assertEqual(
            [query["query_id"] for query in self.queries],
            [f"p{index:02d}" for index in range(1, 13)],
        )
        self.assertEqual(
            [query["query"] for query in self.queries],
            [
                "secure authentication and encrypted communication between network devices",
                "detecting malicious network activity and protecting transmitted data",
                "detecting and tracking objects across video image frames",
                "classifying image content using a trained machine learning model",
                "beamforming and antenna control for wireless signal transmission",
                "cellular handover and radio resource allocation for mobile devices",
                "endoscopic imaging and instrument control inside a body lumen",
                "noninvasive physiological monitoring using wearable body sensors",
                "battery thermal management and temperature control during charging",
                "electrode and electrolyte structures for rechargeable battery cells",
                "robotic gripping and object manipulation using force feedback",
                "industrial machine motion planning and automated process control",
            ],
        )

    def test_pilot_validator_passes_after_review(self) -> None:
        result = validate(DATA_DIR)
        self.assertEqual(result["patent_count"], 60)
        self.assertEqual(result["query_count"], 12)
        self.assertEqual(result["judgment_count"], 225)
        self.assertEqual(result["reviewer_count"], 2)
        self.assertEqual(result["judgment_status"], "complete")

    def test_primary_judgments_cover_the_blind_pool(self) -> None:
        judgments = _read_jsonl(DATA_DIR / "judgments.jsonl")
        self.assertEqual(len(judgments), 177)
        self.assertEqual(
            {item["annotator_id"] for item in judgments},
            {"reviewer-ai-pilot"},
        )
        self.assertEqual(
            Counter(item["grade"] for item in judgments),
            Counter(
                {
                    "highly_relevant": 31,
                    "partially_relevant": 37,
                    "not_relevant": 109,
                }
            ),
        )
        self.assertEqual(sum(item["hard_negative"] for item in judgments), 12)

    def test_blind_audit_covers_four_pairs_per_query(self) -> None:
        judgments = _read_jsonl(DATA_DIR / "audit_judgments.jsonl")
        self.assertEqual(len(judgments), 48)
        self.assertEqual(
            {item["annotator_id"] for item in judgments},
            {"reviewer-ai-audit-2"},
        )
        self.assertEqual(
            Counter(item["query_id"] for item in judgments),
            Counter({f"p{index:02d}": 4 for index in range(1, 13)}),
        )

    def test_audit_adjudications_cover_every_disagreement(self) -> None:
        primary = {
            (item["query_id"], item["patent_id"]): item
            for item in _read_jsonl(DATA_DIR / "judgments.jsonl")
        }
        audit = {
            (item["query_id"], item["patent_id"]): item
            for item in _read_jsonl(DATA_DIR / "audit_judgments.jsonl")
        }
        adjudications = {
            (item["query_id"], item["patent_id"]): item
            for item in _read_jsonl(DATA_DIR / "audit_adjudications.jsonl")
        }
        disagreements = {
            pair
            for pair, audit_item in audit.items()
            if (
                primary[pair]["grade"],
                primary[pair]["hard_negative"],
            )
            != (audit_item["grade"], audit_item["hard_negative"])
        }
        self.assertEqual(len(disagreements), 21)
        self.assertEqual(set(adjudications), disagreements)
        self.assertTrue(
            all(
                not item["hard_negative"] or item["grade"] == "not_relevant"
                for item in adjudications.values()
            )
        )


if __name__ == "__main__":
    unittest.main()
