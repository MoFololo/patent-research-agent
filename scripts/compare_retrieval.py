from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from statistics import fmean
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from patent_agent.retrieval import (  # noqa: E402
    ndcg_at_k,
    recall_at_k,
    reciprocal_rank,
)
from patent_agent.rrf import reciprocal_rank_fusion  # noqa: E402

GRADE_VALUES = {
    "highly_relevant": 2,
    "partially_relevant": 1,
    "not_relevant": 0,
}
METRIC_NAMES = (
    "recall_at_5",
    "recall_at_10",
    "ndcg_at_5",
    "ndcg_at_10",
    "mrr",
)


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _load_embedding_report(
    path: Path,
) -> tuple[dict[str, list[str]], dict[str, float]]:
    report = json.loads(path.read_text(encoding="utf-8"))
    rankings = {
        query["query_id"]: query.get(
            "ranked_ids",
            [result["patent_id"] for result in query["top_5"]],
        )
        for query in report["queries"]
    }
    return rankings, report["latency_seconds"]


def _load_bm25_report(path: Path) -> dict[str, list[str]]:
    report = json.loads(path.read_text(encoding="utf-8"))
    return {
        query["query_id"]: query["ranked_ids"]
        for query in report["queries"]
    }


def _load_judgments(
    judgments_paths: list[Path],
) -> dict[str, dict[str, int]]:
    judgments: dict[str, dict[str, int]] = {}
    for judgments_path in judgments_paths:
        for item in _read_jsonl(judgments_path):
            query_judgments = judgments.setdefault(item["query_id"], {})
            for judgment in item["judgments"]:
                patent_id = judgment["patent_id"]
                if patent_id in query_judgments:
                    raise ValueError(f"Duplicate judgment: {item['query_id']} {patent_id}")
                query_judgments[patent_id] = GRADE_VALUES[judgment["grade"]]
    return judgments


def _validate_complete_rankings(
    rankings: dict[str, list[str]],
    query_ids: list[str],
    document_order: list[str],
    system_name: str,
) -> None:
    if set(rankings) != set(query_ids):
        raise ValueError(f"{system_name} query IDs do not match the benchmark")
    expected_documents = set(document_order)
    for query_id in query_ids:
        ranked_ids = rankings[query_id]
        if len(ranked_ids) != len(document_order):
            raise ValueError(f"{system_name} {query_id} is not a full ranking")
        if len(set(ranked_ids)) != len(ranked_ids):
            raise ValueError(f"{system_name} {query_id} contains duplicate IDs")
        if set(ranked_ids) != expected_documents:
            raise ValueError(f"{system_name} {query_id} document IDs do not match")


def _query_metrics(
    ranked_ids: list[str],
    relevance_by_id: dict[str, int],
) -> dict[str, float]:
    relevant_ids = {
        patent_id
        for patent_id, relevance in relevance_by_id.items()
        if relevance > 0
    }
    return {
        "recall_at_5": recall_at_k(ranked_ids, relevant_ids, 5),
        "recall_at_10": recall_at_k(ranked_ids, relevant_ids, 10),
        "ndcg_at_5": ndcg_at_k(ranked_ids, relevance_by_id, 5),
        "ndcg_at_10": ndcg_at_k(ranked_ids, relevance_by_id, 10),
        "mrr": reciprocal_rank(ranked_ids, relevant_ids),
    }


