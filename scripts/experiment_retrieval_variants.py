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
    return [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


def _load_judgments(data_dir: Path) -> dict[str, dict[str, int]]:
    judgments: dict[str, dict[str, int]] = {}
    for judgments_path in sorted(data_dir.glob("graded_judgments*.jsonl")):
        for item in _read_jsonl(judgments_path):
            query_judgments = judgments.setdefault(item["query_id"], {})
            for judgment in item["judgments"]:
                patent_id = judgment["patent_id"]
                if patent_id in query_judgments:
                    raise ValueError(f"Duplicate judgment: {item['query_id']} {patent_id}")
                query_judgments[patent_id] = GRADE_VALUES[judgment["grade"]]
    return judgments


def _embed_in_batches(
    client: EmbeddingClient,
    texts: Sequence[str],
    batch_size: int,
) -> tuple[np.ndarray, float]:
    vectors: list[list[float]] = []
    started = time.perf_counter()
    for offset in range(0, len(texts), batch_size):
        vectors.extend(client.embed_many(texts[offset : offset + batch_size]))
    return np.asarray(vectors, dtype=np.float64), time.perf_counter() - started


def _metrics(
    rankings: dict[str, list[str]],
    judgments: dict[str, dict[str, int]],
) -> tuple[float, float, float, list[dict[str, str]]]:
    recalls: list[float] = []
    ndcg_scores: list[float] = []
    reciprocal_ranks: list[float] = []
    unjudged: list[dict[str, str]] = []
    for query_id, ranked_ids in rankings.items():
        relevance_by_id = judgments[query_id]
        relevant = {
            patent_id for patent_id, grade in relevance_by_id.items() if grade > 0
        }
        recalls.append(recall_at_k(ranked_ids, relevant, 5))
        ndcg_scores.append(ndcg_at_k(ranked_ids, relevance_by_id, 5))
        reciprocal_ranks.append(reciprocal_rank(ranked_ids, relevant))
        unjudged.extend(
            {"query_id": query_id, "patent_id": patent_id}
            for patent_id in ranked_ids[:5]
            if patent_id not in relevance_by_id
        )
    return (
        fmean(recalls),
        fmean(ndcg_scores),
        fmean(reciprocal_ranks),
        unjudged,
    )


def experiment(
    *,
    data_dir: Path,
    output_path: Path,
    batch_size: int,
    client: EmbeddingClient,
) -> dict[str, Any]:
    patents = _read_jsonl(data_dir / "patents.jsonl")
    queries = _read_jsonl(data_dir / "queries.jsonl")
    judgments = _load_judgments(data_dir)
    patent_ids = [patent["patent_id"] for patent in patents]

    document_texts = {
        "title": [patent["title"] for patent in patents],
        "abstract": [patent["abstract"] for patent in patents],
        "title_abstract": [
            f"{patent['title']}\n\n{patent['abstract']}" for patent in patents
        ],
    }
    query_texts = {
        "plain": [query["query"] for query in queries],
        "instruction": [
            "Instruct: Retrieve patents relevant to this patent search query.\n"
            f"Query: {query['query']}"
            for query in queries
        ],
    }

    client.health_check()
    document_vectors = {}
    query_vectors = {}
    latency = {}
    for name, texts in document_texts.items():
        document_vectors[name], latency[f"documents_{name}"] = _embed_in_batches(
            client, texts, batch_size
        )
    for name, texts in query_texts.items():
        query_vectors[name], latency[f"queries_{name}"] = _embed_in_batches(
            client, texts, batch_size
        )

    variants = {}
    all_unjudged: set[tuple[str, str]] = set()
    for document_name, vectors in document_vectors.items():
        for query_name, queries_matrix in query_vectors.items():
            variant_name = f"{document_name}__{query_name}"
            rankings = {}
            for query, query_vector in zip(queries, queries_matrix, strict=True):
                rankings[query["query_id"]] = [
                    result.patent_id
                    for result in cosine_top_k(
                        query_vector,
                        vectors,
                        patent_ids,
                        top_k=len(patent_ids),
                    )
                ]
            recall, ndcg, mrr, unjudged = _metrics(rankings, judgments)
            all_unjudged.update(
                (item["query_id"], item["patent_id"]) for item in unjudged
            )
            variants[variant_name] = {
                "mrr": mrr,
                "ndcg_at_5": ndcg,
                "ranked_ids": rankings,
                "recall_at_5": recall,
                "top_5": {
                    query_id: ranked_ids[:5]
                    for query_id, ranked_ids in rankings.items()
                },
            }

    report = {
        "latency_seconds": latency,
        "unjudged_top_5_pairs": [
            {"query_id": query_id, "patent_id": patent_id}
            for query_id, patent_id in sorted(all_unjudged)
        ],
        "variants": variants,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def rescore_existing_report(
    *, data_dir: Path, report_path: Path, output_path: Path
) -> dict[str, Any]:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    judgments = _load_judgments(data_dir)
    all_unjudged: set[tuple[str, str]] = set()
    for variant in report["variants"].values():
        rankings = variant.get("ranked_ids", variant["top_5"])
        recall, ndcg, mrr, unjudged = _metrics(rankings, judgments)
        variant["recall_at_5"] = recall
        variant["ndcg_at_5"] = ndcg
        variant["mrr"] = mrr
        variant.pop("inclusive_recall_at_5", None)
        variant.pop("inclusive_mrr", None)
        all_unjudged.update(
            (item["query_id"], item["patent_id"]) for item in unjudged
        )
    report["unjudged_top_5_pairs"] = [
        {"query_id": query_id, "patent_id": patent_id}
        for query_id, patent_id in sorted(all_unjudged)
    ]
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(report, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return report


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Compare embedding query and document representations."
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "public_patents",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "artifacts" / "retrieval_variants.json",
    )
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--base-url", default="http://127.0.0.1:8002/v1")
    parser.add_argument("--timeout-seconds", type=float, default=120.0)
    parser.add_argument(
        "--reuse-rankings",
        type=Path,
        help="Rescore an existing variant report without requesting embeddings.",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    if args.reuse_rankings is not None:
        report = rescore_existing_report(
            data_dir=args.data_dir,
            report_path=args.reuse_rankings,
            output_path=args.output,
        )
    else:
        report = experiment(
            data_dir=args.data_dir,
            output_path=args.output,
            batch_size=args.batch_size,
            client=EmbeddingClient(
                base_url=args.base_url,
                timeout_seconds=args.timeout_seconds,
            ),
        )
    print("RETRIEVAL VARIANT EXPERIMENT COMPLETE")
    for name, metrics in sorted(report["variants"].items()):
        print(
            f"{name}: Recall@5={metrics['recall_at_5']:.4f} "
            f"nDCG@5={metrics['ndcg_at_5']:.4f} "
            f"MRR={metrics['mrr']:.4f}"
        )
    print(f"unjudged_top_5_pairs={len(report['unjudged_top_5_pairs'])}")
    print(f"report={args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
