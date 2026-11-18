"""Read-only evaluation of patent retrieval and frozen claim/passage retrieval."""
from __future__ import annotations

import json
from collections import Counter, defaultdict
from dataclasses import asdict
from pathlib import Path
from statistics import fmean

from patent_agent.benchmark import GRADE_VALUES
from patent_agent.documents import ChunkConfig, NORMALIZATION_VERSION, load_public_documents
from patent_agent.patentmatch import digest, load_subset
from patent_agent.research import run_research
from patent_agent.retrieval import ndcg_at_k, recall_at_k, reciprocal_rank
from patent_agent.staged_retrieval import LocalRanker, retrieve_patents
from patent_agent.verification import LexicalVerifier


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def metrics(ranked_ids: list[str], grades: dict[str, int]) -> dict:
    relevant = {key for key, grade in grades.items() if grade > 0}
    if not relevant:
        raise ValueError("Evaluation query must have positive judgments")
    return {"recall_at_5": recall_at_k(ranked_ids, relevant, 5),
            "ndcg_at_5": ndcg_at_k(ranked_ids, grades, 5),
            "mrr": reciprocal_rank(ranked_ids, relevant)}


def means(rows: list[dict], key: str = "metrics") -> dict:
    return {name: fmean(row[key][name] for row in rows) for name in rows[0][key]}


def load_frozen_instructed(path: Path, queries: list[dict], patent_ids: set[str]) -> dict:
    """Validate legacy complete rankings; never infer passage scores from them."""
    report = json.loads(path.read_text(encoding="utf-8"))
    config = report["configuration"]
    if (config.get("query_mode") != "instruction" or config.get("document_text") != "title + abstract"
        or config.get("document_count") != len(patent_ids) or config.get("query_count") != len(queries)
        or config.get("ranking") != "exact cosine similarity"):
        raise ValueError("Frozen ranking configuration mismatch")
    rows = {row["query_id"]: row for row in report["queries"]}
    if len(rows) != len(report["queries"]) or set(rows) != {q["query_id"] for q in queries}:
        raise ValueError("Frozen ranking query IDs mismatch")
    for query in queries:
        row = rows[query["query_id"]]
        if row["query"] != query["query"] or len(row["ranked_ids"]) != len(patent_ids) or set(row["ranked_ids"]) != patent_ids:
            raise ValueError("Frozen ranking texts or corpus IDs mismatch")
    return rows


def evaluate_pilot(data_dir: Path, *, method: str = "embedding", client=None,
                   cache_path: Path | None = None, instructed_rankings: Path | None = None) -> dict:
    documents = load_public_documents(data_dir)
    queries = read_jsonl(data_dir / "queries.jsonl")
    gold = defaultdict(dict)
    for row in read_jsonl(data_dir / "judgments.jsonl"):
        if row["annotator_id"] == "reviewer-ai-pilot":
            if row["patent_id"] in gold[row["query_id"]]:
                raise ValueError("Duplicate primary judgment")
            gold[row["query_id"]][row["patent_id"]] = GRADE_VALUES[row["grade"]]
    if set(gold) != {q["query_id"] for q in queries}:
        raise ValueError("Missing query judgments")
    frozen = load_frozen_instructed(instructed_rankings, queries, {d.patent_id for d in documents}) if instructed_rankings else None
    ranker = LocalRanker(method, client=client, cache_path=cache_path,
                        generation={"normalization": NORMALIZATION_VERSION, "chunking": asdict(ChunkConfig())})
    rows, frozen_rows = [], []
    counts = Counter()
    for query in queries:
        qid = query["query_id"]
        # Complete stage-one ranking is required for untruncated MRR.
        ranked = retrieve_patents(query["query"], documents, ranker, len(documents))
        research = run_research(verification_mode="lexical", query=query["query"], data_dir=data_dir, retriever=method,
                                client=client, cache_path=cache_path)
        counts.update(research["verification_counts"])
        rows.append({"query_id": qid, "ranked_ids": [r.patent_id for r in ranked],
                     "metrics": metrics([r.patent_id for r in ranked], gold[qid]),
                     "verification_counts": research["verification_counts"],
                     "evidence_count": len(research["evidence"]), "status": research["status"]})
        if frozen:
            frozen_rows.append({"query_id": qid, "metrics": metrics(frozen[qid]["ranked_ids"], gold[qid])})
    report = {"retriever": method, "query_count": len(queries), "patent_metrics": means(rows),
              "queries": rows, "verification_counts": dict(counts),
              "verification_count_scope": "all second-stage candidates for all queries, before final cap",
              "gold_policy": "unchanged reviewer-ai-pilot primary judgments; audits/adjudications retained separately",
              "metric_policy": "grade>0 relevant; unjudged=0; nDCG gains 2^grade-1; MRR uses full patent ranking",
              "input_sha256": {name: digest((data_dir / name).read_bytes()) for name in
                               ("patents.jsonl", "queries.jsonl", "judgments.jsonl")},
              "passage_metrics": None, "passage_metric_status": "pilot has patent judgments, no passage gold"}
    if frozen:
        report["instructed_embedding_primary_baseline"] = {
            "execution": "reused_frozen_patent_rankings_not_live_embeddings",
            "ranking_sha256": digest(instructed_rankings.read_bytes()),
            "patent_metrics": means(frozen_rows), "queries": frozen_rows,
            "limitation": "legacy file has no original corpus content hash; query texts, full patent ID sets and configuration validated; no passage inference"}
    elif method == "embedding":
        report["instructed_embedding_primary_baseline"] = {"execution": "live_or_cached_embeddings", "patent_metrics": means(rows)}
    else:
        report["instructed_embedding_primary_baseline"] = {"execution": "not_run"}
    return report


