"""Run an offline BM25 or loopback embedding extractive research report."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from patent_agent.documents import ChunkConfig
from patent_agent.embedding_client import EmbeddingClient
from patent_agent.research import render_markdown, run_research


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--query", required=True, help="Public or fictional query only")
    parser.add_argument("--data-dir", type=Path, default=PROJECT_ROOT / "data/public_patents_v2/pilot")
    parser.add_argument("--retriever", choices=("bm25", "embedding"), default="bm25")
    parser.add_argument("--verification-mode", choices=("off", "lexical"), default="off")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--candidate-k", type=int, default=20)
    parser.add_argument("--max-length", type=int, default=1000)
    parser.add_argument("--overlap", type=int, default=150)
    parser.add_argument("--max-chunks-per-patent", type=int, default=1)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--base-url", default="http://127.0.0.1:8002/v1")
    parser.add_argument("--model", default="Qwen/Qwen3-Embedding-4B")
    parser.add_argument("--dimension", type=int, default=2560)
    parser.add_argument("--cache", type=Path, default=PROJECT_ROOT / "artifacts/two_stage_embeddings.json")
    parser.add_argument("--json-output", type=Path, default=PROJECT_ROOT / "artifacts/two_stage_research.json")
    parser.add_argument("--markdown-output", type=Path, default=PROJECT_ROOT / "artifacts/two_stage_research.md")
    args = parser.parse_args()
    # Restrict writes to ignored artifacts and refuse overwriting existing reports/labels.
    artifacts = (PROJECT_ROOT / "artifacts").resolve()
    paths = [args.json_output.resolve(), args.markdown_output.resolve(), args.cache.resolve()]
    if len(set(paths)) != 3 or any(not p.is_relative_to(artifacts) for p in paths):
        parser.error("Output and cache paths must be distinct files within project artifacts/")
    if any(p.exists() for p in paths[:2]):
        parser.error("Report output already exists; choose new output names")
    try:
        report = run_research(query=args.query, data_dir=args.data_dir, retriever=args.retriever,
            top_k=args.top_k, candidate_k=args.candidate_k, verification_mode=args.verification_mode, chunk_config=ChunkConfig(args.max_length, args.overlap),
            max_chunks_per_patent=args.max_chunks_per_patent,
            client=EmbeddingClient(base_url=args.base_url, model=args.model, expected_dimension=args.dimension)
                   if args.retriever == "embedding" else None,
            cache_path=args.cache, batch_size=args.batch_size)
        markdown = render_markdown(report)
        for path, content in ((paths[0], json.dumps(report, indent=2, ensure_ascii=False) + "\n"),
                              (paths[1], markdown)):
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("x", encoding="utf-8") as stream:
                stream.write(content)
    except (ValueError, OSError, RuntimeError):
        # Do not leak input text, service response bodies or vectors in error logs.
        parser.exit(1, "Research failed: validate dataset, configuration, cache and local service.\n")
    print(f"Research complete: {len(report['candidate_passages'])} candidate passages; verifier={args.verification_mode}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
