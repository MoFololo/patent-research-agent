from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _audit_id(seed: int, query_id: str, patent_id: str) -> str:
    value = f"audit:{seed}:{query_id}:{patent_id}".encode()
    return f"audit-{hashlib.sha256(value).hexdigest()[:12]}"


def build_audit_sample(
    *,
    data_dir: Path,
    source_annotator: str,
    review_path: Path,
    key_path: Path,
    random_per_query: int = 3,
    seed: int = 20261115,
) -> tuple[int, int, int]:
    """Build a blind audit with random pairs plus every source hard negative."""
    if random_per_query <= 0:
        raise ValueError("random_per_query must be positive")

    patents = {
        item["patent_id"]: item for item in _read_jsonl(data_dir / "patents.jsonl")
    }
    queries = {
        item["query_id"]: item for item in _read_jsonl(data_dir / "queries.jsonl")
    }
    source = [
        item
        for item in _read_jsonl(data_dir / "judgments.jsonl")
        if item["annotator_id"] == source_annotator
    ]
    by_query: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in source:
        by_query[item["query_id"]].append(item)
    if set(by_query) != set(queries):
        raise ValueError("source annotator must cover every query")

    selected: list[tuple[dict[str, Any], str]] = []
    for query_id in sorted(queries):
        judgments = by_query[query_id]
        hard_negatives = [item for item in judgments if item["hard_negative"]]
        if len(hard_negatives) != 1:
            raise ValueError(
                f"expected exactly one source hard negative for {query_id}"
            )
        ordinary = [item for item in judgments if not item["hard_negative"]]
        if len(ordinary) < random_per_query:
            raise ValueError(f"not enough ordinary candidates for {query_id}")
        rng = random.Random(f"{seed}:{query_id}")
        for item in rng.sample(ordinary, random_per_query):
            selected.append((item, "representative_random"))
        selected.append((hard_negatives[0], "hard_negative_stress"))

    random.Random(seed).shuffle(selected)
    review_records = []
    key_records = []
    for judgment, stratum in selected:
        query_id = judgment["query_id"]
        patent_id = judgment["patent_id"]
        patent = patents[patent_id]
        blind_id = _audit_id(seed, query_id, patent_id)
        review_records.append(
            {
                "abstract": patent["abstract"],
                "annotator_id": None,
                "blind_candidate_id": blind_id,
                "grade": None,
                "hard_negative": None,
                "query": queries[query_id]["query"],
                "query_id": query_id,
                "rationale": None,
                "title": patent["title"],
            }
        )
        key_records.append(
            {
                "audit_stratum": stratum,
                "blind_candidate_id": blind_id,
                "patent_id": patent_id,
                "query_id": query_id,
            }
        )

    for path, records in ((review_path, review_records), (key_path, key_records)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "".join(json.dumps(record, sort_keys=True) + "\n" for record in records),
            encoding="utf-8",
        )
    stress_count = sum(
        item["audit_stratum"] == "hard_negative_stress" for item in key_records
    )
    return len(review_records), len(queries), stress_count


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build a stratified blind audit sample from benchmark v2 labels."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "public_patents_v2" / "pilot",
    )
    parser.add_argument("--source-annotator", default="reviewer-ai-pilot")
    parser.add_argument("--random-per-query", type=int, default=3)
    parser.add_argument("--seed", type=int, default=20261115)
    parser.add_argument(
        "--review-output",
        type=Path,
        default=PROJECT_ROOT / "artifacts" / "v2_pilot_audit_blind.jsonl",
    )
    parser.add_argument(
        "--key-output",
        type=Path,
        default=PROJECT_ROOT / "artifacts" / "v2_pilot_audit_key.jsonl",
    )
    args = parser.parse_args()
    pair_count, query_count, stress_count = build_audit_sample(
        data_dir=args.data_dir,
        source_annotator=args.source_annotator,
        review_path=args.review_output,
        key_path=args.key_output,
        random_per_query=args.random_per_query,
        seed=args.seed,
    )
    print("BENCHMARK V2 AUDIT SAMPLE COMPLETE")
    print(f"query_count={query_count}")
    print(f"audit_pair_count={pair_count}")
    print(f"hard_negative_stress_count={stress_count}")
    print(f"review_output={args.review_output}")
    print(f"key_output={args.key_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
