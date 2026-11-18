"""Extractive public research; no labels, external searches or generative model."""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import quote

from patent_agent.bm25 import tokenize
from patent_agent.documents import ChunkConfig, NORMALIZATION_VERSION, chunk_documents, load_public_documents
from patent_agent.embedding_client import EmbeddingClient
from patent_agent.staged_retrieval import INSTRUCTION, LocalRanker, retrieve_patents
from patent_agent.verification import EvidenceVerifier, LexicalVerifier

DISCLAIMER = ("Results are retrieval candidates only, not legal conclusions about prior art, "
              "patent validity, or infringement. Evidence is extracted from the supplied source text; "
              "retrieval scores do not establish technical or legal relevance.")


LIMITATIONS = [
    "Results are retrieval candidates, not legal conclusions; scores are ranking values, not relevance probabilities.",
    "Search uses titles, abstracts and only the public sections actually present in the local dataset.",
    "No human patent expert has reviewed these results, including any experimental heuristic output.",
    "No complete global prior-art search was performed; external patent databases were not searched.",
    "Not all non-patent literature is covered; no external papers or web sources were searched.",
    "No novelty, inventive-step, validity, patentability or infringement determination was made.",
    "Do not enter confidential inventions into this system. Public or fictional queries only.",
]


@dataclass(frozen=True)
class EvidenceRecord:
    query: str
    patent_id: str
    title: str
    source_url: str
    section: str
    chunk_id: str
    excerpt: str
    rank: int
    retrieval_score: float
    retrieval_method: str
    chunk_text: str
    source_start: int
    source_end: int


def run_research(*, query: str, data_dir: Path, retriever: str = "bm25", top_k: int = 5,
                 candidate_k: int = 20, chunk_config: ChunkConfig = ChunkConfig(),
                 max_chunks_per_patent: int = 1, client: EmbeddingClient | None = None,
                 cache_path: Path | None = None, batch_size: int = 16,
                 verifier: EvidenceVerifier | None = None, verification_mode: str = "off") -> dict:
    if not query.strip() or min(top_k, candidate_k, max_chunks_per_patent) <= 0:
        raise ValueError("Require nonempty query and positive result limits")
    if verification_mode not in ("off", "lexical"):
        raise ValueError("Unsupported verification mode")
    documents = load_public_documents(data_dir)
    ranker = LocalRanker(retriever, client=client, cache_path=cache_path, batch_size=batch_size,
                        generation={"normalization": NORMALIZATION_VERSION, "chunking": asdict(chunk_config)})
    candidates = retrieve_patents(query, documents, ranker, candidate_k)
    candidates_by_id = {c.patent_id: c for c in candidates}
    chunks = [chunk for chunk in chunk_documents(
        [doc for doc in documents if doc.patent_id in candidates_by_id], chunk_config)
        if chunk.section in ("abstract", "claims", "description")]
    ranked = ranker.rank(query, [c.text for c in chunks], [c.chunk_id for c in chunks])
    by_id = {c.chunk_id: c for c in chunks}
    active_verifier = (verifier or LexicalVerifier()) if verification_mode == "lexical" else None
    counts: Counter = Counter()
    evidence, diagnostics = [], []
    for result in ranked:
        chunk = by_id[result.patent_id]
        patent = candidates_by_id[chunk.patent_id]
        verification_fields = {"verification_status": "not_verified", "verification_method": "none"}
        if active_verifier is not None:
            verification = active_verifier.verify(query, chunk.raw_text)
            if verification.relevance_status not in ("direct", "partial", "rejected"):
                raise ValueError("Verifier returned an invalid status")
            verification_fields = {**asdict(verification),
                                   "verification_status": verification.relevance_status,
                                   "experimental_heuristic": True}
        item = asdict(EvidenceRecord(query, chunk.patent_id, chunk.title, chunk.source_url,
            chunk.section, chunk.chunk_id, chunk.raw_text, result.rank, result.score,
            retriever, chunk.text, chunk.source_start, chunk.source_end))
        item.update(patent_stage_rank=patent.patent_stage_rank, patent_stage_score=patent.patent_stage_score,
                    passage_stage_rank=result.rank, passage_stage_score=result.score, **verification_fields)
        matched = sorted(set(tokenize(query)) & set(tokenize(chunk.raw_text)))
        item.update(matched_query_terms=matched,
                    match_explanation=("Matched normalized query terms: " + ", ".join(matched) if matched else
                        "semantic retrieval candidate; no strong lexical overlap" if retriever == "embedding" else
                        "No lexical overlap; candidate returned by ranking"))
        selected = (item["verification_status"] != "rejected" and len(evidence) < top_k
                    and counts[chunk.patent_id] < max_chunks_per_patent)
        diagnostics.append({**item, "selected": selected})
        if selected:
            counts[chunk.patent_id] += 1
            evidence.append({**item, "rank": len(evidence) + 1})
    # Stable public dataset identifier: never embed a user's checkout/home path.
    try:
        dataset_id = data_dir.resolve().relative_to(Path(__file__).resolve().parents[2]).as_posix()
    except ValueError:
        dataset_id = "external-public-dataset"  # Exact inputs remain identified by hashes.
    configuration = {"retriever": retriever, "top_k": top_k, "candidate_k": candidate_k,
                     "max_chunks_per_patent": max_chunks_per_patent,
                     "chunking": asdict(chunk_config), "normalization": NORMALIZATION_VERSION,
                     "document_count": len(documents), "candidate_count": len(candidates),
                     "chunk_count": len(chunks), "passage_sections": ["abstract", "claims", "description"],
                     "generation": ranker.generation, "passage_rank_scope": "all candidate body chunks",
                     "verification_mode": verification_mode, "dataset": dataset_id,
                     "selection": ("ranked body candidates; per-patent cap" if verification_mode == "off" else
                                   "experimental direct/partial only; per-patent cap; never pad Top-K"),
                     "verification_methods": sorted({d["verification_method"] for d in diagnostics})}
    if retriever == "embedding":
        configuration.update(model=ranker.client.model, dimension=ranker.client.expected_dimension,
                             base_url=ranker.client.base_url, query_mode="instruction", batch_size=batch_size)
    else:
        configuration.update(k1=1.5, b=0.75, tokenizer="ASCII English alphanumeric")
    status = ("candidate_passages" if evidence else "no_candidate_passages") if verification_mode == "off" else (
        "evidence_candidates" if evidence else "insufficient_evidence")
    return {"schema_version": 3, "query": query, "configuration": configuration,
            "report_status": status, "status": status, "retrieval_method": retriever,
            "verification_mode": verification_mode, "limitations": LIMITATIONS,
            "run_metadata": {"pipeline": "two-stage-candidates-v3",
                "input_sha256": {name: hashlib.sha256((data_dir / name).read_bytes()).hexdigest()
                                 for name in ("metadata.json", "patents.jsonl")},
                "offset_unit": "Unicode code points; section-relative; start inclusive, end exclusive",
                "matched_terms_normalization": "lowercase ASCII alphanumeric tokens; exact intersection only"},
            "disclaimer": DISCLAIMER, "patent_candidates": [asdict(c) for c in candidates],
            "verification_counts": {s: sum(d["verification_status"] == s for d in diagnostics)
                                    for s in (("not_verified",) if verification_mode == "off" else
                                              ("direct", "partial", "rejected"))},
            "candidate_diagnostics": diagnostics, "candidate_passages": evidence,
            "evidence": evidence}  # Deprecated compatibility alias, not a verification claim.


