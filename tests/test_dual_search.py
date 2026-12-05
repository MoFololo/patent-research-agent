"""Synthetic regression for web search + databases + originals in one private task.

No test here contacts a real service; docs/dual_search.md records real runs.
"""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.parse import unquote
from uuid import uuid4

from fastapi.testclient import TestClient

from patent_agent.embedding_client import EmbeddingClientError
from patent_agent.generation import GenerationError
from patent_agent.identity import merge_documents, patent_number
from patent_agent.online_sources import SourceError
from patent_agent.originals import Fetched, PublicFetcher, public_target, read_pdf
from patent_agent.private_workflow import PrivateWorkflow
from patent_agent.web import create_app
from patent_agent.web_search import OpenAIWebSearch

IDEA = '自行车尾灯检测急刹后自动增亮，同时避免路面颠簸造成误触发 CANARY_5512'
# Shares no keyword with the Chinese features; only meaning connects them.
SEMANTIC = 'The rear lamp intensifies when an accelerometer reports strong slowing of the cycle. ' * 4


def make_pdf(text):
    stream = b'BT /F1 12 Tf 10 700 Td (' + text.encode() + b') Tj ET'
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>',
               b'<< /Length ' + str(len(stream)).encode() + b' >>\nstream\n' + stream + b'\nendstream',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>']
    out, offsets = b'%PDF-1.4\n', []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += str(number).encode() + b' 0 obj\n' + body + b'\nendobj\n'
    xref = len(out)
    out += b'xref\n0 6\n0000000000 65535 f \n' + b''.join(b'%010d 00000 n \n' % o for o in offsets)
    return out + b'trailer << /Size 6 /Root 1 0 R >>\nstartxref\n' + str(xref).encode() + b'\n%%EOF'


PDF = make_pdf(SEMANTIC)


class Model:
    model = 'synthetic-chat'
    last_metadata = {'configured_model': model, 'reported_model': model}
    fail = False

    def propose(self, invention):
        return {'features': ['急刹后尾灯自动增亮'], 'questions': ['如何检测急刹'], 'queries': ['bicycle brake light']}

    def generate(self, _invention, evidence):
        if self.fail:
            raise GenerationError('Synthetic model unavailable')
        return {s: [{'text': 'Synthetic', 'citations': [{'id': evidence[0]['citation_id'], 'quote': evidence[0]['excerpt'][:40]}]}]
                for s in ('findings', 'differences', 'limitations')}

    def assess_features(self, features, evidence):
        return [{'feature_index': i, 'status': 'related_evidence', 'text': 'Lamp control', 'comparison': 'Similar trigger',
                 'gaps': 'Bump rejection', 'citations': [{'id': evidence[0]['citation_id'], 'quote': evidence[0]['excerpt'][:40]}]}
                for i in range(len(features))]


class Embedder:
    model, expected_dimension, base_url = 'synthetic-embedding', 2, 'http://127.0.0.1:1/v1'
    fail = False

    def embed_many(self, texts):
        if self.fail:
            raise EmbeddingClientError('down')
        return [[1.0, 0.1] if 'accelerometer' in t or '急刹' in t else [0.1, 1.0] for t in texts]


class Response:
    def __init__(self, value): self.raw = json.dumps(value).encode()
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self, limit=-1): return self.raw


class DualSearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path.cwd() / 'artifacts')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.model, self.embedder = Model(), Embedder()
        self.calls, self.broken, self.pdf_fails = [], set(), False
        for p in (patch.dict(os.environ, {'PATENT_PRIVATE_ENABLED': '1', 'PATENT_GENERATION_TRUSTED': '1', 'OPENAI_API_KEY': 'test-key'}),
                  patch('urllib.request.OpenerDirector.open', self.external()), patch.object(PublicFetcher, 'get', self.download()),
                  patch('patent_agent.online_sources.PublicTransport._last', 0), patch('patent_agent.task_control.TaskControl.wait')):
            p.start(); self.addCleanup(p.stop)

    def external(self):
        test = self
        def opened(_opener, request, **kwargs):
            url = request.full_url
            test.calls.append((url, unquote(url) + (request.data or b'').decode()))
            host = 'openai' if 'openai' in url else 'crossref' if 'crossref' in url else 'europepmc'
            if host in test.broken:
                raise TimeoutError()
            if host == 'openai':
                link = 'https://patents.google.com/patent/GB2520034A/en?utm_source=openai'
                return Response({'output': [
                    {'type': 'web_search_call', 'action': {'type': 'search', 'queries': ['x'], 'sources': [{'url': link}]}},
                    {'type': 'message', 'content': [{'annotations': [{'type': 'url_citation', 'url': link, 'title': 'Brake light'}]}]}]})
            if host == 'crossref':
                return Response({'message': {'total-results': 1, 'items': [{'DOI': '10.1234/abc', 'title': ['Cycling study'],
                                 'abstract': 'Orchid nectar biology only.'}]}})
            return Response({'hitCount': 1, 'resultList': {'result': [{'source': 'PAT', 'id': 'GB2520034A', 'title': 'Brake light',
                             'abstractText': 'A lamp for a vehicle.'}]}})
        return opened

    def download(self):
        test = self
        def get(_fetcher, url):
            if test.pdf_fails or 'doi.org' in url:
                raise SourceError('Document host returned HTTP 403')
            if url.endswith('.pdf'):
                return Fetched(url, 'pdf', PDF)
            return Fetched(url, 'html', b'<title>Brake light</title><meta name="citation_pdf_url" content="/GB2520034A.pdf">')
        return get

    def app(self):
        return TestClient(create_app(online_root=self.root / 'public', private_workflow=PrivateWorkflow(
            self.root / 'private', self.model, self.embedder)))

    def wait(self, client, key):
        for _ in range(1000):
            row = client.get(f'/api/research/{key}/status').json()
            if row['state'] in ('complete', 'failed', 'cancelled', 'interrupted'):
                return row
            time.sleep(.01)
        self.fail('Task did not stop')

    def run_task(self, client):
        draft = client.post('/api/inventions', json={'invention': IDEA}).json()
        self.assertEqual(self.calls, [])
        review = client.post(f"/api/inventions/{draft['id']}/review", json={'queries': draft['queries']}).json()
        self.assertEqual(self.calls, [])
        self.assertEqual(set(review['envelope']['recipients']), {'openai_web', 'europe_pat', 'crossref'})
        key = str(uuid4())
        client.post(f"/api/inventions/{draft['id']}/run", json={'review_id': review['id'], 'sha256': review['sha256'], 'approved': True, 'request_id': key})
        self.assertEqual(self.wait(client, key)['state'], 'complete')
        return key, client.get(f'/api/research/{key}/report').json()

    def test_one_approval_runs_both_routes_merges_and_delivers_original(self):
        with self.app() as client:
            key, report = self.run_task(client)
            # OpenAI, Europe PMC patents, Crossref, then one approved OpenAlex lookup of the paper's DOI
            # after its publisher refused the download.
            self.assertEqual(len(self.calls), 4)
            self.assertEqual(self.calls[-1][0], 'https://api.openalex.org/works/doi:10.1234/abc?select=locations,best_oa_location')
            self.assertIn('fallback_lookups', client.get(f'/api/research/{key}/report').json()['private_context']['approval']['envelope'])
            for _, sent in self.calls:
                self.assertNotIn('CANARY_5512', sent)
                self.assertNotIn('急刹', sent)
            self.assertEqual({s['source'] for s in report['searches']}, {'OpenAI Web Search', 'Europe PMC PAT', 'Crossref'})
            patent = next(d for d in report['documents'] if d['kind'] == 'patent')
            self.assertEqual({f['source'] for f in patent['found_by']}, {'OpenAI Web Search', 'Europe PMC PAT'})
            paper = next(d for d in report['documents'] if d['kind'] == 'paper')
            self.assertEqual((paper['content_scope'], paper['original']), ('abstract', None))
            # Semantic match without keyword overlap reaches the report with a page-level location.
            evidence = report['evidence'][0]
            self.assertIn('accelerometer', evidence['excerpt'])
            self.assertEqual((evidence['page'], evidence['file_sha256']), (1, hashlib.sha256(PDF).hexdigest()))
            self.assertEqual(report['generation']['status'], 'generated_citations_checked')
        with self.app() as client:  # restart: files and report still belong to the task
            url = f"/api/research/{key}/files/{patent['original']['sha256']}"
            got = client.get(url)
            self.assertEqual(got.content, PDF)
            self.assertIn('attachment', got.headers['content-disposition'])
            self.assertIn('#page=1', client.get(f'/api/research/{key}/report?format=markdown').text)
            self.assertEqual(client.get(url[:-1] + ('0' if url[-1] != '0' else '1')).status_code, 404)
            self.assertEqual(client.get('/api/online/history').json()['runs'], [])

    def test_partial_failures_keep_other_results(self):
        self.broken = {'openai'}
        with self.app() as client:
            _, report = self.run_task(client)
            states = {s['source']: s['status'] for s in report['searches']}
            self.assertEqual(states, {'OpenAI Web Search': 'failed', 'Europe PMC PAT': 'ok', 'Crossref': 'ok'})
            self.assertTrue(report['evidence'])
            self.broken, self.pdf_fails, self.calls = {'europepmc'}, True, []
            _, report = self.run_task(client)
            self.assertTrue(all(d['original'] is None for d in report['documents']))
            self.assertTrue(any('403' in n for d in report['documents'] for n in d['notes']))

    def test_model_and_embedding_failure_keep_files_and_regenerate(self):
        with self.app() as client:
            for part in (self.model, self.embedder):
                part.fail, self.calls = True, []
                key, report = self.run_task(client)
                self.assertEqual(report['generation']['status'], 'not_generated')
                self.assertEqual(report['retrieval']['status'], 'failed' if part is self.embedder else 'ok')
                sha = next(d['original']['sha256'] for d in report['documents'] if d['original'])
                self.assertEqual(client.get(f'/api/research/{key}/files/{sha}').content, PDF)
                part.fail, self.calls, child = False, [], str(uuid4())
                client.post(f'/api/research/{key}/regenerate', json={'request_id': child})
                self.assertEqual(self.wait(client, child)['state'], 'complete')
                again = client.get(f'/api/research/{child}/report').json()
                self.assertEqual(again['generation']['status'], 'generated_citations_checked')
                self.assertEqual(client.get(f'/api/research/{child}/files/{sha}').content, PDF)
                self.assertEqual(self.calls, [])  # saved material only

    def test_search_without_tool_call_or_key_is_rejected(self):
        with patch('urllib.request.OpenerDirector.open', lambda *a, **k: Response({'output': [{'type': 'message', 'content': []}]})):
            with self.assertRaisesRegex(SourceError, 'no web_search call'):
                OpenAIWebSearch('m').search('bicycle')
        with patch.dict(os.environ, {'OPENAI_API_KEY': ''}), self.assertRaisesRegex(SourceError, 'OPENAI_API_KEY'):
            OpenAIWebSearch('m').search('bicycle')