def compare(
    *,
    data_dir: Path,
    judgments_paths: list[Path],
    embedding_plain_report_path: Path,
    embedding_instructed_report_path: Path,
    bm25_report_path: Path,
    output_path: Path,
) -> dict[str, Any]:
    patents = _read_jsonl(data_dir / "patents.jsonl")
    queries = _read_jsonl(data_dir / "queries.jsonl")
    document_order = [patent["patent_id"] for patent in patents]
    query_ids = [query["query_id"] for query in queries]
    judgments = _load_judgments(judgments_paths)

    bm25_rankings = _load_bm25_report(bm25_report_path)
    plain_rankings, plain_latency = _load_embedding_report(
        embedding_plain_report_path
    )
    instructed_rankings, instructed_latency = _load_embedding_report(
        embedding_instructed_report_path
    )
    base_rankings = {
        "bm25": bm25_rankings,
        "embedding_plain": plain_rankings,
        "embedding_instructed": instructed_rankings,
    }
    for system_name, rankings in base_rankings.items():
        _validate_complete_rankings(
            rankings,
            query_ids,
            document_order,
            system_name,
        )

    rrf_timings: dict[str, float] = {}
    rrf_rankings: dict[str, dict[str, list[str]]] = {}
    for system_name, embedding_rankings in (
        ("rrf_plain", plain_rankings),
        ("rrf_instructed", instructed_rankings),
    ):
        started = time.perf_counter()
        rrf_rankings[system_name] = {
            query_id: [
                result.patent_id
                for result in reciprocal_rank_fusion(
                    [bm25_rankings[query_id], embedding_rankings[query_id]],
                    document_order,
                    top_k=len(document_order),
                )
            ]
            for query_id in query_ids
        }
        rrf_timings[system_name] = time.perf_counter() - started

    all_rankings = {**base_rankings, **rrf_rankings}
    per_query: dict[str, Any] = {}
    metric_values: dict[str, dict[str, list[float]]] = {
        system_name: {metric_name: [] for metric_name in METRIC_NAMES}
        for system_name in all_rankings
    }
    for query_id in query_ids:
        relevance_by_id = judgments[query_id]
        query_result: dict[str, Any] = {
            "highly_relevant_patent_count": sum(
                relevance == 2 for relevance in relevance_by_id.values()
            ),
            "relevant_patent_count": sum(
                relevance > 0 for relevance in relevance_by_id.values()
            ),
            "systems": {},
        }
        for system_name, rankings in all_rankings.items():
            ranked_ids = rankings[query_id]
            metrics = _query_metrics(ranked_ids, relevance_by_id)
            for metric_name, value in metrics.items():
                metric_values[system_name][metric_name].append(value)
            query_result["systems"][system_name] = {
                **metrics,
                "top_5_patent_ids": ranked_ids[:5],
                "top_10_patent_ids": ranked_ids[:10],
                "top_10_results": [
                    {
                        "grade": relevance_by_id.get(patent_id, 0),
                        "patent_id": patent_id,
                        "rank": rank,
                    }
                    for rank, patent_id in enumerate(ranked_ids[:10], start=1)
                ],
            }
        per_query[query_id] = query_result

    systems = {
        system_name: {
            metric_name: fmean(values)
            for metric_name, values in system_metrics.items()
        }
        for system_name, system_metrics in metric_values.items()
    }
    report = {
        "configuration": {
            "document_count": len(document_order),
            "document_representation": "title + abstract",
            "graded_judgment_count": sum(
                len(query_judgments) for query_judgments in judgments.values()
            ),
            "query_count": len(query_ids),
            "rrf_rank_constant": 60,
        },
        "judgment_policy": {
            "highly_relevant": 2,
            "not_relevant": 0,
            "partially_relevant": 1,
            "recall_and_mrr_threshold": "relevance grade greater than zero",
        },
        "latency_seconds": {
            "embedding_plain": plain_latency,
            "embedding_instructed": instructed_latency,
            "rrf_plain_fusion_total": rrf_timings["rrf_plain"],
            "rrf_instructed_fusion_total": rrf_timings["rrf_instructed"],
        },
        "per_query": per_query,
        "systems": systems,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compare BM25, embedding, and fixed-k RRF retrieval."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "public_patents",
    )
    parser.add_argument(
        "--judgments",
        type=Path,
        nargs="+",
        default=[
            PROJECT_ROOT / "data" / "public_patents" / "graded_judgments.jsonl",
            PROJECT_ROOT
            / "data"
            / "public_patents"
            / "graded_judgments_variants.jsonl",
        ],
    )
    parser.add_argument(
        "--embedding-plain-report",
        type=Path,
        default=PROJECT_ROOT / "artifacts" / "public_patent_evaluation.json",
    )
    parser.add_argument(
        "--embedding-instructed-report",
        type=Path,
        default=PROJECT_ROOT
        / "artifacts"
        / "public_patent_evaluation_instructed.json",
    )
    parser.add_argument(
        "--bm25-report",
        type=Path,
        default=PROJECT_ROOT / "artifacts" / "public_patent_bm25.json",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "artifacts" / "retrieval_comparison.json",
    )
    args = parser.parse_args()

    report = compare(
        data_dir=args.data_dir,
        judgments_paths=args.judgments,
        embedding_plain_report_path=args.embedding_plain_report,
        embedding_instructed_report_path=args.embedding_instructed_report,
        bm25_report_path=args.bm25_report,
        output_path=args.output,
    )
    print("RETRIEVAL COMPARISON COMPLETE")
    for system_name, metrics in report["systems"].items():
        print(
            f"{system_name}: "
            f"Recall@5={metrics['recall_at_5']:.4f} "
            f"Recall@10={metrics['recall_at_10']:.4f} "
            f"nDCG@5={metrics['ndcg_at_5']:.4f} "
            f"nDCG@10={metrics['ndcg_at_10']:.4f} "
            f"MRR={metrics['mrr']:.4f}"
        )
    print(f"report={args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
