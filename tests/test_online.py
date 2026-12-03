import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch, Mock
from uuid import uuid4

from patent_agent.generation import GenerationClient, GenerationError, validate_analysis
from patent_agent.online import pack_documents, run_online, select_evidence
from patent_agent.online_sources import BASE, EuropePMC, PublicTransport, SourceError


class Transport:
    def __init__(self, scope='MED', abstract='Insulin delivery with a pump.', fulltext=False):
        self.urls = []
        self.scope, self.abstract, self.fulltext = scope, abstract, fulltext

    def get(self, url):
        self.urls.append(url)
        if url.endswith('fullTextXML'):
            return b'<article><body><sec><p>Insulin delivery full body.</p></sec></body></article>'
        return json.dumps({'hitCount': 1, 'resultList': {'result': [{
            'source': self.scope, 'id': '123', 'title': 'Insulin pump', 'authorString': 'Author',
            'firstPublicationDate': '2020-01-01', 'abstractText': self.abstract,
            'isOpenAccess': 'Y' if self.fulltext else 'N', 'pmcid': 'PMC123'}]}}).encode()


def source(kind='paper', **kwargs):
    return EuropePMC(kind, Transport('MED' if kind == 'paper' else 'PAT', **kwargs))


class OnlineTests(unittest.TestCase):
    def setUp(self):
        (Path.cwd() / 'artifacts').mkdir(exist_ok=True)
        self.tmp = tempfile.TemporaryDirectory(dir=Path.cwd() / 'artifacts')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def run_report(self, **kwargs):
        with patch.dict('os.environ', {}, clear=True):
            return run_online(query='insulin delivery', public_query=True, root=self.root,
                              sources=kwargs.pop('sources', [source(), source('patent')]), **kwargs)

    def test_both_adapters_and_scope(self):
        for kind, code in [('paper', 'MED'), ('patent', 'PAT')]:
            adapter = source(kind)
            docs, status = adapter.search('insulin OR SRC:PAT', 2)
            self.assertEqual(docs[0].kind, kind)
            self.assertEqual(docs[0].content_scope, 'abstract')
            self.assertIn('SRC%3A' + code, adapter.transport.urls[0])
            self.assertIn('%22OR%22', adapter.transport.urls[0])
            self.assertEqual(status['status'], 'ok')

    def test_fulltext_and_metadata(self):
        adapter = source(fulltext=True)
        docs, _ = adapter.search('insulin')
        self.assertEqual(adapter.fetch(docs[0]).content_scope, 'body_text')
        adapter = source(abstract='')
        docs, _ = adapter.search('insulin')
        self.assertEqual(docs[0].content_scope, 'metadata')
        self.assertEqual(select_evidence('insulin', [docs[0].record()]), ([], 0))

    def test_fulltext_failure_retains_abstract(self):
        adapter = source(fulltext=True)
        docs, _ = adapter.search('insulin')
        adapter.transport.get = Mock(side_effect=SourceError('Source returned HTTP 404'))
        doc = adapter.fetch(docs[0])
        self.assertEqual(doc.content_scope, 'abstract')
        self.assertIn('404', doc.notes[-1])

    def test_dedupe_keeps_provenance(self):
        docs, _ = source().search('insulin')
        other = copy.deepcopy(docs[0]); other.source_id = '456'
        records, duplicates = pack_documents(docs + [other])
        self.assertEqual(len(records), 1)
        self.assertEqual(duplicates[0]['source_id'], '456')
        self.assertEqual(duplicates[0]['duplicate_of'], records[0]['document_id'])

    def test_persistence_spans_and_missing_model(self):
        stages = []
        report = self.run_report(progress=stages.append)
        self.assertEqual(stages, ['search', 'fetch', 'retrieval', 'generation', 'report'])
        self.assertEqual(report['generation']['status'], 'not_generated')
        self.assertIn('Not configured', report['generation']['message'])
        docs = {d['document_id']: d for d in report['documents']}
        for e in report['evidence']:
            self.assertEqual(docs[e['document_id']]['text'][e['source_start']:e['source_end']], e['excerpt'])
        saved = json.loads((self.root / 'runs' / report['run_id'] / 'report.json').read_text())
        self.assertEqual(saved, report)
        before = {p: p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.run_report()
        for p, content in before.items():
            self.assertEqual(p.read_bytes(), content)
        self.assertEqual(len(list((self.root / 'library').glob('*.json'))), 2)

    def test_partial_and_total_failure(self):
        broken = source('patent'); broken.search = Mock(side_effect=SourceError('Source timeout or connection unavailable'))
        report = self.run_report(sources=[source(), broken])
        self.assertEqual(len(report['documents']), 1)
        self.assertEqual(report['searches'][1]['status'], 'failed')
        self.assertIn('timeout', report['searches'][1]['error'])
        self.assertEqual(self.run_report(sources=[broken])['evidence'], [])

    def test_transport_timeout_and_limits(self):
        transport = PublicTransport()
        transport.opener.open = Mock(side_effect=TimeoutError())
        with patch('patent_agent.online_sources.time.sleep'):
            with self.assertRaisesRegex(SourceError, 'timeout'):
                transport.get(BASE + '/search')
        with self.assertRaises(SourceError):
            transport.get('https://unapproved.example/')
        with self.assertRaises(ValueError):
            source().search('insulin', 11)

    def test_generation_validation(self):
        evidence = [{'citation_id': 'E1', 'excerpt': 'Insulin delivery.'}]
        value = {k: [{'text': 'A technical observation.', 'citations': [{'id': 'E1', 'quote': 'Insulin'}]}] for k in ('findings', 'differences', 'limitations')}
        self.assertEqual(validate_analysis(value, evidence), value)
        for identifier, quote in [('E99', 'Insulin'), ('E1', 'Invented quote'), ('E1', '')]:
            bad = copy.deepcopy(value); bad['findings'][0]['citations'] = [{'id': identifier, 'quote': quote}]
            with self.assertRaises(GenerationError):
                validate_analysis(bad, evidence)
        value['findings'][0]['citations'] = []
        with self.assertRaises(GenerationError):
            validate_analysis(value, evidence)

    def test_feature_coverage_rejects_missing_features_and_invented_quotes(self):
        client = GenerationClient('http://127.0.0.1:8003/v1', 'test-chat')
        evidence = [{'citation_id': 'E1', 'excerpt': 'Pump clock adjustment.'}]
        valid = {'coverage': [
            {'feature_index': 0, 'status': 'related_evidence', 'text': 'Obtained abstract describes clock adjustment.',
             'citations': [{'id': 'E1', 'quote': 'clock adjustment'}]},
            {'feature_index': 1, 'status': 'insufficient_evidence', 'text': 'Cooling mechanism unknown.', 'citations': []}]}
        with patch.object(client, 'complete', return_value=valid):
            self.assertEqual(len(client.assess_features(['clock adjustment', 'cooling'], evidence)), 2)
        for mutation in ('missing', 'quote', 'duplicate', 'uncited'):
            bad = copy.deepcopy(valid)
            if mutation == 'missing':
                bad['coverage'].pop()
            elif mutation == 'quote':
                bad['coverage'][0]['citations'][0]['quote'] = 'fabricated cooling evidence'
            elif mutation == 'duplicate':
                bad['coverage'][1]['feature_index'] = 0
            else:
                bad['coverage'][0]['citations'] = []
            with patch.object(client, 'complete', return_value=bad), self.assertRaises(GenerationError):
                client.assess_features(['clock adjustment', 'cooling'], evidence)

    def test_generation_unavailable_and_invalid(self):
        generator = Mock(); generator.generate.side_effect = GenerationError('Local generation unavailable')
        report = self.run_report(generator=generator)
        self.assertTrue(report['evidence']); self.assertIsNone(report['analysis'])
        generator.generate.side_effect = None; generator.generate.return_value = {'bad': []}
        self.assertEqual(self.run_report(generator=generator)['generation']['status'], 'not_generated')

    def test_successful_synthesis_uses_only_saved_quotes(self):
        class Generator:
            def generate(self, query, evidence):
                return {key: [{"text": "Candidate technical observation.",
                               "citations": [{"id": evidence[0]["citation_id"],
                                              "quote": evidence[0]["excerpt"]}]}]
                        for key in ("findings", "differences", "limitations")}
        report = self.run_report(generator=Generator())
        self.assertEqual(report['generation']['status'], 'generated_citations_checked')
        self.assertIsNotNone(report['analysis'])

    def test_oversized_and_invalid_source_responses(self):
        transport = PublicTransport()
        response = Mock(); response.read.return_value = b'x' * 8_000_001
        transport.opener.open = Mock()
        transport.opener.open.return_value.__enter__ = Mock(return_value=response)
        transport.opener.open.return_value.__exit__ = Mock(return_value=False)
        with patch('patent_agent.online_sources.time.sleep'):
            with self.assertRaisesRegex(SourceError, '8 MB'):
                transport.get(BASE + '/search')
        adapter = source(); adapter.transport.get = Mock(return_value=b'{"error":"bad query"}')
        with self.assertRaisesRegex(SourceError, 'invalid search data'):
            adapter.search('insulin')

    def test_generation_client_boundary(self):
        with self.assertRaises(ValueError):
            GenerationClient('https://external.example/v1', 'model')
        client = GenerationClient('http://127.0.0.1:8003/v1', 'model')
        client.opener.open = Mock(side_effect=TimeoutError())
        with self.assertRaisesRegex(GenerationError, 'unavailable'):
            client.generate('insulin', [])
        self.assertNotIn('tools', json.loads(client.opener.open.call_args.args[0].data))

    def test_acknowledgement_before_search(self):
        adapter = source(); adapter.search = Mock()
        with self.assertRaises(ValueError):
            run_online(query='insulin', public_query=False, sources=[adapter])
        adapter.search.assert_not_called()

    @unittest.skipUnless(importlib.util.find_spec('fastapi') and importlib.util.find_spec('httpx'),
                         'Optional web dependencies are not installed')
    def test_web_online_and_idempotency(self):
        from fastapi.testclient import TestClient
        from patent_agent.web import create_app
        report = self.run_report()
        with patch('patent_agent.web.run_online', return_value=report) as online:
            with TestClient(create_app(online_root=self.root)) as client:
                payload = {'query': 'insulin delivery', 'public_query': True, 'request_id': str(uuid4())}
                self.assertEqual(client.post('/api/online', json={**payload, 'public_query': False}).status_code, 422)
                response = client.post('/api/online', json=payload)
                self.assertEqual(response.status_code, 202)
                self.assertEqual(client.post('/api/research', json=payload).status_code, 409)
                self.assertEqual(client.post('/api/online', json=payload).status_code, 202)
            online.assert_called_once()
