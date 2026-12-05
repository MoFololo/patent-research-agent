"""Download fallbacks by public identifier, and the second-reading citation support check."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from patent_agent.generation import GenerationClient, GenerationError
from patent_agent.online import render_online
from patent_agent.online_sources import PublicDocument, SourceError
from patent_agent.originals import Fetched, acquire, google_patent_ids, patent_number
from test_dual_search import PDF


def doc(kind='patent', source_id='CN201361196Y', doi='', page_url='https://europepmc.org/article/PAT/CN201361196Y'):
    return PublicDocument(kind, 'Europe PMC PAT', source_id, page_url, 'Brake lamp', '', '', '2026-01-01T00:00:00+00:00',
                          'A short abstract.', 'abstract', [], doi=doi, page_url=page_url)


class Fetcher:
    def __init__(self):
        self.urls = []

    def get(self, url):
        self.urls.append(url)
        if 'europepmc.org' in url or 'doi.org' in url:
            raise SourceError('Document host returned HTTP 403')
        if 'patents.google.com' in url:
            body = ('<title>CN201361196Y</title><meta name="citation_pdf_url" content="https://patentimages.example/x.pdf">'
                    '<main><p>' + 'Description of the brake lamp with an accelerometer. ' * 20 + '</p></main>')
            return Fetched(url, 'html', body.encode())
        if url.endswith('.pdf'):
            return Fetched(url, 'pdf', PDF)
        raise SourceError('Document host returned HTTP 404')


class Lookup:
    def __init__(self, payload):
        self.payload, self.urls = payload, []

    def get(self, url):
        self.urls.append(url)
        return json.dumps(self.payload).encode()


class FallbackTests(unittest.TestCase):
    def setUp(self):
        (Path.cwd() / 'artifacts').mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=Path.cwd() / 'artifacts')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_patent_number_forms(self):
        self.assertEqual(patent_number(doc()), 'CN201361196Y')
        self.assertEqual(patent_number(doc(source_id='US 2014/0123456 A1')), 'US20140123456A1')
        self.assertEqual(patent_number(doc(kind='paper', source_id='CN201361196Y')), '')
        self.assertEqual(patent_number(doc(source_id='PMC123')), '')
        self.assertEqual(patent_number(doc(source_id='WO2011061642')), 'WO2011061642')
        # Europe PMC spellings checked against Google Patents on 2026-12-05.
        self.assertEqual(google_patent_ids('US2011015142'), ['US2011015142', 'US20110015142A1'])
        self.assertEqual(google_patent_ids('KR101128148B'), ['KR101128148B', 'KR101128148B1'])
        self.assertEqual(google_patent_ids('CN201361196Y'), ['CN201361196Y'])

    def test_refused_patent_page_falls_back_to_google_patents_only_when_approved(self):
        fetcher = Fetcher()
        plain = acquire(doc(), self.root, fetcher)
        self.assertIsNone(plain.original)
        self.assertFalse(any('google' in u for u in fetcher.urls))
        fetcher = Fetcher()
        found = acquire(doc(), self.root, fetcher, fallbacks=True, lookup=Lookup({}))
        self.assertEqual(fetcher.urls[:2], ['https://europepmc.org/article/PAT/CN201361196Y', 'https://patents.google.com/patent/CN201361196Y/en'])
        self.assertIsNotNone(found.original)
        self.assertEqual(found.content_scope, 'pdf_text')

    def test_doi_falls_back_to_openalex_pdf_locations(self):
        lookup = Lookup({'best_oa_location': {'pdf_url': 'https://repo.example/paper.pdf'}, 'locations': [{'pdf_url': None}]})
        fetcher = Fetcher()
        found = acquire(doc('paper', '10.1/x', '10.1/x', 'https://doi.org/10.1/x'), self.root, fetcher, fallbacks=True, lookup=lookup)
        self.assertEqual(lookup.urls, ['https://api.openalex.org/works/doi:10.1/x?select=locations,best_oa_location'])
        self.assertIn('https://repo.example/paper.pdf', fetcher.urls)
        self.assertIsNotNone(found.original)


class SupportCheckTests(unittest.TestCase):
    analysis = {'findings': [{'text': 'The lamp brightens on braking.', 'citations': [{'id': 'E1', 'quote': 'brightens'}]}],
                'differences': [{'text': 'Both use a sensor.', 'citations': [{'id': 'E1', 'quote': 'sensor'}]}],
                'limitations': [{'text': 'Claims unknown.', 'citations': [{'id': 'E1', 'quote': 'x'}]}]}
    coverage = [{'feature_index': 0, 'status': 'related_evidence', 'text': 'Brightening', 'comparison': 'Same', 'gaps': '',
                 'citations': [{'id': 'E1', 'quote': 'brightens'}]}]

    def client(self, reply):
        client = GenerationClient('http://127.0.0.1:8003/v1', 'chat-model')
        client.sent = []
        def complete(system, content, schema=None):
            client.sent.append(content)
            return reply(content)
        client.complete = complete
        return client

    def test_each_cited_statement_is_checked_except_limitations(self):
        verdicts = ['supported', 'not_supported', 'partly_supported']
        client = self.client(lambda c: {'checks': [{'item': i, 'verdict': verdicts[i], 'reason': 'Because.'} for i in range(len(c['items']))]})
        result = client.check_support(self.analysis, self.coverage, [])
        self.assertEqual([(r['section'], r['verdict']) for r in result['items']],
                         [('findings', 'supported'), ('differences', 'not_supported'), ('feature_coverage', 'partly_supported')])
        self.assertEqual(result['counts'], {'supported': 1, 'partly_supported': 1, 'not_supported': 1})
        self.assertNotIn('Claims unknown.', json.dumps(client.sent))

    def test_invalid_reply_is_an_error(self):
        client = self.client(lambda c: {'checks': [{'item': 0, 'verdict': 'maybe', 'reason': 'x'}]})
        with self.assertRaises(GenerationError):
            client.check_support(self.analysis, self.coverage, [])

    def test_report_shows_each_verdict_and_a_summary(self):
        evidence = [{'citation_id': 'E1', 'content_scope': 'abstract', 'source_url': 'https://example.org', 'source_start': 0,
                     'source_end': 9, 'document_id': 'd', 'content_hash': 'h', 'excerpt': 'brightens sensor x'}]
        support = {'status': 'checked', 'counts': {'supported': 0, 'partly_supported': 0, 'not_supported': 1},
                   'items': [{'section': 'differences', 'index': 0, 'citation': 'E1', 'verdict': 'not_supported', 'reason': 'No sensor named.'}]}
        report = {'run_id': 'r', 'query': 'q', 'searches': [], 'documents': [], 'evidence': evidence, 'analysis': self.analysis,
                  'generation': {'status': 'generated_citations_checked', 'message': 'ok'}, 'limitations': [],
                  'private_context': {'invention': 'idea', 'features': ['Brightening'], 'approval': {}, 'support_check': support}}
        text = render_online(report)
        self.assertIn('support check: NOT supported by the quote; No sensor named\\.', text)
        self.assertIn('0 supported, 0 partly supported, 1 not supported', text)


if __name__ == '__main__':
    unittest.main()
