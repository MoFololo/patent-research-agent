from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
VALID_GRADES = {"highly_relevant", "partially_relevant", "not_relevant"}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def validate(data_dir: Path) -> dict[str, int]:
    patents = _read_jsonl(data_dir / "patents.jsonl")
    queries = _read_jsonl(data_dir / "queries.jsonl")
    judgments = _read_jsonl(data_dir / "judgments.jsonl")
    patent_ids = {item["patent_id"] for item in patents}
    query_ids = {item["query_id"] for item in queries}
    domains = {item["domain"] for item in queries}

    if not 150 <= len(patents) <= 300:
        raise ValueError("benchmark v2 must contain 150-300 patents")
    if not 25 <= len(queries) <= 40:
        raise ValueError("benchmark v2 must contain 25-40 queries")
    if not 4 <= len(domains) <= 6:
        raise ValueError("benchmark v2 must contain 4-6 query domains")
    if len(patent_ids) != len(patents) or len(query_ids) != len(queries):
        raise ValueError("patent and query IDs must be unique")
    required_patent_fields = {
        "patent_id",
        "title",
        "abstract",
        "source_url",
        "domain",
    }
    if any(not required_patent_fields <= set(item) for item in patents):
        raise ValueError("patent records are missing required fields")

    grades_by_query: dict[str, set[str]] = {query_id: set() for query_id in query_ids}
    hard_negative_queries: set[str] = set()
    seen: set[tuple[str, str, str]] = set()
    for item in judgments:
        if item["query_id"] not in query_ids or item["patent_id"] not in patent_ids:
            raise ValueError("judgment references an unknown query or patent")
        if item["grade"] not in VALID_GRADES:
            raise ValueError("judgment has an invalid grade")
        key = (item["annotator_id"], item["query_id"], item["patent_id"])
        if key in seen:
            raise ValueError("duplicate annotator judgment")
        seen.add(key)
        if item["annotator_id"] == "adjudicated":
            grades_by_query[item["query_id"]].add(item["grade"])
            if item.get("hard_negative", False):
                if item["grade"] != "not_relevant":
                    raise ValueError("hard negatives must be not relevant")
                hard_negative_queries.add(item["query_id"])

    for query_id, grades in grades_by_query.items():
        if grades != VALID_GRADES:
            raise ValueError(f"{query_id} needs all three adjudicated grades")
        if query_id not in hard_negative_queries:
            raise ValueError(f"{query_id} needs an adjudicated hard negative")
    return {
        "domain_count": len(domains),
        "judgment_count": len(judgments),
        "patent_count": len(patents),
        "query_count": len(queries),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate the completed benchmark v2.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "public_patents_v2",
    )
    args = parser.parse_args()
    counts = validate(args.data_dir)
    print("BENCHMARK V2 VALID")
    for name, value in counts.items():
        print(f"{name}={value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
