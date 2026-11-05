from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path
from statistics import fmean
from typing import Any, Sequence

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from patent_agent.embedding_client import EmbeddingClient  # noqa: E402
from patent_agent.retrieval import (  # noqa: E402
    cosine_top_k,
    ndcg_at_k,
    recall_at_k,
    reciprocal_rank,
)

GRADE_VALUES = {
    "highly_relevant": 2,
    "partially_relevant": 1,
    "not_relevant": 0,
}


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    records = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not records:
        raise ValueError(f"Dataset file is empty: {path}")
    return records


def _load_relevance(data_dir: Path) -> dict[str, dict[str, int]]:
    relevance: dict[str, dict[str, int]] = {}
    for judgments_path in sorted(data_dir.glob("graded_judgments*.jsonl")):
        for item in _read_jsonl(judgments_path):
            query_relevance = relevance.setdefault(item["query_id"], {})
            for judgment in item["judgments"]:
                patent_id = judgment["patent_id"]
                if patent_id in query_relevance:
                    raise ValueError(
                        f"Duplicate judgment: {item['query_id']} {patent_id}"
                    )
                query_relevance[patent_id] = GRADE_VALUES[judgment["grade"]]
    return relevance


def _embed_in_batches(
    client: EmbeddingClient,
    texts: Sequence[str],
    *,
    batch_size: int,
) -> tuple[np.ndarray, float]:
    if batch_size <= 0:
        raise ValueError("batch_size must be positive")

    vectors: list[list[float]] = []
    started = time.perf_counter()
    for offset in range(0, len(texts), batch_size):
        vectors.extend(client.embed_many(texts[offset : offset + batch_size]))
    elapsed_seconds = time.perf_counter() - started
    return np.asarray(vectors, dtype=np.float64), elapsed_seconds


