"""OpenAI Responses `web_search` as a lead finder. Only approved query text is sent.

The model's written answer is discarded: results contribute links and titles, and
evidence comes only from material the backend subsequently fetches itself.
"""
import json
import os
import re
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from patent_agent.additional_sources import now
from patent_agent.embedding_client import _RejectRedirects
from patent_agent.identity import clean_url, identity_kind
from patent_agent.online_sources import PublicDocument, SourceError
from patent_agent.task_control import operation

ENDPOINT = 'https://api.openai.com/v1/responses'
DEFAULT_MODEL = 'gpt-6.2-astra'
INSTRUCTIONS = ('Search the web for patents, papers and technical documents about the query. '
                'Prefer pages with a freely accessible original document or PDF. '
                'List the most relevant sources with citations, one line each.')


def search_model():
    return os.getenv('OPENAI_SEARCH_MODEL', '').strip() or DEFAULT_MODEL


class OpenAIWebSearch:
    name, kind = 'OpenAI Web Search', 'web'

    def __init__(self, model=''):
        self.model = model or search_model()
        self.opener = build_opener(ProxyHandler({}), _RejectRedirects())

    def search(self, query, limit=5, *, page=1, cursor='*', date_from='', date_to='', open_access_only=False):
        key = os.getenv('OPENAI_API_KEY', '').strip()
        if not key:
            raise SourceError('Not configured: OPENAI_API_KEY required for web search')
        body = {'model': self.model, 'instructions': INSTRUCTIONS, 'input': query,
                'tools': [{'type': 'web_search'}], 'tool_choice': 'required',
                'include': ['web_search_call.action.sources'], 'store': False}
        if re.match(r'(gpt-[5-9]|o\d)', self.model):
            body['reasoning'] = {'effort': 'low'}
        request = Request(ENDPOINT, data=json.dumps(body).encode(),
                          headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + key})
        try:
            with operation('external web search (180s socket timeout)'):
                with self.opener.open(request, timeout=180) as response:
                    raw = response.read(8_000_001)
            if len(raw) > 8_000_000:
                raise SourceError('Web search response too large')
            payload = json.loads(raw)
            found, calls, issued = self.parse(payload)
        except HTTPError as exc:
            raise SourceError(f'OpenAI web search returned HTTP {exc.code}; no automatic retry') from None
        except (TimeoutError, URLError):
            raise SourceError('OpenAI web search timeout or connection unavailable') from None
        except (ValueError, KeyError, TypeError, AttributeError):
            raise SourceError('OpenAI web search returned invalid data') from None
        if not calls:
            raise SourceError('The model returned no web_search call; no results accepted')
        documents = []
        for url, title in list(found.items())[:limit]:
            documents.append(PublicDocument(identity_kind(url), self.name, url, title or url, '', '', url, now(),
                                            title or url, 'metadata', ['Link found by web search; content not yet obtained.'],
                                            page_url=url))
        return documents, {'source': self.name, 'kind': self.kind, 'query_sent': query, 'model': self.model,
                           'tool_calls': calls, 'provider_queries': issued, 'total_hits': len(found),
                           'returned': len(documents), 'limit': limit, 'status': 'ok', 'error': None, 'next_cursor': None}

    @staticmethod
    def parse(payload):
        """Cited links first, then other consulted sources; URL-deduplicated."""
        cited, consulted, issued, calls = {}, {}, [], 0
        for item in payload['output']:
            if item.get('type') == 'web_search_call':
                calls += 1
                action = item.get('action') or {}
                issued += action.get('queries') or ([action['query']] if action.get('query') else [])
                for source in action.get('sources') or []:
                    consulted.setdefault(clean_url(source.get('url')), '')
            for content in item.get('content') or []:
                for note in content.get('annotations') or []:
                    if note.get('type') == 'url_citation':
                        cited.setdefault(clean_url(note.get('url')), ' '.join(str(note.get('title') or '').split())[:500])
        merged = {url: title for url, title in {**consulted, **cited}.items() if url}
        ordered = {url: merged[url] for url in [*cited, *consulted] if url}
        return ordered, calls, issued

    def fetch(self, document):
        return document
