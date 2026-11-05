from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from patent_agent.benchmark import build_blind_pool  # noqa: E402


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _read_rankings(path: Path) -> dict[str, list[str]]:
    report = json.loads(path.read_text(encoding="utf-8"))
    return {item["query_id"]: item["ranked_ids"] for item in report["queries"]}


def build_review_files(
    *,
    data_dir: Path,
    reports: dict[str, Path],
    review_path: Path,
    key_path: Path,
    top_k: int = 10,
    seed: int = 20261105,
) -> tuple[int, int]:
    patents = _read_jsonl(data_dir / "patents.jsonl")
    queries = _read_jsonl(data_dir / "queries.jsonl")
    patents_by_id = {item["patent_id"]: item for item in patents}
    rankings_by_system = {
        name: _read_rankings(path) for name, path in reports.items()
    }
    pool = build_blind_pool(
        query_ids=[item["query_id"] for item in queries],
        rankings_by_system=rankings_by_system,
        top_k=top_k,
        seed=seed,
    )

    review_records = []
    key_records = []
    for query in queries:
        query_id = query["query_id"]
        for candidate in pool[query_id]:
            patent_id = str(candidate["patent_id"])
            if patent_id not in patents_by_id:
                raise ValueError(f"Ranking references unknown patent: {patent_id}")
            patent = patents_by_id[patent_id]
            review_records.append(
                {
                    "abstract": patent["abstract"],
                    "annotator_id": None,
                    "blind_candidate_id": candidate["blind_candidate_id"],
                    "grade": None,
                    "hard_negative": None,
                    "query": query["query"],
                    "query_id": query_id,
                    "rationale": None,
                    "title": patent["title"],
                }
            )
            key_records.append(
                {
                    "blind_candidate_id": candidate["blind_candidate_id"],
                    "patent_id": patent_id,
                    "query_id": query_id,
                    "source_ranks": candidate["source_ranks"],
                }
            )

    for path, records in ((review_path, review_records), (key_path, key_records)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "".join(json.dumps(record, sort_keys=True) + "\n" for record in records),
            encoding="utf-8",
        )
    return len(review_records), len(queries)


def _parse_report(value: str) -> tuple[str, Path]:
    name, separator, path = value.partition("=")
    if not separator or not name or not path:
        raise argparse.ArgumentTypeError("reports must use NAME=PATH")
    return name, Path(path)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build a system-blinded benchmark v2 Top-10 union pool."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "public_patents_v2",
    )
    parser.add_argument(
        "--report",
        action="append",
        required=True,
        type=_parse_report,
        help="Ranking report as NAME=PATH; pass BM25, plain, and instructed.",
    )
    parser.add_argument(
        "--review-output",
        type=Path,
        default=PROJECT_ROOT / "artifacts" / "benchmark_v2_blind_review.jsonl",
    )
    parser.add_argument(
        "--key-output",
        type=Path,
        default=PROJECT_ROOT / "artifacts" / "benchmark_v2_pool_key.jsonl",
    )
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--seed", type=int, default=20261105)
    args = parser.parse_args()
    reports = dict(args.report)
    required = {"bm25", "embedding_plain", "embedding_instructed"}
    if set(reports) != required:
        parser.error(f"--report names must be exactly: {', '.join(sorted(required))}")

    pair_count, query_count = build_review_files(
        data_dir=args.data_dir,
        reports=reports,
        review_path=args.review_output,
        key_path=args.key_output,
        top_k=args.top_k,
        seed=args.seed,
    )
    print("BENCHMARK V2 BLIND POOL COMPLETE")
    print(f"query_count={query_count}")
    print(f"pooled_pair_count={pair_count}")
    print(f"review_output={args.review_output}")
    print(f"key_output={args.key_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
