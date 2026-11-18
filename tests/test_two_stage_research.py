from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from patent_agent.documents import ChunkConfig, load_public_documents
from patent_agent.research import render_markdown, run_research
from patent_agent.staged_retrieval import INSTRUCTION, LocalRanker, retrieve_patents
from patent_agent.verification import LexicalVerifier, Verification


class TwoStageResearchTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)
        (self.data / "metadata.json").write_text('{"contains_confidential_data": false, "classification": "fictional"}')
        self.rows = [
            {"patent_id": "TITLE", "title": "battery cooling during charging", "abstract": ""},
            {"patent_id": "BODY", "title": "Battery apparatus", "abstract": "A battery cooling circuit operates during charging.",
             "claims": "A battery cooling loop operating during charging."},
            {"patent_id": "NOISE", "title": "MOBILE COMMUNICATIONS RESOURCE MANAGEMENT SYSTEM",
             "abstract": "A wireless communications management system assigns a channel."},
            {"patent_id": "OUTSIDE", "title": "Unrelated invention", "abstract": "Optical glass and lens.",
             "description": "A battery cooling circuit operates during charging."},
        ]
        for row in self.rows:
            row["source_url"] = "https://example.org/" + row["patent_id"]
        self.write_rows()
        # All tests here, including the fake embedding integration, forbid HTTP.
        self.network = patch("urllib.request.OpenerDirector.open", side_effect=AssertionError("No HTTP allowed"))
        self.network.start()
        self.addCleanup(self.network.stop)

    def write_rows(self):
        (self.data / "patents.jsonl").write_text(''.join(json.dumps(r) + '\n' for r in self.rows))

    def test_title_only_and_patent_candidate_boundary(self):
        report = run_research(verification_mode="lexical", query="battery cooling during charging", data_dir=self.data, candidate_k=2)
        ids = {c["patent_id"] for c in report["patent_candidates"]}
        self.assertEqual(ids, {"TITLE", "BODY"})
        self.assertEqual([e["patent_id"] for e in report["evidence"]], ["BODY"])
        for item in report["candidate_diagnostics"]:
            self.assertIn(item["patent_id"], ids)
            self.assertNotEqual(item["section"], "title")
        # OUTSIDE has an exact-match description but cannot enter stage two.
        self.assertNotIn("OUTSIDE", {d["patent_id"] for d in report["candidate_diagnostics"]})
        title_only = run_research(verification_mode="lexical", query="battery cooling during charging", data_dir=self.data, candidate_k=1)
        self.assertEqual(title_only["patent_candidates"][0]["patent_id"], "TITLE")
        self.assertEqual(title_only["evidence"], [])
        self.assertEqual(title_only["status"], "insufficient_evidence")

    def test_rejected_never_pads_and_all_stage_provenance_fields(self):
        report = run_research(verification_mode="lexical", query="battery cooling during charging", data_dir=self.data, candidate_k=3, top_k=5)
        self.assertLess(len(report["evidence"]), 5)
        candidates = {c["patent_id"]: c for c in report["patent_candidates"]}
        sources = {r["patent_id"]: r for r in self.rows}
        rejected = [d for d in report["candidate_diagnostics"] if d["relevance_status"] == "rejected"]
        self.assertTrue(rejected)
        md = render_markdown(report)
        for item in rejected:
            self.assertFalse(item["selected"])
            self.assertTrue(item["rejection_reason"])
            self.assertNotIn(item["excerpt"], md.split("## Candidate passages", 1)[1])
        for item in report["evidence"]:
            self.assertIn(item["relevance_status"], ("direct", "partial"))
            for field in ("patent_stage_rank", "patent_stage_score", "passage_stage_rank", "passage_stage_score",
                          "chunk_id", "source_url", "source_start", "source_end", "verification_method",
                          "mechanism_match", "purpose_or_context_match", "rejection_reason"):
                self.assertIn(field, item)
            self.assertEqual(item["patent_stage_rank"], candidates[item["patent_id"]]["patent_stage_rank"])
            self.assertEqual(item["patent_stage_score"], candidates[item["patent_id"]]["patent_stage_score"])
            self.assertEqual(item["excerpt"], sources[item["patent_id"]][item["section"]][item["source_start"]:item["source_end"]])
            self.assertIn(item["excerpt"], md)
        self.assertEqual(sum(d["selected"] for d in report["candidate_diagnostics"]), len(report["evidence"]))

    def test_empty_evidence_and_scores_cannot_override_verifier(self):
        verifier = Mock()
        verifier.verify.return_value = Verification("rejected", False, False, "manual_review_required",
                                                    "test-independent-verifier", [], [], [], [], "test")
        report = run_research(verification_mode="lexical", query="battery cooling during charging", data_dir=self.data, verifier=verifier)
        self.assertGreater(report["candidate_diagnostics"][0]["passage_stage_score"], 0)
        self.assertEqual(report["evidence"], [])
        self.assertEqual(report["status"], "insufficient_evidence")
        self.assertIn("insufficient_evidence", render_markdown(report))
        self.assertEqual(len(verifier.verify.call_args.args), 2)  # Query and raw excerpt only.

    def test_direct_partial_rejected_and_negation_are_explicit(self):
        verifier = LexicalVerifier()
        excerpt = "A battery cooling circuit operates during charging."
        direct = verifier.verify("battery cooling during charging", excerpt)
        partial = verifier.verify("liquid battery cooling during charging", excerpt)
        rejected = verifier.verify("battery cooling during charging", "Mobile resource management.")
        self.assertEqual(direct.relevance_status, "direct")
        self.assertEqual(partial.relevance_status, "partial")
        self.assertIn("liquid", partial.missing_terms)
        self.assertEqual(rejected.relevance_status, "rejected")
        self.assertFalse(rejected.mechanism_match)
        self.assertEqual(verifier.verify("battery cooling during charging", "Battery cooling without charging.").rejection_reason,
                         "negation_requires_manual_review")
        self.assertEqual(verifier.verify("battery", excerpt).relevance_status, "rejected")

    def test_patent_cap_applies_after_verification(self):
        report = run_research(verification_mode="lexical", query="battery cooling during charging", data_dir=self.data,
                              candidate_k=2, max_chunks_per_patent=2)
        self.assertEqual(len(report["evidence"]), 2)
        self.assertEqual({e["section"] for e in report["evidence"]}, {"abstract", "claims"})
        self.assertEqual([e["rank"] for e in report["evidence"]], [1, 2])

    def test_embedding_inputs_reuse_and_configuration_rejection(self):
        client = Mock(model="fake", expected_dimension=2, base_url="http://127.0.0.1:8002/v1")
        client.embed_many.side_effect = lambda texts: [[1.0, float("battery" in t.lower())] for t in texts]
        kwargs = dict(query="battery cooling during charging", data_dir=self.data, retriever="embedding",
                      client=client, cache_path=self.data / "cache.json")
        first = run_research(verification_mode="lexical", **kwargs)
        sent = [text for call in client.embed_many.call_args_list for text in call.args[0]]
        self.assertIn(self.rows[1]["title"] + '\n\n' + self.rows[1]["abstract"], sent)
        self.assertIn(INSTRUCTION + kwargs["query"], sent)
        self.assertIn(self.rows[1]["abstract"], sent)
        self.assertNotIn(self.rows[0]["title"], sent)  # No title-only stage-two input.
        self.assertTrue(first["evidence"])
        client.reset_mock()
        self.assertEqual(first, run_research(verification_mode="lexical", **kwargs))
        client.embed_many.assert_not_called()
        for change in ({"chunk_config": ChunkConfig(500, 50)},):
            with self.assertRaisesRegex(ValueError, "configuration mismatch"):
                run_research(verification_mode="lexical", **kwargs, **change)
        client.expected_dimension = 3
        with self.assertRaisesRegex(ValueError, "configuration mismatch"):
            run_research(verification_mode="lexical", **kwargs)
        client.embed_many.assert_not_called()

    def test_candidate_limits_and_invalid_verifier_status(self):
        documents = load_public_documents(self.data)
        with self.assertRaises(ValueError):
            retrieve_patents("battery", documents, LocalRanker("bm25"), 0)
        for parameter in ("candidate_k", "top_k", "max_chunks_per_patent"):
            with self.assertRaises(ValueError):
                run_research(verification_mode="lexical", query="battery", data_dir=self.data, **{parameter: 0})
        verifier = Mock()
        verifier.verify.return_value = Verification("unknown", True, True, None, "test", [], [], [], [], "test")
        with self.assertRaisesRegex(ValueError, "invalid status"):
            run_research(verification_mode="lexical", query="battery cooling", data_dir=self.data, verifier=verifier)


if __name__ == "__main__":
    unittest.main()
