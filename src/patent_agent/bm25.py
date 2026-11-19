from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Sequence


_TOKEN_PATTERN = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class BM25Result:
    rank: int
    patent_id: str
    score: float


def tokenize(text: str) -> list[str]:
    """Tokenize English patent text for the dependency-free BM25 baseline."""
    return _TOKEN_PATTERN.findall(text.lower())


def bm25_top_k(
    query: str,
    documents: Sequence[str],
    patent_ids: Sequence[str],
    *,
    top_k: int = 5,
    k1: float = 1.5,
    b: float = 0.75,
) -> list[BM25Result]:
    """Rank documents with Okapi BM25 using Robertson-style positive IDF."""
    if not query.strip():
        raise ValueError("query must not be empty")
    if not documents:
        raise ValueError("documents must not be empty")
    if len(documents) != len(patent_ids):
        raise ValueError("patent_ids must match the document count")
    if top_k <= 0:
        raise ValueError("top_k must be positive")
    if k1 <= 0:
        raise ValueError("k1 must be positive")
    if not 0 <= b <= 1:
        raise ValueError("b must be between zero and one")

    tokenized_documents = [tokenize(document) for document in documents]
    if any(not tokens for tokens in tokenized_documents):
        raise ValueError("documents must contain searchable tokens")
    document_lengths = [len(tokens) for tokens in tokenized_documents]
    average_length = sum(document_lengths) / len(document_lengths)
    term_frequencies = [Counter(tokens) for tokens in tokenized_documents]

    query_terms = list(dict.fromkeys(tokenize(query)))
    document_frequency = {
        term: sum(term in frequencies for frequencies in term_frequencies)
        for term in query_terms
    }
    document_count = len(documents)
    scores: list[float] = []
    for frequencies, document_length in zip(
        term_frequencies, document_lengths, strict=True
    ):
        score = 0.0
        length_normalization = 1 - b + b * document_length / average_length
        for term in query_terms:
            frequency = frequencies[term]
            if frequency == 0:
                continue
            frequency_in_documents = document_frequency[term]
            inverse_document_frequency = math.log(
                1
                + (document_count - frequency_in_documents + 0.5)
                / (frequency_in_documents + 0.5)
            )
            score += inverse_document_frequency * (
                frequency * (k1 + 1)
                / (frequency + k1 * length_normalization)
            )
        scores.append(score)

    ranked_indexes = sorted(
        range(document_count),
        key=lambda index: (-scores[index], index),
    )[: min(top_k, document_count)]
    return [
        BM25Result(
            rank=rank,
            patent_id=patent_ids[index],
            score=scores[index],
        )
        for rank, index in enumerate(ranked_indexes, start=1)
    ]
