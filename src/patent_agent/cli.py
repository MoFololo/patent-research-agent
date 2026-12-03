"""Shared argparse CLI and legacy-script implementation. No network in BM25."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from uuid import uuid4

from patent_agent.documents import ChunkConfig
from patent_agent.embedding_client import EmbeddingClient, EmbeddingClientError
from patent_agent.errors import CacheError, ConfigurationError, DatasetError, OutputError
from patent_agent.output import validate_paths, write_reports
from patent_agent.research import render_markdown, run_research

CASES = (
    ("battery", "battery thermal management during charging"),
    ("video", "detecting and tracking objects across video image frames"),
    ("security", "secure authentication and encrypted communication between network devices"),
)


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's original message can echo a private query/path argument.
        self.exit(2, "configuration: check arguments and use --help.\n")


def _contents(report, jp: Path, mp: Path):
    return [(jp, json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"),
            (mp, render_markdown(report))]


def run_demos(*, data_dir: Path, output_prefix: Path) -> list[dict]:
    root = Path.cwd() / "artifacts"
    paths = [(query, Path(str(output_prefix) + f"_{slug}.json"),
              Path(str(output_prefix) + f"_{slug}.md")) for slug, query in CASES]
    validate_paths([p for _, jp, mp in paths for p in (jp, mp)], root=root)
    contents, summary = [], []
    for query, jp, mp in paths:
        report = run_research(query=query, data_dir=data_dir, retriever="bm25",
                              verification_mode="off", candidate_k=20, top_k=5)
        contents.extend(_contents(report, jp, mp))
        summary.append({"query": query, "patent_candidates": len(report["patent_candidates"]),
                        "candidate_passages": len(report["candidate_passages"]),
                        "json_output": str(jp), "markdown_output": str(mp), "verification_mode": "off"})
    write_reports(contents, root=root)
    return summary


def _parser() -> argparse.ArgumentParser:
    parser = SafeParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    online = sub.add_parser("online", help="Search Europe PMC MED papers and PAT patents (public queries only)")
    online.add_argument("--query", required=True)
    online.add_argument("--public-query", action="store_true", required=True,
                        help="Confirm sending reviewed public queries to the selected sources")
    online.add_argument("--sources", nargs="+", choices=("europe_pmc", "europe_pat", "crossref", "epo"),
                        default=["europe_pmc", "europe_pat", "crossref", "epo"])
    online.add_argument("--search-query", action="append", default=[], help="Reviewed query; repeat up to three times")
    online.add_argument("--pages", type=int, default=1)
    online.add_argument("--page-size", type=int, default=5)
    online.add_argument("--date-from", default="")
    online.add_argument("--date-to", default="")
    online.add_argument("--open-access-only", action="store_true", help="Filter Europe PMC papers to OA; other sources unchanged")
    online.add_argument("--retriever", choices=("bm25", "embedding"), default="bm25")
    online.add_argument("--mode", choices=("online", "library"), default="online")
    research = sub.add_parser("research", help="Generate a public candidate report")
    demo = sub.add_parser("demo", help="Run three offline public queries")
    for child in (research, demo):
        child.add_argument("--data-dir", type=Path, default=Path("data/public_patents_v2/pilot"),
                           help="Public dataset directory (default relative to current working directory)")
    demo.add_argument("--output-prefix", type=Path, default=Path("artifacts") / ("demo_" + uuid4().hex),
                      help="Unused prefix within current directory's artifacts/")
    research.add_argument("--query", required=True, help="Public or fictional query only")
    research.add_argument("--retriever", choices=("bm25", "embedding"), default="bm25")
    research.add_argument("--verification-mode", choices=("off", "lexical"), default="off")
    for flag, default in (("top-k", 5), ("candidate-k", 20), ("max-length", 1000),
                          ("overlap", 150), ("max-chunks-per-patent", 1), ("batch-size", 16), ("dimension", 2560)):
        research.add_argument("--" + flag, type=int, default=default)
    research.add_argument("--base-url", default="http://127.0.0.1:8002/v1")
    research.add_argument("--model", default="Qwen/Qwen3-Embedding-4B")
    research.add_argument("--cache", type=Path, default=Path("artifacts/two_stage_embeddings.json"))
    research.add_argument("--json-output", type=Path, default=Path("artifacts/two_stage_research.json"))
    research.add_argument("--markdown-output", type=Path, default=Path("artifacts/two_stage_research.md"))
    return parser


def _research(args):
    root = Path.cwd() / "artifacts"
    validate_paths([args.json_output, args.markdown_output], root=root, cache=args.cache)
    try:
        config = ChunkConfig(args.max_length, args.overlap)
        if not args.query.strip() or min(args.top_k, args.candidate_k, args.max_chunks_per_patent,
                                        args.batch_size, args.dimension) <= 0:
            raise ValueError("Invalid limits")
        client = (EmbeddingClient(base_url=args.base_url, model=args.model, expected_dimension=args.dimension)
                  if args.retriever == "embedding" else None)
    except ValueError as exc:
        raise ConfigurationError() from exc
    report = run_research(query=args.query, data_dir=args.data_dir, retriever=args.retriever,
                          top_k=args.top_k, candidate_k=args.candidate_k,
                          verification_mode=args.verification_mode, chunk_config=config,
                          max_chunks_per_patent=args.max_chunks_per_patent, client=client,
                          cache_path=args.cache, batch_size=args.batch_size)
    contents = _contents(report, args.json_output, args.markdown_output)
    write_reports(contents, root=root)
    print(f"Research complete: {len(report['candidate_passages'])} candidate passages; verifier={args.verification_mode}")


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "online":
            from patent_agent.online import run_online
            from patent_agent.online_options import OnlineOptions
            try:
                options = OnlineOptions(sources=tuple(args.sources), queries=tuple(args.search_query), pages=args.pages,
                    page_size=args.page_size, date_from=args.date_from, date_to=args.date_to,
                    open_access_only=args.open_access_only, retriever=args.retriever, mode=args.mode)
                options.plan(args.query)
            except ValueError:
                raise ConfigurationError() from None
            result = run_online(query=args.query, public_query=args.public_query, options=options)
            print(json.dumps({"run_id": result["run_id"], "documents": len(result["documents"]),
                              "evidence": len(result["evidence"]), "generation": result["generation"],
                              "sources": [{"source": s["source"], "status": s["status"]} for s in result["searches"]]}))
        elif args.command == "research":
            _research(args)
        else:
            summary = run_demos(data_dir=args.data_dir, output_prefix=args.output_prefix)
            print(json.dumps({"query_count": len(summary), "retriever": "bm25", "verifier_used": False,
                              "cases": summary}, ensure_ascii=False, indent=2))
    except Exception as exc:
        errors = (
            (DatasetError, 3, "dataset", "check the public dataset directory and JSON/JSONL format; use --data-dir"),
            (OutputError, 4, "output", "choose unused output names/--output-prefix inside artifacts/ and check permissions"),
            (CacheError, 5, "cache", "specify a new --cache path; preserve the existing cache"),
            (EmbeddingClientError, 6, "embedding", "check the local loopback service or SSH tunnel; BM25 works offline"),
            (ConfigurationError, 2, "configuration", "check arguments and use --help"),
        )
        for kind, code, category, advice in errors:
            if isinstance(exc, kind):
                if isinstance(exc, OutputError) and exc.cleanup_incomplete:
                    advice += "; output may be incomplete; inspect the output directory before retrying"
                parser.exit(code, f"{category}: {advice}.\n")
        parser.exit(1, "internal: Research failed unexpectedly; retry with new output names or report the failure category.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