def evaluate(
    *,
    data_dir: Path,
    output_path: Path,
    batch_size: int,
    client: EmbeddingClient,
    query_mode: str,
    rank_only: bool = False,
) -> dict[str, Any]:
    patents = _read_jsonl(data_dir / "patents.jsonl")
    queries = _read_jsonl(data_dir / "queries.jsonl")
    relevance_by_query = {} if rank_only else _load_relevance(data_dir)

    patent_ids = [patent["patent_id"] for patent in patents]
    patents_by_id = {patent["patent_id"]: patent for patent in patents}
    document_texts = [
        f"{patent['title']}\n\n{patent['abstract']}" for patent in patents
    ]
    if query_mode == "plain":
        query_texts = [query["query"] for query in queries]
    elif query_mode == "instruction":
        query_texts = [
            "Instruct: Retrieve patents relevant to this patent search query.\n"
            f"Query: {query['query']}"
            for query in queries
        ]
    else:
        raise ValueError(f"Unsupported query mode: {query_mode}")

    client.health_check()
    document_vectors, document_seconds = _embed_in_batches(
        client,
        document_texts,
        batch_size=batch_size,
    )
    query_vectors, query_seconds = _embed_in_batches(
        client,
        query_texts,
        batch_size=batch_size,
    )

    query_results = []
    for query, query_vector in zip(queries, query_vectors, strict=True):
        ranked = cosine_top_k(
            query_vector,
            document_vectors,
            patent_ids,
            top_k=len(patent_ids),
        )
        ranked_ids = [result.patent_id for result in ranked]
        relevance_by_id = relevance_by_query.get(query["query_id"], {})
        relevant_ids = {
            patent_id
            for patent_id, relevance in relevance_by_id.items()
            if relevance > 0
        }

        top_five = []
        for result in ranked[:5]:
            patent = patents_by_id[result.patent_id]
            top_five.append(
                {
                    "patent_id": result.patent_id,
                    "rank": result.rank,
                    "score": result.score,
                    "source_url": patent["source_url"],
                    "title": patent["title"],
                }
            )
            if not rank_only:
                top_five[-1]["is_relevant"] = result.patent_id in relevant_ids
                top_five[-1]["relevance_grade"] = relevance_by_id.get(
                    result.patent_id, 0
                )

        query_result = {
            "query_id": query["query_id"],
            "query": query["query"],
            "ranked_ids": ranked_ids,
            "top_1": top_five[0],
            "top_5": top_five,
        }
        if not rank_only:
            query_result.update(
                {
                    "mrr": reciprocal_rank(ranked_ids, relevant_ids),
                    "ndcg_at_10": ndcg_at_k(ranked_ids, relevance_by_id, 10),
                    "ndcg_at_5": ndcg_at_k(ranked_ids, relevance_by_id, 5),
                    "recall_at_10": recall_at_k(ranked_ids, relevant_ids, 10),
                    "recall_at_5": recall_at_k(ranked_ids, relevant_ids, 5),
                }
            )
        query_results.append(query_result)

    report = {
        "configuration": {
            "batch_size": batch_size,
            "document_count": len(patents),
            "document_text": "title + abstract",
            "embedding_dimension": client.expected_dimension,
            "model": client.model,
            "query_count": len(queries),
            "query_mode": query_mode,
            "ranking": "exact cosine similarity",
        },
        "latency_seconds": {
            "document_embedding_per_document": document_seconds / len(patents),
            "document_embedding_total": document_seconds,
            "query_embedding_per_query": query_seconds / len(queries),
            "query_embedding_total": query_seconds,
            "total_embedding": document_seconds + query_seconds,
        },
        "queries": query_results,
    }
    if not rank_only:
        report["metrics"] = {
            "mrr": fmean(result["mrr"] for result in query_results),
            "ndcg_at_10": fmean(result["ndcg_at_10"] for result in query_results),
            "ndcg_at_5": fmean(result["ndcg_at_5"] for result in query_results),
            "recall_at_10": fmean(result["recall_at_10"] for result in query_results),
            "recall_at_5": fmean(result["recall_at_5"] for result in query_results),
        }
        report["metric_definitions"] = {
            "recall_at_5": "Coverage of all grade-1-or-2 judgments in Top-5.",
            "recall_at_10": "Coverage of all grade-1-or-2 judgments in Top-10.",
            "ndcg_at_5": "Graded Top-5 ranking quality using gains 0, 1, and 3.",
            "ndcg_at_10": "Graded Top-10 ranking quality using gains 0, 1, and 3.",
            "mrr": "Reciprocal rank of the first grade-1-or-2 judgment.",
        }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def rescore_existing_report(
    *, data_dir: Path, report_path: Path, output_path: Path
) -> dict[str, Any]:
    """Apply the current graded metrics to a previously saved ranking."""
    report = json.loads(report_path.read_text(encoding="utf-8"))
    relevance_by_query = _load_relevance(data_dir)
    for query in report["queries"]:
        relevance_by_id = relevance_by_query[query["query_id"]]
        relevant_ids = {
            patent_id
            for patent_id, relevance in relevance_by_id.items()
            if relevance > 0
        }
        ranked_ids = query.get(
            "ranked_ids",
            [result["patent_id"] for result in query["top_5"]],
        )
        query["mrr"] = reciprocal_rank(ranked_ids, relevant_ids)
        query["ndcg_at_10"] = ndcg_at_k(ranked_ids, relevance_by_id, 10)
        query["ndcg_at_5"] = ndcg_at_k(ranked_ids, relevance_by_id, 5)
        query["ranked_ids"] = ranked_ids
        query["recall_at_10"] = recall_at_k(ranked_ids, relevant_ids, 10)
        query["recall_at_5"] = recall_at_k(ranked_ids, relevant_ids, 5)
        query.pop("recall_at_1", None)
        query.pop("reciprocal_rank", None)
        query.pop("relevant_patent_ids", None)
        for result in query["top_5"]:
            relevance = relevance_by_id.get(result["patent_id"], 0)
            result["is_relevant"] = relevance > 0
            result["relevance_grade"] = relevance

    report["metrics"] = {
        "mrr": fmean(query["mrr"] for query in report["queries"]),
        "ndcg_at_10": fmean(
            query["ndcg_at_10"] for query in report["queries"]
        ),
        "ndcg_at_5": fmean(
            query["ndcg_at_5"] for query in report["queries"]
        ),
        "recall_at_10": fmean(
            query["recall_at_10"] for query in report["queries"]
        ),
        "recall_at_5": fmean(
            query["recall_at_5"] for query in report["queries"]
        ),
    }
    report.pop("metric_definition", None)
    report["metric_definitions"] = {
        "recall_at_5": "Coverage of all grade-1-or-2 judgments in Top-5.",
        "recall_at_10": "Coverage of all grade-1-or-2 judgments in Top-10.",
        "ndcg_at_5": "Graded Top-5 ranking quality using gains 0, 1, and 3.",
        "ndcg_at_10": "Graded Top-10 ranking quality using gains 0, 1, and 3.",
        "mrr": "Reciprocal rank of the first grade-1-or-2 judgment.",
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def _print_summary(report: dict[str, Any], output_path: Path) -> None:
    latency = report["latency_seconds"]
    print("RETRIEVAL EVALUATION COMPLETE")
    if "metrics" in report:
        metrics = report["metrics"]
        print(f"Recall@5={metrics['recall_at_5']:.4f}")
        print(f"Recall@10={metrics['recall_at_10']:.4f}")
        print(f"nDCG@5={metrics['ndcg_at_5']:.4f}")
        print(f"nDCG@10={metrics['ndcg_at_10']:.4f}")
        print(f"MRR={metrics['mrr']:.4f}")
    else:
        print("metrics=not_scored")
    print(f"document_embedding_seconds={latency['document_embedding_total']:.4f}")
    print(f"query_embedding_seconds={latency['query_embedding_total']:.4f}")
    print(f"report={output_path}")
    print("\nTOP-5 RESULTS FOR MANUAL REVIEW")
    for query in report["queries"]:
        print(f"\n{query['query_id']}")
        for result in query["top_5"]:
            summary = (
                f"  {result['rank']}. {result['patent_id']} "
                f"score={result['score']:.4f}"
            )
            if "relevance_grade" in result:
                summary += f" grade={result['relevance_grade']}"
            print(summary)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Evaluate exact cosine retrieval on the public patent seed set."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "public_patents",
    )
    parser.add_argument(
        "--output",
        type=Path,
    )
    parser.add_argument(
        "--query-mode",
        choices=("plain", "instruction"),
        default="plain",
    )
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument(
        "--rank-only",
        action="store_true",
        help="Generate rankings before judgments exist; do not compute metrics.",
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8002/v1")
    parser.add_argument("--timeout-seconds", type=float, default=120.0)
    parser.add_argument(
        "--reuse-rankings",
        type=Path,
        help="Rescore a saved embedding report without requesting embeddings.",
    )
    args = parser.parse_args()
    output_path = args.output
    if output_path is None:
        filename = (
            "public_patent_evaluation.json"
            if args.query_mode == "plain"
            else "public_patent_evaluation_instructed.json"
        )
        output_path = PROJECT_ROOT / "artifacts" / filename

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.reuse_rankings is not None:
        report = rescore_existing_report(
            data_dir=args.data_dir,
            report_path=args.reuse_rankings,
            output_path=output_path,
        )
    else:
        client = EmbeddingClient(
            base_url=args.base_url,
            timeout_seconds=args.timeout_seconds,
        )
        report = evaluate(
            data_dir=args.data_dir,
            output_path=output_path,
            batch_size=args.batch_size,
            client=client,
            query_mode=args.query_mode,
            rank_only=args.rank_only,
        )
    _print_summary(report, output_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
