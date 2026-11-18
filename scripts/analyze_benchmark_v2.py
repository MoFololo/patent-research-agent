from __future__ import annotations

import argparse
import itertools
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import fmean
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from patent_agent.benchmark import (  # noqa: E402
    GRADE_VALUES,
    bootstrap_mean_interval,
    paired_bootstrap_delta_interval,
    reviewer_agreement,
    win_loss_tie,
)
from patent_agent.retrieval import (  # noqa: E402
    ndcg_at_k,
    recall_at_k,
    reciprocal_rank,
)


METRICS = ("recall_at_5", "ndcg_at_5", "mrr")


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _read_rankings(path: Path) -> dict[str, list[str]]:
    report = json.loads(path.read_text(encoding="utf-8"))
    return {item["query_id"]: item["ranked_ids"] for item in report["queries"]}


def _query_metrics(
    ranked_ids: list[str], relevance_by_id: dict[str, int]
) -> dict[str, float]:
    relevant_ids = {
        patent_id for patent_id, grade in relevance_by_id.items() if grade > 0
    }
    if not relevant_ids:
        raise ValueError("Each query must have at least one relevant judgment")
    return {
        "mrr": reciprocal_rank(ranked_ids, relevant_ids),
        "ndcg_at_5": ndcg_at_k(ranked_ids, relevance_by_id, 5),
        "recall_at_5": recall_at_k(ranked_ids, relevant_ids, 5),
    }


def analyze(
    *,
    data_dir: Path,
    ranking_paths: dict[str, Path],
    gold_annotator: str,
    bootstrap_samples: int,
    seed: int,
) -> dict[str, Any]:
    queries = _read_jsonl(data_dir / "queries.jsonl")
    judgments = _read_jsonl(data_dir / "judgments.jsonl")
    audit_path = data_dir / "audit_judgments.jsonl"
    if audit_path.exists():
        judgments.extend(_read_jsonl(audit_path))
    query_ids = [query["query_id"] for query in queries]
    query_by_id = {query["query_id"]: query for query in queries}

    ratings_by_reviewer: dict[str, dict[tuple[str, str], int]] = {}
    gold: dict[str, dict[str, int]] = {}
    hard_negative_counts = Counter[str]()
    for item in judgments:
        grade = GRADE_VALUES[item["grade"]]
        pair = (item["query_id"], item["patent_id"])
        reviewer = item["annotator_id"]
        reviewer_ratings = ratings_by_reviewer.setdefault(reviewer, {})
        if pair in reviewer_ratings:
            raise ValueError(f"Duplicate reviewer judgment: {reviewer} {pair}")
        reviewer_ratings[pair] = grade
        if reviewer == gold_annotator:
            gold.setdefault(item["query_id"], {})[item["patent_id"]] = grade
            if item.get("hard_negative", False):
                hard_negative_counts[item["query_id"]] += 1

    if set(gold) != set(query_ids):
        raise ValueError("Gold judgments do not cover every query")
    missing_hard_negatives = [
        query_id for query_id in query_ids if hard_negative_counts[query_id] == 0
    ]
    if missing_hard_negatives:
        raise ValueError(
            "Gold judgments need a hard negative for every query: "
            + ", ".join(missing_hard_negatives)
        )

    rankings = {name: _read_rankings(path) for name, path in ranking_paths.items()}
    per_query: dict[str, dict[str, dict[str, float]]] = {}
    metric_values: dict[str, dict[str, list[float]]] = {
        system: {metric: [] for metric in METRICS} for system in rankings
    }
    for query_id in query_ids:
        per_query[query_id] = {}
        for system, system_rankings in rankings.items():
            if query_id not in system_rankings:
                raise ValueError(f"Missing ranking for {system} {query_id}")
            metrics = _query_metrics(system_rankings[query_id], gold[query_id])
            per_query[query_id][system] = metrics
            for metric, value in metrics.items():
                metric_values[system][metric].append(value)

    systems = {
        system: {
            metric: bootstrap_mean_interval(
                values,
                samples=bootstrap_samples,
                seed=seed,
            )
            for metric, values in system_metrics.items()
        }
        for system, system_metrics in metric_values.items()
    }
    domains = {
        domain: {
            system: {
                metric: fmean(
                    per_query[query_id][system][metric]
                    for query_id in query_ids
                    if query_by_id[query_id]["domain"] == domain
                )
                for metric in METRICS
            }
            for system in rankings
        }
        for domain in sorted({query["domain"] for query in queries})
    }

    comparisons: dict[str, Any] = {}
    for left, right in itertools.combinations(sorted(rankings), 2):
        comparison_name = f"{left}_vs_{right}"
        comparisons[comparison_name] = {}
        for metric in METRICS:
            left_values = metric_values[left][metric]
            right_values = metric_values[right][metric]
            comparisons[comparison_name][metric] = {
                "left_minus_right_ci": paired_bootstrap_delta_interval(
                    left_values,
                    right_values,
                    samples=bootstrap_samples,
                    seed=seed,
                ),
                **win_loss_tie(left_values, right_values),
            }

    failure_types = Counter(
        failure_type
        for query in queries
        for failure_type in query.get("failure_types", [])
    )
    return {
        "configuration": {
            "bootstrap_samples": bootstrap_samples,
            "bootstrap_seed": seed,
            "document_representation": "title + abstract",
            "gold_annotator": gold_annotator,
            "query_count": len(query_ids),
        },
        "failure_type_counts": dict(sorted(failure_types.items())),
        "inter_annotator_agreement": reviewer_agreement(
            {
                reviewer: ratings
                for reviewer, ratings in ratings_by_reviewer.items()
                if reviewer != "adjudicated"
            }
        ),
        "pairwise_system_comparisons": comparisons,
        "per_domain": domains,
        "per_query": per_query,
        "systems": systems,
    }


def _parse_ranking(value: str) -> tuple[str, Path]:
    name, separator, path = value.partition("=")
    if not separator or not name or not path:
        raise argparse.ArgumentTypeError("rankings must use NAME=PATH")
    return name, Path(path)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Analyze benchmark v2 with confidence intervals and slices."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "public_patents_v2",
    )
    parser.add_argument(
        "--ranking", action="append", required=True, type=_parse_ranking
    )
    parser.add_argument("--gold-annotator", default="adjudicated")
    parser.add_argument("--bootstrap-samples", type=int, default=10_000)
    parser.add_argument("--seed", type=int, default=20261105)
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "artifacts" / "benchmark_v2_analysis.json",
    )
    args = parser.parse_args()
    ranking_paths = dict(args.ranking)
    if len(ranking_paths) != len(args.ranking):
        parser.error("ranking system names must be unique")
    report = analyze(
        data_dir=args.data_dir,
        ranking_paths=ranking_paths,
        gold_annotator=args.gold_annotator,
        bootstrap_samples=args.bootstrap_samples,
        seed=args.seed,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print("BENCHMARK V2 ANALYSIS COMPLETE")
    print(f"query_count={report['configuration']['query_count']}")
    print(f"report={args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
