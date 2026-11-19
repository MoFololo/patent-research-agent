"""Lightweight schema-3 contracts; optional lexical diagnostics remain extensible."""
from typing import NotRequired, TypedDict


class PatentCandidateRecord(TypedDict):
    patent_id: str
    title: str
    source_url: str
    patent_stage_rank: int
    patent_stage_score: float


class PassageRecord(PatentCandidateRecord):
    query: str
    section: str
    chunk_id: str
    excerpt: str
    rank: int
    retrieval_score: float
    retrieval_method: str
    chunk_text: str
    source_start: int
    source_end: int
    passage_stage_rank: int
    passage_stage_score: float
    verification_status: str
    verification_method: str
    matched_query_terms: list[str]
    match_explanation: str
    experimental_heuristic: NotRequired[bool]
    selected: NotRequired[bool]
    relevance_status: NotRequired[str]
    mechanism_match: NotRequired[bool]
    purpose_or_context_match: NotRequired[bool]
    rejection_reason: NotRequired[str | None]
    matched_terms: NotRequired[list[str]]
    missing_terms: NotRequired[list[str]]
    mechanism_terms: NotRequired[list[str]]
    context_terms: NotRequired[list[str]]
    facet_strategy: NotRequired[str]


class ResearchReport(TypedDict):
    schema_version: int
    query: str
    report_status: str
    status: str
    retrieval_method: str
    verification_mode: str
    limitations: list[str]
    configuration: dict
    run_metadata: dict
    disclaimer: str
    patent_candidates: list[PatentCandidateRecord]
    candidate_passages: list[PassageRecord]
    candidate_diagnostics: list[PassageRecord]
    evidence: list[PassageRecord]
    verification_counts: dict[str, int]