class DownloadTests(unittest.TestCase):
    def resolve(self, address):
        return patch('patent_agent.originals.socket.getaddrinfo', lambda *a: [(2, 1, 6, '', (address, 443))])

    def test_target_and_redirect_validation(self):
        for url in ('file:///etc/passwd', 'https://u:p@example.org/', 'https://example.org:8443/'):
            with self.assertRaises(SourceError):
                public_target(url)
        for address in ('127.0.0.1', '10.0.0.5', '169.254.169.254', '224.0.0.1'):
            with self.resolve(address), self.assertRaisesRegex(SourceError, 'not a public'):
                public_target('https://example.org/a.pdf')

        class Reply:
            def __init__(self, status, headers, body=b''): self.status, self.headers, self.body = status, headers, body
            def getheader(self, name): return self.headers.get(name)
            def read(self, size):
                part, self.body = self.body[:size], self.body[size:]
                return part
        class Closed:
            def close(self): pass
        def get(reply):
            with self.resolve('93.184.216.34'), patch.object(PublicFetcher, 'open', lambda *a: (Closed(), reply)):
                return PublicFetcher().get('https://example.org/a.pdf')
        with self.assertRaisesRegex(SourceError, 'standard port'):
            get(Reply(302, {'Location': 'http://127.0.0.1:8003/v1/models'}))
        with self.assertRaisesRegex(SourceError, 'declared type'):
            get(Reply(200, {'Content-Type': 'application/pdf'}, b'<html>login</html>'))
        with self.assertRaisesRegex(SourceError, 'Unsupported'):
            get(Reply(200, {'Content-Type': 'application/zip'}, b'PK'))
        with patch('patent_agent.originals.MAX_PDF', 100), self.assertRaisesRegex(SourceError, 'size limit'):
            get(Reply(200, {'Content-Type': 'application/pdf'}, PDF))
        self.assertEqual(get(Reply(200, {'Content-Type': 'application/pdf'}, PDF)).data, PDF)

    def test_pdf_reading_and_patent_identity(self):
        text, pages, total = read_pdf(PDF)
        self.assertEqual((total, pages[0]['page']), (1, 1))
        self.assertIn('accelerometer', text)
        with self.assertRaises(SourceError):
            read_pdf(b'%PDF-1.4 broken')
        self.assertEqual(patent_number('US20070205885A1'), patent_number('US2007205885A1'))
        self.assertEqual(merge_documents([]), [])
