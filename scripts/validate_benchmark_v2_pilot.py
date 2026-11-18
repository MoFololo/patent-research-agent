from __future__ import annotations

import argparse
import json
from collections import Counter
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


def validate(
    data_dir: Path, *, gold_annotator: str = "reviewer-ai-pilot"
) -> dict[str, int | str]:
    patents = _read_jsonl(data_dir / "patents.jsonl")
    queries = _read_jsonl(data_dir / "queries.jsonl")
    patent_ids = [item["patent_id"] for item in patents]
    query_ids = [item["query_id"] for item in queries]
    patent_domains = Counter(item["domain"] for item in patents)
    query_domains = Counter(item["domain"] for item in queries)

    if len(patents) != 60 or len(set(patent_ids)) != 60:
        raise ValueError("pilot must contain 60 uniquely identified patents")
    if len(queries) != 12 or len(set(query_ids)) != 12:
        raise ValueError("pilot must contain 12 uniquely identified queries")
    if len(patent_domains) != 6 or set(patent_domains.values()) != {10}:
        raise ValueError("pilot must contain 10 patents in each of six domains")
    if query_domains.keys() != patent_domains.keys() or set(query_domains.values()) != {2}:
        raise ValueError("pilot must contain two queries in each patent domain")

    required_patent_fields = {
        "abstract",
        "application_number",
        "cpc_codes",
        "domain",
        "patent_id",
        "source_dataset",
        "source_url",
        "title",
    }
    if any(set(item) != required_patent_fields for item in patents):
        raise ValueError("pilot patent fields do not match the frozen schema")
    if any(len(item["abstract"]) < 80 for item in patents):
        raise ValueError("pilot contains an unexpectedly short abstract")
    normalized_titles = [item["title"].casefold() for item in patents]
    if len(set(normalized_titles)) != len(normalized_titles):
        raise ValueError("pilot contains an exact duplicate title")

    result: dict[str, int | str] = {
        "domain_count": len(patent_domains),
        "patent_count": len(patents),
        "query_count": len(queries),
    }
    judgments_path = data_dir / "judgments.jsonl"
    if not judgments_path.exists():
        result["judgment_status"] = "not_started"
        return result

    judgments = _read_jsonl(judgments_path)
    audit_path = data_dir / "audit_judgments.jsonl"
    if audit_path.exists():
        judgments.extend(_read_jsonl(audit_path))
    known_patents = set(patent_ids)
    known_queries = set(query_ids)
    grades_by_query: dict[str, set[str]] = {
        query_id: set() for query_id in query_ids
    }
    hard_negative_queries: set[str] = set()
    seen: set[tuple[str, str, str]] = set()
    for item in judgments:
        if item["query_id"] not in known_queries or item["patent_id"] not in known_patents:
            raise ValueError("judgment references an unknown query or patent")
        if item["grade"] not in VALID_GRADES:
            raise ValueError("judgment has an invalid grade")
        key = (item["annotator_id"], item["query_id"], item["patent_id"])
        if key in seen:
            raise ValueError("duplicate annotator judgment")
        seen.add(key)
        if item["annotator_id"] == gold_annotator:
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
    result["judgment_count"] = len(judgments)
    result["reviewer_count"] = len(
        {item["annotator_id"] for item in judgments}
    )
    result["judgment_status"] = "complete"
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate benchmark v2 pilot data.")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "public_patents_v2" / "pilot",
    )
    parser.add_argument("--gold-annotator", default="reviewer-ai-pilot")
    args = parser.parse_args()
    result = validate(args.data_dir, gold_annotator=args.gold_annotator)
    print("BENCHMARK V2 PILOT VALID")
    for name, value in result.items():
        print(f"{name}={value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