def _escape(text: str) -> str:
    return re.sub(r"([\\`*_{}\[\]()<>#+.!|~-])", r"\\\1", text)


def render_markdown(report: dict) -> str:
    config = report["configuration"]
    lines = ["# Public Patent Candidate Research Report", "", "## Research query", "",
             _escape(report["query"]), "", "## Scope and method", "",
             "Dataset: " + _escape(config["dataset"]), "",
             f"Retrieval: {report['retrieval_method']}; verification mode: {report['verification_mode']}.", "",
             f"Patent candidates: {len(report['patent_candidates'])} (limit {config['candidate_k']}); "
             f"ranked body passages: {config['chunk_count']}; selected passages: "
             f"{len(report['candidate_passages'])} (limit {config['top_k']}).", "",
             "Scores indicate ranking only, never legal or technical relevance probability. "
             "Matched query terms explain lexical overlap only, not confirmed relevance.", "",
             "Search is limited to the local dataset; no external patent databases, web or paper search.", "",
             "Status: " + report["report_status"], ""]
    if report["verification_mode"] == "lexical":
        lines += ["Experimental heuristic: true. lexical-facets-v1 results have not been verified "
                  "by a human patent professional; direct/partial are lexical diagnostics only.", ""]
    lines += ["## Candidate patents", ""]
    for item in report["patent_candidates"]:
        lines += [f"- {_escape(item['title'])} — {_escape(item['patent_id'])}; "
                  f"patent-stage rank {item['patent_stage_rank']}, score {item['patent_stage_score']:.8g}; "
                  f"[Public source](<{quote(item['source_url'], safe=':/?=&%#@+;,')}>)"]
    lines += ["", "## Candidate passages", ""]
    for item in report["candidate_passages"]:
        lines += [f"### {item['rank']}. {_escape(item['title'])}", "",
                  f"Patent: {_escape(item['patent_id'])} | Section: {item['section']}", "",
                  f"[Public source](<{quote(item['source_url'], safe=':/?=&%#@+;,')}>)", "",
                  f"Chunk: `{item['chunk_id']}` | Source span: [{item['source_start']}, {item['source_end']}) "
                  "(Unicode code points in source section)", "",
                  f"Patent stage: rank {item['patent_stage_rank']}, score {item['patent_stage_score']:.8g}; "
                  f"passage stage: rank {item['passage_stage_rank']}, score {item['passage_stage_score']:.8g}", "",
                  f"verification_status: {item['verification_status']} | "
                  f"verification_method: {item['verification_method']}", "",
                  _escape(item['match_explanation']), ""]
        if item.get("experimental_heuristic"):
            lines += ["experimental_heuristic: true; no professional verification.", ""]
        # Dynamic fences preserve raw excerpts (including Markdown) verbatim.
        fence = '`' * max(3, 1 + max((len(m) for m in re.findall(r'`+', item['excerpt'])), default=0))
        lines += [fence + "text", item["excerpt"], fence, ""]
    if not report["candidate_passages"]:
        lines += [report["report_status"] + ": No candidate passages selected within this search scope.", ""]
    lines += ["## Search limitations", ""] + ["- " + text for text in report["limitations"]]
    lines += ["", "## Run configuration", "", "```json",
              json.dumps({"configuration": config, "run_metadata": report["run_metadata"]},
                         indent=2, ensure_ascii=False), "```", ""]
    return "\n".join(lines)
