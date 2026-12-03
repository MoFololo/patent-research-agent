import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from patent_agent.additional_sources import Crossref, EPO
from patent_agent.generation import GenerationClient, GenerationError
from patent_agent.online import run_online
from patent_agent.online_options import OnlineOptions
from patent_agent.online_sources import SourceError
from patent_agent.online_store import history, library, load_report
from tests.test_online import source


class ContinuationTests(unittest.TestCase):
    def setUp(self):
        Path('artifacts').mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=Path.cwd() / 'artifacts')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.env = patch.dict(os.environ, {}, clear=True); self.env.start(); self.addCleanup(self.env.stop)

    def run_report(self, **kwargs):
        return run_online(query='insulin delivery', public_query=True, root=self.root,
                          sources=kwargs.pop('sources', [source()]), **kwargs)

    def test_reviewed_queries_dates_and_bounded_partial_paging(self):
        adapter = source()
        first, meta = adapter.search('insulin')
        adapter.search = Mock(side_effect=[(first, {**meta, 'next_cursor': 'next'}), SourceError('timeout')])
        opts = OnlineOptions(queries=('insulin pump',), pages=3, date_from='2020-01-01', date_to='2025-12-31')
        report = self.run_report(sources=[adapter], options=opts)
        self.assertEqual(len(report['documents']), 1)
        self.assertEqual(report['searches'][1]['page'], 2)
        self.assertEqual(report['searches'][1]['status'], 'failed')
        self.assertEqual(adapter.search.call_args.kwargs['date_from'], '2020-01-01')
        self.assertEqual(report['query_plan'][0]['original_question'], 'insulin delivery')
        self.assertEqual(report['query_plan'][0]['search_text'], 'insulin pump')
        for kw in ({'pages': 4}, {'page_size': 11}, {'queries': ('a',)*4}, {'date_from': '2025-02-30'}, {'date_from': '2025-01-01', 'date_to': '2024-01-01'}):
            with self.assertRaises(ValueError): OnlineOptions(**kw)

    def test_crossref_real_shape_and_date_request(self):
        transport = Mock()
        transport.get.return_value = json.dumps({'message': {'total-results': 99, 'items': [{
            'DOI': '10.1/example', 'title': ['Battery cooling'], 'abstract': '<jats:p>Thermal control.</jats:p>',
            'published': {'date-parts': [[2020, 3, 1]]}, 'author': [{'given': 'A', 'family': 'B'}]}]}}).encode()
        adapter = Crossref(transport)
        docs, meta = adapter.search('battery thermal management', limit=1, page=2, date_from='2020-01-01')
        self.assertEqual(docs[0].content_scope, 'abstract')
        self.assertEqual(docs[0].text, 'Thermal control.')
        self.assertIn('offset=1', transport.get.call_args.args[0])
        self.assertIn('from-pub-date', transport.get.call_args.args[0])
        self.assertEqual(meta['total_hits'], 99)

    def test_epo_credentials_gate_and_sections(self):
        transport = Mock()
        with self.assertRaisesRegex(SourceError, 'Not configured'): EPO(transport).search('battery')
        transport.request.assert_not_called()
        raw = b'''<world xmlns="http://www.epo.org/exchange" xmlns:ops="http://ops.epo.org"><ops:biblio-search total-result-count="1"><exchange-documents><exchange-document country="EP" doc-number="1000000" kind="A1"><bibliographic-data><invention-title>Battery cooling</invention-title><publication-reference><document-id><date>20200101</date></document-id></publication-reference></bibliographic-data><abstract><p>Battery thermal control.</p></abstract></exchange-document></exchange-documents></ops:biblio-search></world>'''
        with patch.dict(os.environ, {'EPO_CONSUMER_KEY': 'test-key', 'EPO_CONSUMER_SECRET': 'test-secret'}):
            transport.request.side_effect = [b'{"access_token":"fixture"}', raw,
                b'<root><claims><claim>Cooling a battery.</claim></claims></root>', SourceError('HTTP 404')]
            adapter = EPO(transport); docs, _ = adapter.search('battery')
            doc = adapter.fetch(docs[0])
            self.assertEqual(doc.source_id, 'EP.1000000.A1')
            self.assertEqual(doc.content_scope, 'patent_sections')
            self.assertIn('Cooling a battery.', doc.text)
            self.assertIn('description: HTTP 404', doc.notes)
            self.assertNotIn('test-secret', json.dumps(doc.record()))

    def test_library_reuse_without_source_calls_and_integrity(self):
        first = self.run_report()
        adapter = Mock()
        second = self.run_report(sources=[adapter], options=OnlineOptions(mode='library'))
        adapter.search.assert_not_called()
        self.assertEqual(second['documents'][0]['origin'], 'historical_library')
        self.assertEqual(second['searches'], [])
        self.assertEqual(load_report(first['run_id'], self.root), first)
        self.assertEqual(len(history(self.root)['runs']), 2)
        path = self.root / 'runs' / first['run_id'] / 'report.json'
        broken = json.loads(path.read_text()); broken['evidence'][0]['excerpt'] = 'invented'
        path.write_text(json.dumps(broken))
        with self.assertRaises(ValueError): load_report(first['run_id'], self.root)
        self.assertEqual(history(self.root)['unreadable'], 1)

    def test_embedding_failure_preserves_material_without_fallback(self):
        report = self.run_report(options=OnlineOptions(retriever='embedding'))
        self.assertTrue(report['documents'])
        self.assertEqual(report['evidence'], [])
        self.assertEqual(report['retrieval']['status'], 'failed')
        self.assertEqual(report['retrieval']['method'], 'embedding')
        self.assertIsNone(report['analysis'])

    def test_embedding_reuses_existing_ranker(self):
        client = Mock(model='test-embedding', expected_dimension=2, base_url='http://127.0.0.1:8002/v1')
        client.embed_many.side_effect = lambda texts: [[1., 0.] for text in texts]
        report = self.run_report(options=OnlineOptions(retriever='embedding'), embedding_client=client)
        self.assertEqual(report['retrieval']['status'], 'ok')
        self.assertEqual(report['evidence'][0]['retrieval_method'], 'embedding')
        self.assertIn('public paper and patent', client.embed_many.call_args.args[0][-1])

    def test_generation_identity_and_prompt_categories(self):
        with self.assertRaises(ValueError): GenerationClient('http://127.0.0.1:8003/v1', 'Qwen3-Embedding')
        client = GenerationClient('http://127.0.0.1:8003/v1', 'chat-model')
        analysis = {key: [{'text': 'Observation', 'citations': [{'id': 'E1', 'quote': 'Insulin'}]}] for key in ('findings', 'differences', 'limitations')}
        response = Mock(); response.read.return_value = json.dumps({'model': 'chat-model-v1', 'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(analysis)}}]}).encode()
        client.opener.open = Mock(); client.opener.open.return_value.__enter__ = Mock(return_value=response); client.opener.open.return_value.__exit__ = Mock(return_value=False)
        client.generate('public', [{'citation_id': 'E1', 'excerpt': 'Insulin delivery.'}])
        self.assertEqual(client.last_metadata['reported_model'], 'chat-model-v1')
        payload = json.loads(client.opener.open.call_args.args[0].data)
        self.assertIn('source-reported facts', payload['messages'][0]['content'])
        self.assertNotIn('tools', payload)

    def test_restart_recovery_and_conflicting_configuration(self):
        try:
            from fastapi.testclient import TestClient
            from patent_agent.web import create_app
        except ImportError:
            self.skipTest('Optional web dependencies absent')
        first = self.run_report()
        with TestClient(create_app(online_root=self.root)) as client:
            self.assertEqual(client.get('/api/research/' + first['run_id'] + '/report').json(), first)
            self.assertEqual(client.get('/api/research/' + first['run_id'] + '/status').json()['state'], 'complete')
        with TestClient(create_app(online_root=self.root)) as client:
            self.assertEqual(client.get('/api/online/history').json()['runs'][0]['id'], first['run_id'])
            self.assertIn('# Public research report', client.get('/api/research/' + first['run_id'] + '/report?format=markdown').text)
            key = str(uuid4()); folder = self.root / 'requests'; folder.mkdir(exist_ok=True)
            (folder / (key + '.json')).write_text('{}')
            self.assertEqual(client.get('/api/research/' + key + '/status').json()['state'], 'failed')
            self.assertEqual(client.post('/api/online', json={'query': 'different', 'public_query': True, 'request_id': key}).status_code, 409)

    def test_library_date_filter_is_not_silently_relaxed(self):
        self.run_report()
        report = self.run_report(options=OnlineOptions(mode='library', date_from='2021-01-01'))
        self.assertEqual(report['documents'], [])
        self.assertEqual(report['retrieval']['library_filter_excluded'], 1)

    def test_only_shell_navigation_accepts_cross_site(self):
        try:
            from fastapi.testclient import TestClient
            from patent_agent.web import create_app
        except ImportError:
            self.skipTest('Optional web dependencies absent')
        with TestClient(create_app(online_root=self.root)) as client:
            headers = {'sec-fetch-site': 'cross-site', 'sec-fetch-mode': 'navigate'}
            self.assertNotEqual(client.get('/', headers=headers).status_code, 403)
            self.assertEqual(client.get('/api/online/history', headers=headers).status_code, 403)
            self.assertEqual(client.post('/api/online', headers=headers, json={}).status_code, 403)

    def test_library_keeps_body_when_later_fetch_only_has_abstract(self):
        self.run_report(sources=[source(fulltext=True)])
        self.run_report(sources=[source()])
        documents, unreadable = library(self.root)
        self.assertEqual(unreadable, 0)
        self.assertEqual(len(documents), 1)
        self.assertEqual(documents[0]['content_scope'], 'body_text')
