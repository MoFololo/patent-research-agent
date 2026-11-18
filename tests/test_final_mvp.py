"""Acceptance tests for the public candidate-report MVP, without network or gold labels."""
from __future__ import annotations

from contextlib import ExitStack
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "scripts")]
from patent_agent.research import render_markdown, run_research
from patent_agent.documents import load_public_documents
from patent_agent.verification import LexicalVerifier
import run_demo_cases
import run_public_research


class FinalMVPTest(unittest.TestCase):
    def setUp(self):
        (ROOT / "artifacts").mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=ROOT / "artifacts", prefix="mvp_test_")
        self.addCleanup(self.tmp.cleanup)
        self.output = Path(self.tmp.name)
        self.data = ROOT / "data/public_patents_v2/pilot"
        self.guard = ExitStack()
        self.addCleanup(self.guard.close)
        self.guard.enter_context(patch("socket.socket.connect", side_effect=AssertionError("Network forbidden")))
        self.guard.enter_context(patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("HTTP forbidden")))

    def test_default_bypasses_even_rejecting_verifier_and_keeps_top_k(self):
        query = run_demo_cases.CASES[0][1]
        injected = Mock()
        injected.verify.side_effect = AssertionError("Must bypass injected verifier")
        with patch("patent_agent.research.LexicalVerifier", side_effect=AssertionError("Must not construct")):
            report = run_research(query=query, data_dir=self.data, verifier=injected)
        injected.verify.assert_not_called()
        self.assertEqual(report["verification_mode"], "off")
        self.assertEqual(len(report["candidate_passages"]), 5)
        self.assertEqual(report["report_status"], "candidate_passages")
        self.assertEqual(len({p['patent_id'] for p in report['candidate_passages']}), 5)
        for item in report["candidate_diagnostics"]:
            self.assertEqual(item["verification_status"], "not_verified")
            self.assertEqual(item["verification_method"], "none")
            self.assertNotIn("relevance_status", item)
            self.assertNotIn("experimental_heuristic", item)
        # The unchanged heuristic really rejects these candidates: default mode retains them.
        self.assertTrue(all(LexicalVerifier().verify(query, p["excerpt"]).relevance_status == "rejected"
                            for p in report["candidate_passages"]))

    def test_lexical_remains_experimental_and_rejections_stay_out_of_main_list(self):
        report = run_research(query=run_demo_cases.CASES[0][1], data_dir=self.data, verification_mode="lexical")
        self.assertEqual(report["report_status"], "insufficient_evidence")
        md = render_markdown(report)
        self.assertIn("have not been verified", md)
        for item in report["candidate_diagnostics"]:
            self.assertTrue(item["experimental_heuristic"])
            self.assertEqual(item["verification_method"], "lexical-facets-v1")
            if item["verification_status"] == "rejected":
                self.assertNotIn(item["excerpt"], md.split("## Candidate passages", 1)[1])

    def test_title_only_and_empty_body_status(self):
        data = self.output / "data"
        data.mkdir()
        (data / "metadata.json").write_text('{"contains_confidential_data": false}')
        (data / "patents.jsonl").write_text(json.dumps({"patent_id": "P", "title": "battery charging",
                                                         "source_url": "https://example.org/P"}))
        report = run_research(query="battery", data_dir=data)
        self.assertEqual(len(report["patent_candidates"]), 1)
        self.assertEqual(report["candidate_passages"], [])
        self.assertEqual(report["report_status"], "no_candidate_passages")
        self.assertIn("no_candidate_passages", render_markdown(report))

    def test_three_demos_offline_without_reading_labels_and_exact_sources(self):
        original_open = Path.open
        allowed = {"metadata.json", "patents.jsonl"}
        def guarded_open(path, *args, **kwargs):
            if path.resolve().is_relative_to((ROOT / "data").resolve()) and path.name not in allowed:
                raise AssertionError(f"Demo read non-source data: {path.name}")
            return original_open(path, *args, **kwargs)
        with patch.object(Path, "open", guarded_open), patch("patent_agent.research.LexicalVerifier",
                side_effect=AssertionError("Verifier forbidden")), patch("patent_agent.staged_retrieval.EmbeddingClient",
                side_effect=AssertionError("Embedding service unavailable")):
            summary = run_demo_cases.run_demos(data_dir=self.data, output_prefix=self.output / "demo")
        self.assertEqual(len(summary), 3)
        docs = {d.patent_id: d for d in load_public_documents(self.data)}
        for row in summary:
            self.assertEqual((row["patent_candidates"], row["candidate_passages"]), (20, 5))
            report = json.loads(Path(row["json_output"]).read_text())
            md = Path(row["markdown_output"]).read_text()
            self.assertEqual(report, run_research(query=row['query'], data_dir=self.data))
            self.assertEqual(report["schema_version"], 3)
            for item in report["patent_candidates"] + report["candidate_passages"]:
                self.assertIn(item["patent_id"], md)
                self.assertIn(item["source_url"], md)
            for item in report["candidate_passages"]:
                self.assertNotEqual(item["section"], "title")
                self.assertIn(item["excerpt"], md)
                self.assertEqual(item["excerpt"], docs[item["patent_id"]].sections[item["section"]]
                                 [item["source_start"]:item["source_end"]])
                self.assertLessEqual(item["patent_stage_rank"], 20)
                self.assertGreaterEqual(item["passage_stage_rank"], 1)
        before = {p: p.read_bytes() for p in self.output.iterdir()}
        with self.assertRaisesRegex(ValueError, "already exists"):
            run_demo_cases.run_demos(data_dir=self.data, output_prefix=self.output / "demo")
        self.assertEqual(before, {p: p.read_bytes() for p in self.output.iterdir()})

    def test_tracked_markdown_examples_match_current_pipeline(self):
        examples = ROOT / "examples/final_mvp"
        for slug, query in run_demo_cases.CASES:
            report = run_research(
                query=query,
                data_dir=self.data,
                retriever="bm25",
                verification_mode="off",
                candidate_k=20,
                top_k=5,
            )
            self.assertEqual(report["configuration"]["dataset"], "data/public_patents_v2/pilot")
            self.assertNotIn(str(ROOT), render_markdown(report))
            self.assertTrue(all(p["verification_status"] == "not_verified"
                                for p in report["candidate_passages"]))
            self.assertEqual(
                render_markdown(report),
                (examples / f"{slug}.md").read_text(encoding="utf-8"),
            )
        manifest = json.loads((examples / "manifest.json").read_text(encoding="utf-8"))
        for name, expected in manifest["reports_sha256"].items():
            self.assertEqual(hashlib.sha256((examples / name).read_bytes()).hexdigest(), expected)
        for name, expected in manifest["source_sha256"].items():
            self.assertEqual(hashlib.sha256((self.data / name).read_bytes()).hexdigest(), expected)

    def test_cli_default_off_and_unavailable_embedding_error(self):
        argv = ["run_public_research.py", "--query", "battery", "--data-dir", str(self.data),
                "--json-output", str(self.output / "cli.json"),
                "--markdown-output", str(self.output / "cli.md")]
        with patch.object(sys, "argv", argv), patch("sys.stdout", new_callable=io.StringIO):
            self.assertEqual(run_public_research.main(), 0)
        self.assertEqual(json.loads((self.output / "cli.json").read_text())["verification_mode"], "off")
        argv[argv.index(str(self.output / "cli.json"))] = str(self.output / "fail.json")
        argv[argv.index(str(self.output / "cli.md"))] = str(self.output / "fail.md")
        with patch.object(sys, "argv", argv + ["--retriever", "embedding"]), patch(
                "patent_agent.embedding_client.EmbeddingClient.embed_many", side_effect=RuntimeError("secret response")), patch(
                "sys.stderr", new_callable=io.StringIO) as stderr:
            with self.assertRaises(SystemExit) as error:
                run_public_research.main()
        self.assertEqual(error.exception.code, 1)
        self.assertIn("Research failed", stderr.getvalue())
        self.assertNotIn("secret response", stderr.getvalue())
        self.assertFalse((self.output / "fail.json").exists())

    def test_missing_or_confidential_declarations_refused_in_off_mode(self):
        for meta in ({}, {"contains_confidential_data": True},
                     {"contains_confidential_data": False, "classification": "confidential"}):
            (self.output / "metadata.json").write_text(json.dumps(meta))
            with self.assertRaises(ValueError):
                run_research(query="public", data_dir=self.output)

    def test_embedding_no_overlap_explanation_is_not_invented(self):
        client = Mock(model="fake", expected_dimension=2, base_url="http://127.0.0.1:8002/v1")
        client.embed_many.side_effect = lambda texts: [[1.0, 1.0] for _ in texts]
        report = run_research(query="zzzznonmatching", data_dir=self.data, retriever="embedding",
                              client=client, cache_path=self.output / "cache.json")
        for item in report["candidate_passages"]:
            self.assertEqual(item["matched_query_terms"], [])
            self.assertEqual(item["match_explanation"], "semantic retrieval candidate; no strong lexical overlap")


if __name__ == "__main__":
    unittest.main()
