"""Small, reviewable public-query plan. No semantic privacy transformation."""
from dataclasses import asdict, dataclass
from datetime import date
import re

SOURCE_NAMES = ('europe_pmc', 'europe_pat', 'crossref', 'epo', 'openai_web')


@dataclass(frozen=True)
class OnlineOptions:
    sources: tuple[str, ...] = ('europe_pmc', 'europe_pat', 'crossref', 'epo')
    queries: tuple[str, ...] = ()
    pages: int = 1
    page_size: int = 5
    date_from: str = ''
    date_to: str = ''
    open_access_only: bool = False
    retriever: str = 'bm25'
    mode: str = 'online'
    fetch_originals: bool = False  # private workflow only
    fallback_lookups: bool = False  # Google Patents / OpenAlex lookups by public identifier; private workflow only
    web_model: str = ''

    def __post_init__(self):
        object.__setattr__(self, "sources", tuple(self.sources))
        object.__setattr__(self, "queries", tuple(self.queries))
        if not self.sources or len(set(self.sources)) != len(self.sources) or any(s not in SOURCE_NAMES for s in self.sources):
            raise ValueError('Invalid sources')
        if not 1 <= self.pages <= 3 or not 1 <= self.page_size <= 10:
            raise ValueError('Use 1–3 pages and 1–10 results per page')
        if len(self.queries) > 3 or any(not q.strip() or len(q) > 500 for q in self.queries):
            raise ValueError('Use at most 3 nonempty queries of 500 characters')
        for value in (self.date_from, self.date_to):
            if value and (not re.fullmatch(r'\d{4}-\d{2}-\d{2}', value) or date.fromisoformat(value).isoformat() != value):
                raise ValueError('Invalid date')
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError('Date interval reversed')
        if self.retriever not in ('bm25', 'embedding') or self.mode not in ('online', 'library'):
            raise ValueError('Invalid research mode')

    def plan(self, question):
        # Semicolon/newline clauses are an explicit simple decomposition; no hidden expansion.
        queries = list(self.queries) or [q.strip() for q in re.split(r'[;\n]+', question) if q.strip()]
        if not 1 <= len(queries) <= 3 or any(len(q) > 500 for q in queries):
            raise ValueError('Review 1–3 queries, each at most 500 characters')
        return [{'query_id': f'Q{i+1}', 'original_question': question, 'search_text': q,
                 'method': 'user-reviewed' if self.queries else 'literal-clauses-v1'} for i, q in enumerate(queries)]

    def record(self):
        return {**asdict(self), "sources": list(self.sources), "queries": list(self.queries)}
