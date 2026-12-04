"""Shared local ranking adapter and patent-level candidate retrieval."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from patent_agent.bm25 import bm25_top_k, tokenize
from patent_agent.documents import PatentDocument
from patent_agent.embedding_cache import cached_embeddings
from patent_agent.embedding_client import EmbeddingClient
from patent_agent.retrieval import cosine_top_k

INSTRUCTION = "Instruct: Retrieve patents relevant to this patent search query.\nQuery: "


@dataclass(frozen=True)
class PatentCandidate:
    patent_id: str
    title: str
    source_url: str
    patent_stage_rank: int
    patent_stage_score: float


class LocalRanker:
    def __init__(self, method: str, *, client: EmbeddingClient | None = None,
                 cache_path: Path | None = None, generation: dict | None = None,
                 batch_size: int = 16):
        if method not in ("bm25", "embedding"):
            raise ValueError("Unsupported retriever")
        if batch_size <= 0:
            raise ValueError("batch_size must be positive")
        if method == "embedding" and cache_path is None:
            raise ValueError("Embedding mode requires cache_path")
        self.method, self.cache_path, self.batch_size = method, cache_path, batch_size
        self.client = (client or EmbeddingClient()) if method == "embedding" else None
        self.generation = {"pipeline": "two-stage-v1", "patent_input": "raw title + two newlines + raw abstract",
                           "passage_input": "normalized body chunk without title",
                           "query_instruction": INSTRUCTION, **(generation or {})}

    def rank(self, query: str, texts: list[str], ids: list[str]):
        if not query.strip() or len(texts) != len(ids) or len(set(ids)) != len(ids):
            raise ValueError("Require a query and unique IDs matching texts")
        usable = [(text, key) for text, key in zip(texts, ids, strict=True)
                  if (tokenize(text) if self.method == "bm25" else text.strip())]
        if not usable:
            return []
        texts, ids = map(list, zip(*usable))
        if self.method == "bm25":
            return bm25_top_k(query, texts, ids, top_k=len(ids))
        return self.rank_many([query], texts, ids)[0]

    def rank_many(self, queries: list[str], texts: list[str], ids: list[str]):
        """Embed passages once and rank them for every query."""
        if self.method == "bm25":
            return [self.rank(query, texts, ids) if query else [] for query in queries]
        vectors = cached_embeddings(self.client, texts + [self.generation["query_instruction"] + q for q in queries],
                                    self.cache_path, self.generation, batch_size=self.batch_size)
        return [cosine_top_k(vector, vectors[:len(texts)], ids, top_k=len(ids)) for vector in vectors[len(texts):]]


def retrieve_patents(query: str, documents: list[PatentDocument], ranker: LocalRanker,
                     candidate_k: int = 20) -> list[PatentCandidate]:
    if candidate_k <= 0:
        raise ValueError("candidate_k must be positive")
    by_id = {doc.patent_id: doc for doc in documents}
    results = ranker.rank(query, [f"{doc.title}\n\n{doc.sections.get('abstract', '')}" for doc in documents],
                          [doc.patent_id for doc in documents])[:candidate_k]
    return [PatentCandidate(r.patent_id, by_id[r.patent_id].title, by_id[r.patent_id].source_url,
                            r.rank, r.score) for r in results]
