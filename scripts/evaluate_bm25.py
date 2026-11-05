from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from patent_agent.bm25 import bm25_top_k  # noqa: E402


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def evaluate(*, data_dir: Path, output_path: Path) -> dict[str, Any]:
    patents = _read_jsonl(data_dir / "patents.jsonl")
    queries = _read_jsonl(data_dir / "queries.jsonl")
    patent_ids = [patent["patent_id"] for patent in patents]
    patents_by_id = {patent["patent_id"]: patent for patent in patents}
    document_texts = [
        f"{patent['title']}\n\n{patent['abstract']}" for patent in patents
    ]

    query_results = []
    for query in queries:
        ranked = bm25_top_k(
            query["query"],
            document_texts,
            patent_ids,
            top_k=len(patent_ids),
        )
        query_results.append(
            {
                "query": query["query"],
                "query_id": query["query_id"],
                "ranked_ids": [result.patent_id for result in ranked],
                "top_5": [
                    {
                        "patent_id": result.patent_id,
                        "rank": result.rank,
                        "score": result.score,
                        "source_url": patents_by_id[result.patent_id]["source_url"],
                        "title": patents_by_id[result.patent_id]["title"],
                    }
                    for result in ranked[:5]
                ],
            }
        )

    report = {
        "configuration": {
            "b": 0.75,
            "document_count": len(patents),
            "document_text": "title + abstract",
            "k1": 1.5,
            "query_count": len(queries),
            "ranking": "Okapi BM25",
            "tokenization": "lowercase ASCII alphanumeric tokens",
        },
        "queries": query_results,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the public patent BM25 baseline.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "public_patents",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "artifacts" / "public_patent_bm25.json",
    )
    args = parser.parse_args()

    report = evaluate(data_dir=args.data_dir, output_path=args.output)
    print("BM25 BASELINE COMPLETE")
    print(f"report={args.output}")
    for query in report["queries"]:
        print(f"\n{query['query_id']}")
        for result in query["top_5"]:
            print(
                f"  {result['rank']}. {result['patent_id']} "
                f"score={result['score']:.4f}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
