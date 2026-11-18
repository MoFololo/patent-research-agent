from __future__ import annotations

import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from patent_agent import patentmatch
from patent_agent.research_evaluation import evaluate_patentmatch, evaluate_pilot, load_frozen_instructed, metrics


def fictional_tsv() -> bytes:
    stream = io.StringIO()
    fields = ["claim_id", "patent_application_id", "cited_document_id", "text", "text_b", "label"]
    writer = csv.DictWriter(stream, fieldnames=fields, delimiter="\t")
    writer.writeheader()
    for i in range(3):
        for label in ("0", "1"):
            writer.writerow({"claim_id": f"{i}_{label}", "patent_application_id": f"FICTIONAL{i}",
                             "cited_document_id": f"FICTIONAL-CITED{i}-{label}",
                             "text": f"battery cooling during charging {i}",
                             "text_b": "battery cooling during charging" if label == "1" else "radio network transmission",
                             "label": label})
    return stream.getvalue().encode()


class PatentMatchEvaluationTest(unittest.TestCase):
    def setUp(self):
        self.network = patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("No HTTP allowed"))
        self.network.start()
        self.addCleanup(self.network.stop)

    def test_fixture_import_is_deterministic_and_preserves_original_labels(self):
        tsv = fictional_tsv()
        first = patentmatch.select_pairs(tsv, 2)
        self.assertEqual(first, patentmatch.select_pairs(tsv, 2))
        self.assertEqual(len(first), 4)
        self.assertEqual(len({p["query_id"] for p in first}), 2)
        for pair in first:
            self.assertEqual(pair["grade"], int(pair["original_record"]["label"]))
            self.assertEqual(pair["passage"], pair["original_record"]["text_b"])
            self.assertEqual(pair["source_end"], len(pair["passage"]))
        with self.assertRaisesRegex(ValueError, "Not enough"):
            patentmatch.select_pairs(tsv, 4)
        with self.assertRaisesRegex(ValueError, "schema"):
            patentmatch.select_pairs(b"wrong\theader\n", 1)

    def test_zip_hashes_frozen_output_and_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "fixture.zip"
            tsv = fictional_tsv()
            with ZipFile(archive, "w") as zipped:
                zipped.writestr(patentmatch.MEMBER, tsv)
            with self.assertRaisesRegex(ValueError, "Archive hash mismatch"):
                patentmatch.import_archive(archive, root / "rejected", 2)
            self.assertFalse((root / "rejected").exists())
            with patch.object(patentmatch, "ARCHIVE_SHA256", patentmatch.digest(archive.read_bytes())), \
                 patch.object(patentmatch, "MEMBER_SHA256", patentmatch.digest(tsv)):
                manifest = patentmatch.import_archive(archive, root / "subset", 2)
                other = patentmatch.import_archive(archive, root / "replica", 2)
                self.assertEqual(manifest, other)
                self.assertEqual((root / "subset/pairs.jsonl").read_bytes(), (root / "replica/pairs.jsonl").read_bytes())
                self.assertEqual(len(patentmatch.load_subset(root / "subset")[1]), 4)
                with self.assertRaises(FileExistsError):
                    patentmatch.import_archive(archive, root / "subset", 2)
            with patch.object(patentmatch, "ARCHIVE_SHA256", patentmatch.digest(archive.read_bytes())):
                with self.assertRaisesRegex(ValueError, "TSV hash mismatch"):
                    patentmatch.import_archive(archive, root / "bad-member", 2)
            file = root / "subset/pairs.jsonl"
            file.write_bytes(file.read_bytes() + b"\n")
            with self.assertRaisesRegex(ValueError, "subset hash mismatch"):
                patentmatch.load_subset(root / "subset")

    def test_frozen_external_subset_and_nontrivial_retrieval_pool(self):
        manifest, pairs = patentmatch.load_subset(ROOT / "data/patentmatch_small")
        self.assertEqual(manifest["archive_sha256"], patentmatch.ARCHIVE_SHA256)
        self.assertEqual(manifest["pairs_sha256"],
                         "086f2ed400d87cb8e19ff06626494d953dbc3137415c5a68a216e2c4b4a6b684")
        self.assertEqual((manifest["query_count"], len(pairs)), (12, 24))
        report = evaluate_patentmatch(ROOT / "data/patentmatch_small", method="bm25")
        self.assertEqual(report["passage_count"], 24)
        self.assertEqual(sum(report["verification_counts"].values()), 12 * 24)
        self.assertEqual(sum(report["top5_verification_counts"].values()), 12 * 5)
        for row in report["queries"]:
            self.assertEqual(len(row["diagnostics"]), 24)  # Not a trivial two-item Top-5.
            self.assertEqual(sum(d["gold_grade"] is not None for d in row["diagnostics"]), 2)
        self.assertIn("accepted_passage_metrics", report)

    def test_metrics_known_values_and_empty_accepted_ranking(self):
        value = metrics(["negative", "positive"], {"positive": 1, "negative": 0})
        self.assertEqual(value["recall_at_5"], 1)
        self.assertAlmostEqual(value["ndcg_at_5"], 0.6309297535714575)
        self.assertEqual(value["mrr"], 0.5)
        self.assertEqual(metrics([], {"positive": 1}), {"recall_at_5": 0, "ndcg_at_5": 0, "mrr": 0})

    def test_legacy_instructed_rankings_reject_wrong_queries_and_representation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "rankings.json"
            report = {"configuration": {"query_mode": "instruction", "document_text": "title + abstract",
                      "document_count": 2, "query_count": 1, "ranking": "exact cosine similarity"},
                      "queries": [{"query_id": "Q", "query": "battery", "ranked_ids": ["A", "B"]}]}
            queries = [{"query_id": "Q", "query": "battery"}]
            path.write_text(json.dumps(report))
            self.assertIn("Q", load_frozen_instructed(path, queries, {"A", "B"}))
            with self.assertRaisesRegex(ValueError, "texts or corpus"):
                load_frozen_instructed(path, [{"query_id": "Q", "query": "changed"}], {"A", "B"})
            report["configuration"]["query_mode"] = "plain"
            path.write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError, "configuration"):
                load_frozen_instructed(path, queries, {"A", "B"})

    def test_pilot_evaluation_does_not_turn_patent_labels_into_passage_labels(self):
        report = evaluate_pilot(ROOT / "data/public_patents_v2/pilot", method="bm25")
        self.assertEqual(report["query_count"], 12)
        self.assertIsNone(report["passage_metrics"])
        self.assertEqual(len(report["queries"][0]["ranked_ids"]), 60)
        self.assertEqual(sum(report["verification_counts"].values()),
                         sum(sum(q["verification_counts"].values()) for q in report["queries"]))

    def test_passage_embedding_uses_cache_and_instructed_query(self):
        client = Mock(model="fake", expected_dimension=2, base_url="http://127.0.0.1:8002/v1")
        client.embed_many.side_effect = lambda texts: [[1.0, 0.5] for _ in texts]
        with tempfile.TemporaryDirectory() as tmp:
            kwargs = dict(method="embedding", client=client, cache_path=Path(tmp) / "passages.json")
            report = evaluate_patentmatch(ROOT / "data/patentmatch_small", **kwargs)
            self.assertEqual(report["query_mode"], "instruction")
            self.assertEqual(report["query_count"], 12)
            client.reset_mock()
            self.assertEqual(report, evaluate_patentmatch(ROOT / "data/patentmatch_small", **kwargs))
            client.embed_many.assert_not_called()


if __name__ == "__main__":
    unittest.main()