def evaluate_patentmatch(data_dir: Path, *, method: str = "embedding", client=None,
                         cache_path: Path | None = None) -> dict:
    manifest, pairs = load_subset(data_dir)
    passages = {p["passage_id"]: p for p in pairs}
    queries = {}
    grades = defaultdict(dict)
    for pair in pairs:
        queries[pair["query_id"]] = pair["query"]
        existing = grades[pair["query_id"]].get(pair["passage_id"])
        if existing is not None and existing != pair["grade"]:
            raise ValueError("Conflicting passage labels")
        grades[pair["query_id"]][pair["passage_id"]] = pair["grade"]
    ranker = LocalRanker(method, client=client, cache_path=cache_path,
                        generation={"evaluation": "patentmatch-exported-passages-v1"})
    verifier = LexicalVerifier()
    rows, counts, top_counts = [], Counter(), Counter()
    for qid, query in queries.items():
        ranked = ranker.rank(query, [p["passage"] for p in passages.values()], list(passages))
        diagnostics, accepted = [], []
        for result in ranked:
            passage = passages[result.patent_id]
            verdict = asdict(verifier.verify(query, passage["passage"]))
            counts[verdict["relevance_status"]] += 1
            if result.rank <= 5:
                top_counts[verdict["relevance_status"]] += 1
            if verdict["relevance_status"] != "rejected":
                accepted.append(result.patent_id)
            diagnostics.append({"passage_id": result.patent_id, "rank": result.rank, "score": result.score,
                                "source_record_number": passage["source_record_number"],
                                "gold_grade": grades[qid].get(result.patent_id), **verdict})
        rows.append({"query_id": qid, "metrics": metrics([r.patent_id for r in ranked], grades[qid]),
                     "accepted_metrics": metrics(accepted, grades[qid]), "diagnostics": diagnostics})
    return {"retriever": method, "query_mode": "instruction" if method == "embedding" else "plain",
            "query_count": len(queries), "passage_count": len(passages),
            "subset_sha256": manifest["pairs_sha256"], "passage_metrics": means(rows),
            "accepted_passage_metrics": means(rows, "accepted_metrics"), "queries": rows,
            "verification_counts": {s: counts[s] for s in ("direct", "partial", "rejected")},
            "top5_verification_counts": {s: top_counts[s] for s in ("direct", "partial", "rejected")},
            "protocol": "rank all unique frozen passages for each claim, never just the 2 labelled alternatives",
            "limitations": "Tiny external diagnostic. Cross-query passages unjudged and scored as zero; label 1/X positive and 0/A negative are independent of verifier statuses. Export lacks complete title+abstract, so this evaluates passage retrieval only, not stage-one recall."}
