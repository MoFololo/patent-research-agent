from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from patent_agent.documents import ChunkConfig, PatentDocument, chunk_documents, load_public_documents, normalize_with_spans
from patent_agent.embedding_cache import cached_embeddings
from patent_agent.research import INSTRUCTION, render_markdown, run_research


class PublicResearchTest(unittest.TestCase):
    def test_long_short_empty_and_stable_chunks(self):
        raw = "  battery\t cooling\n" * 20 + "≤10°C"
        doc = PatentDocument("P", "Title", "https://example.org/P", {"title": "Title", "abstract": raw, "claims": "", "description": "short"})
        config = ChunkConfig(40, 7)
        chunks = chunk_documents([doc], config)
        self.assertEqual(chunks, chunk_documents([doc], config))
        self.assertEqual(len({c.chunk_id for c in chunks}), len(chunks))
        self.assertTrue(all(len(c.text) <= 40 for c in chunks))
        abstract = [c for c in chunks if c.section == "abstract"]
        self.assertGreater(len(abstract), 2)
        for left, right in zip(abstract, abstract[1:]):
            self.assertEqual(left.text[-7:], right.text[:7])
        rebuilt = abstract[0].text + ''.join(c.text[7:] for c in abstract[1:])
        self.assertEqual(rebuilt, normalize_with_spans(raw)[0])
        for c in chunks:
            self.assertEqual(c.raw_text, doc.sections[c.section][c.source_start:c.source_end])
        self.assertEqual([c.text for c in chunks if c.section == "description"], ["short"])
        self.assertFalse(any(c.section == "claims" for c in chunks))
        self.assertEqual(chunk_documents([PatentDocument("E", "", "", {"abstract": " \t"})], config), [])
        other = PatentDocument("OTHER", "Title", "", doc.sections)
        self.assertEqual(chunks, chunk_documents([other, doc], config)[len(chunks):])
        for args in ((0, 0), (10, 10), (10, -1)):
            with self.assertRaises(ValueError):
                ChunkConfig(*args)

    def test_conservative_normalization(self):
        text, _ = normalize_with_spans("\ufeff α\x00β\t ≤ 10°C  ² \ufffd ")
        self.assertEqual(text, "α β ≤ 10°C ² \ufffd")

    def test_loader_optional_sections_and_invalid_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            (path / "metadata.json").write_text('{"contains_confidential_data": false}')
            row = {"patent_id": "P", "source_url": "https://example.org/P", "abstract": None}
            records = path / "patents.jsonl"
            records.write_text(json.dumps(row))
            self.assertEqual(load_public_documents(path)[0].sections,
                             {"title": "", "abstract": "", "claims": "", "description": ""})
            records.write_text(json.dumps(row) + "\n" + json.dumps(row))
            with self.assertRaisesRegex(ValueError, "unique"):
                load_public_documents(path)
            row["claims"] = ["unsupported array"]
            records.write_text(json.dumps(row))
            with self.assertRaisesRegex(ValueError, "strings or null"):
                load_public_documents(path)

    def test_metadata_gate_before_embedding(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            for metadata in ({}, {"contains_confidential_data": True},
                             {"contains_confidential_data": "false"},
                             {"contains_confidential_data": False, "classification": "confidential"}):
                (path / "metadata.json").write_text(json.dumps(metadata))
                client = Mock()
                with self.assertRaises(ValueError):
                    run_research(query="public", data_dir=path, retriever="embedding", client=client)
                client.embed_many.assert_not_called()

    def test_cache_hits_incremental_config_and_corruption(self):
        client = Mock(model="test", expected_dimension=2, base_url="http://127.0.0.1:8002/v1")
        client.embed_many.side_effect = lambda texts: [[1.0, 2.0] for _ in texts]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "cache.json"
            result = cached_embeddings(client, ["a", "a", "b"], path, {"v": 1}, batch_size=1)
            self.assertEqual(len(result), 3)
            self.assertEqual(client.embed_many.call_count, 2)
            cached_embeddings(client, ["b", "a"], path, {"v": 1})
            self.assertEqual(client.embed_many.call_count, 2)
            cached_embeddings(client, ["b", "c"], path, {"v": 1})
            self.assertEqual(client.embed_many.call_count, 3)
            with self.assertRaisesRegex(ValueError, "mismatch"):
                cached_embeddings(client, ["a"], path, {"v": 2})
            client.model = "changed"
            with self.assertRaisesRegex(ValueError, "mismatch"):
                cached_embeddings(client, ["a"], path, {"v": 1})
            client.model = "test"
            cache = json.loads(path.read_text())
            key = next(iter(cache["vectors_by_text_sha256"]))
            cache["vectors_by_text_sha256"][key] = [0, 0]
            path.write_text(json.dumps(cache))
            with self.assertRaisesRegex(ValueError, "Invalid"):
                cached_embeddings(client, ["a"], path, {"v": 1})

    def test_pilot_offline_provenance_and_diversity(self):
        data_dir = ROOT / "data/public_patents_v2/pilot"
        with patch("patent_agent.embedding_client.EmbeddingClient.embed_many", side_effect=AssertionError("Network forbidden")):
            report = run_research(query="battery thermal", data_dir=data_dir)
        self.assertEqual(report["configuration"]["document_count"], 60)
        evidence = report["evidence"]
        self.assertGreater(len(evidence), 0)
        self.assertLessEqual(len(evidence), 5)
        self.assertEqual(len({e["patent_id"] for e in evidence}), len(evidence))
        docs = {d.patent_id: d for d in load_public_documents(data_dir)}
        md = render_markdown(report)
        for rank, e in enumerate(evidence, 1):
            doc = docs[e["patent_id"]]
            self.assertEqual(e["rank"], rank)
            self.assertEqual(e["title"], doc.title)
            self.assertEqual(e["source_url"], doc.source_url)
            self.assertEqual(e["excerpt"], doc.sections[e["section"]][e["source_start"]:e["source_end"]])
            for field in ("patent_id", "source_url", "section", "excerpt", "chunk_id"):
                self.assertIn(e[field], md)
        self.assertEqual(evidence, run_research(query=report["query"], data_dir=data_dir)["evidence"])

    def test_embedding_instruction_exact_cosine_and_cache_reuse(self):
        client = Mock(model="test", expected_dimension=2, base_url="http://127.0.0.1:8002/v1")
        client.embed_many.side_effect = lambda texts: [[1.0, float("battery" in t.lower())] for t in texts]
        with tempfile.TemporaryDirectory() as tmp:
            kwargs = dict(verification_mode="lexical", query="battery", data_dir=ROOT / "data/public_patents_v2/pilot",
                          retriever="embedding", client=client, cache_path=Path(tmp) / "cache.json")
            report = run_research(**kwargs)
            self.assertEqual(len(report["patent_candidates"]), 20)
            self.assertEqual(report["status"], "insufficient_evidence")
            sent = [t for call in client.embed_many.call_args_list for t in call.args[0]]
            self.assertIn(INSTRUCTION + "battery", sent)
            client.reset_mock()
            self.assertEqual(report, run_research(**kwargs))
            client.embed_many.assert_not_called()


if __name__ == "__main__":
    unittest.main()
