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


def deblind(
    *, review_paths: list[Path], key_path: Path, output_path: Path
) -> int:
    key_records = _read_jsonl(key_path)
    key_by_blind_id = {
        item["blind_candidate_id"]: item for item in key_records
    }
    if len(key_by_blind_id) != len(key_records):
        raise ValueError("Pool key contains duplicate blind candidate IDs")

    judgments = []
    seen: set[tuple[str, str, str]] = set()
    for review_path in review_paths:
        for item in _read_jsonl(review_path):
            blind_id = item["blind_candidate_id"]
            if blind_id not in key_by_blind_id:
                raise ValueError(f"Unknown blind candidate ID: {blind_id}")
            if item.get("grade") not in VALID_GRADES:
                raise ValueError(f"Incomplete or invalid grade: {blind_id}")
            if (
                not isinstance(item.get("annotator_id"), str)
                or not item["annotator_id"]
            ):
                raise ValueError(f"Missing annotator ID: {blind_id}")
            if (
                not isinstance(item.get("rationale"), str)
                or not item["rationale"].strip()
            ):
                raise ValueError(f"Missing rationale: {blind_id}")
            if not isinstance(item.get("hard_negative"), bool):
                raise ValueError(f"Missing hard-negative decision: {blind_id}")
            if item["hard_negative"] and item["grade"] != "not_relevant":
                raise ValueError(f"Hard negative must be not relevant: {blind_id}")

            key = key_by_blind_id[blind_id]
            judgment_key = (
                item["annotator_id"],
                key["query_id"],
                key["patent_id"],
            )
            if judgment_key in seen:
                raise ValueError(f"Duplicate reviewer judgment: {judgment_key}")
            seen.add(judgment_key)
            judgments.append(
                {
                    "annotator_id": item["annotator_id"],
                    "grade": item["grade"],
                    "hard_negative": item["hard_negative"],
                    "patent_id": key["patent_id"],
                    "query_id": key["query_id"],
                    "rationale": item["rationale"].strip(),
                }
            )

    judgments.sort(
        key=lambda item: (
            item["annotator_id"],
            item["query_id"],
            item["patent_id"],
        )
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        "".join(json.dumps(item, sort_keys=True) + "\n" for item in judgments),
        encoding="utf-8",
    )
    return len(judgments)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Deblind completed benchmark v2 review files."
    )
    parser.add_argument("--review", action="append", required=True, type=Path)
    parser.add_argument(
        "--key",
        type=Path,
        default=PROJECT_ROOT / "artifacts" / "benchmark_v2_pool_key.jsonl",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "artifacts" / "benchmark_v2_judgments.jsonl",
    )
    args = parser.parse_args()
    count = deblind(
        review_paths=args.review,
        key_path=args.key,
        output_path=args.output,
    )
    print("BENCHMARK V2 REVIEW DEBLINDED")
    print(f"judgment_count={count}")
    print(f"output={args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
