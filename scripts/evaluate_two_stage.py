"""Evaluate pilot patent retrieval and the frozen PatentMatch passage subset."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from patent_agent.embedding_client import EmbeddingClient
from patent_agent.research_evaluation import evaluate_patentmatch, evaluate_pilot


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data/public_patents_v2/pilot")
    parser.add_argument("--patentmatch-dir", type=Path, default=ROOT / "data/patentmatch_small")
    parser.add_argument("--retriever", choices=("embedding", "bm25"), default="embedding")
    parser.add_argument("--instructed-rankings", type=Path, help="Read-only legacy patent baseline; never substitutes passage embeddings")
    parser.add_argument("--cache", type=Path, default=ROOT / "artifacts/two_stage_embeddings.json")
    parser.add_argument("--passage-cache", type=Path, default=ROOT / "artifacts/patentmatch_embeddings.json")
    parser.add_argument("--base-url", default="http://127.0.0.1:8002/v1")
    parser.add_argument("--output", type=Path, default=ROOT / "artifacts/two_stage_evaluation.json")
    args = parser.parse_args()
    paths = [args.output.resolve(), args.cache.resolve(), args.passage_cache.resolve()]
    if len(set(paths)) != len(paths) or any(not p.is_relative_to((ROOT / "artifacts").resolve()) for p in paths):
        parser.error("Output/cache paths must be distinct and inside artifacts/")
    if args.output.exists():
        parser.error("Output exists; choose a new filename")
    client = EmbeddingClient(base_url=args.base_url) if args.retriever == "embedding" else None
    report = {"schema_version": 1,
              "pilot": evaluate_pilot(args.data_dir, method=args.retriever, client=client,
                                      cache_path=args.cache, instructed_rankings=args.instructed_rankings),
              "patentmatch": evaluate_patentmatch(args.patentmatch_dir, method=args.retriever,
                                                 client=client, cache_path=args.passage_cache)}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    print(json.dumps({"pilot": report["pilot"]["patent_metrics"],
                      "instructed_primary": report["pilot"]["instructed_embedding_primary_baseline"].get("patent_metrics"),
                      "patentmatch": report["patentmatch"]["passage_metrics"],
                      "patentmatch_verification": report["patentmatch"]["verification_counts"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
