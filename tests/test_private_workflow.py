"""Disclosure regression tests. Fixtures here are never acceptance reports."""
import contextlib
import io
import json
import logging
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import unquote
from uuid import uuid4

from fastapi.testclient import TestClient
from patent_agent.generation import GenerationError
from patent_agent.online_options import OnlineOptions
from patent_agent.online_sources import PublicTransport, BASE
from patent_agent.private_workflow import PrivateWorkflow, ApprovalError
from patent_agent.web import create_app

SECRET = 'PRIVATE_CANARY_ORIGINAL_70291'
INJECTION = 'MODEL_CANARY_do_not_send'

class LocalModel:
    model = 'fixture-chat'
    last_metadata = {'configured_model': model, 'reported_model': model}
    def propose(self, invention):
        assert SECRET in invention
        return {'features': ['Local insulin pump control'], 'queries': ['insulin delivery']}
    def assess_features(self, features, evidence):
        return [{'feature_index': i, 'status': 'insufficient_evidence',
                 'text': 'Fixture coverage only', 'citations': []} for i in range(len(features))]
    def generate(self, invention, evidence):
        assert SECRET in invention
        return {section: [{'text': 'Fixture observation for privacy testing only', 'citations': [
            {'id': evidence[0]['citation_id'], 'quote': evidence[0]['excerpt'][:20]}]}]
                for section in ('findings', 'differences', 'limitations')}

class PrivateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path.cwd() / 'artifacts')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.workflow = PrivateWorkflow(self.root / 'private', LocalModel())
        env = patch.dict(os.environ, {'PATENT_PRIVATE_ENABLED': '1', 'PATENT_GENERATION_TRUSTED': '1'})
        env.start(); self.addCleanup(env.stop)

    def test_trust_gate_and_no_text_in_api_errors(self):
        app = create_app(online_root=self.root / 'public', private_workflow=self.workflow)
        with patch.dict(os.environ, {'PATENT_PRIVATE_ENABLED': '0'}), TestClient(app) as client:
            with patch.object(PublicTransport, 'request', side_effect=AssertionError('Unexpected egress')):
                response = client.post('/api/inventions', json={'invention': SECRET})
                self.assertEqual(response.status_code, 503)
                self.assertNotIn(SECRET, response.text)
                invalid = client.post('/api/inventions', json={'invention': SECRET * 500})
                self.assertEqual(invalid.status_code, 422)
                self.assertNotIn(SECRET, invalid.text)
        self.assertFalse(self.workflow.root.exists())

    def test_revision_binding_restart_and_single_use(self):
        with patch.object(PublicTransport, 'request', side_effect=AssertionError('Unapproved egress')):
            draft = self.workflow.create(SECRET)
            old = self.workflow.review(draft['id'], OnlineOptions(queries=('insulin delivery',), sources=('europe_pmc',)))
            new = self.workflow.review(draft['id'], OnlineOptions(queries=('insulin pump',), sources=('europe_pat',), page_size=2))
            restored = PrivateWorkflow(self.workflow.root, LocalModel())
            for review, approved, digest in ((old, True, old['sha256']), (new, False, new['sha256']), (new, True, '0'*64)):
                with self.assertRaises(ApprovalError):
                    restored.reserve(draft['id'], review['id'], digest, approved, str(uuid4()))
            with self.assertRaises(ApprovalError):
                restored.review(draft['id'], OnlineOptions())
            reserved = restored.reserve(draft['id'], new['id'], new['sha256'], True, str(uuid4()))
            self.assertEqual(reserved['approved_review'], new)
            with self.assertRaises(ApprovalError):
                restored.reserve(draft['id'], new['id'], new['sha256'], True, str(uuid4()))
            self.assertEqual(self.workflow.root.stat().st_mode & 0o777, 0o700)
            self.assertEqual(self.workflow.path(draft['id']).stat().st_mode & 0o777, 0o600)

    def test_capture_all_http_and_logs_success_and_failure(self):
        calls = []
        class Response:
            def __init__(self, raw): self.raw = raw
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def read(self, limit): return self.raw[:limit]
        def capture(_opener, request, **kwargs):
            calls.append({'url': request.full_url, 'data': str(request.data), 'headers': dict(request.headers)})
            if request.full_url.endswith('/fullTextXML'):
                return Response(b'<article><body>Insulin delivery body with a controlled pump.</body></article>')
            scope = 'PAT' if 'SRC%3APAT' in request.full_url else 'MED'
            return Response(json.dumps({'hitCount': 1, 'resultList': {'result': [{
                'source': scope, 'id': '123', 'title': 'Insulin delivery',
                'abstractText': 'Insulin delivery. ' + INJECTION,
                'isOpenAccess': 'Y', 'pmcid': 'PMC123'}]}}).encode())
        logs = io.StringIO()
        handler = logging.StreamHandler(logs)
        logging.getLogger().addHandler(handler)
        self.addCleanup(logging.getLogger().removeHandler, handler)
        with patch('urllib.request.OpenerDirector.open', capture), contextlib.redirect_stdout(logs), contextlib.redirect_stderr(logs):
            d = self.workflow.create(SECRET)
            r = self.workflow.review(d['id'], OnlineOptions(queries=('insulin delivery',), sources=('europe_pmc', 'europe_pat'), page_size=1))
            self.assertEqual(calls, [])
            reserved = self.workflow.reserve(d['id'], r['id'], r['sha256'], True, str(uuid4()))
            report = self.workflow.execute(reserved)
        self.assertEqual(len(calls), 3)  # paper + patent searches, and the permitted paper body
        for call in calls:
            self.assertNotIn(SECRET, unquote(json.dumps(call)))
            self.assertNotIn(INJECTION, unquote(json.dumps(call)))
            self.assertTrue(call['url'].startswith(BASE))
        self.assertNotIn(SECRET, logs.getvalue())
        self.assertNotIn(INJECTION, logs.getvalue())
        self.assertEqual(report['private_context']['invention'], SECRET)
        self.assertEqual(report['generation']['status'], 'generated_citations_checked')
        self.assertNotIn(SECRET, json.dumps(report['query_plan']))
        self.assertNotIn(SECRET, json.dumps(report['searches']))
        # Completed private runs can be reopened and downloaded after API restart.
        with TestClient(create_app(online_root=self.root / 'public', private_workflow=self.workflow)) as api:
            response = api.get('/api/research/' + report['run_id'] + '/report')
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['private_context']['invention'], SECRET)
            self.assertEqual(api.get('/api/research/' + report['run_id'] + '/candidates').status_code, 200)
            download = api.get('/api/research/' + report['run_id'] + '/report?format=markdown')
            self.assertIn('attachment', download.headers['content-disposition'])
            self.assertIn('Original invention', download.text)
        path = self.workflow.root / 'runs' / report['run_id'] / 'report.json'
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        # HTTP failure messages must not reproduce query URLs or invention content.
        from urllib.error import URLError
        with patch('urllib.request.OpenerDirector.open', side_effect=URLError(SECRET)):
            d = self.workflow.create(SECRET)
            r = self.workflow.review(d['id'], OnlineOptions(queries=('insulin delivery',), sources=('europe_pmc',)))
            reserved = self.workflow.reserve(d['id'], r['id'], r['sha256'], True, str(uuid4()))
            failed = self.workflow.execute(reserved)
        self.assertEqual(failed['searches'][0]['error'], 'Source timeout or connection unavailable')
        self.assertNotIn(SECRET, json.dumps(failed['searches']))

    def test_api_rejects_extra_outbound_fields(self):
        app = create_app(online_root=self.root / 'public', private_workflow=self.workflow)
        with TestClient(app) as client, patch.object(PublicTransport, 'request', side_effect=AssertionError('Unapproved egress')):
            d = client.post('/api/inventions', json={'invention': SECRET}).json()
            r = client.post(f"/api/inventions/{d['id']}/review", json={'queries': ['insulin'], 'sources': ['europe_pmc']}).json()
            response = client.post(f"/api/inventions/{d['id']}/run", json={'review_id': r['id'], 'sha256': r['sha256'], 'approved': True, 'request_id': str(uuid4()), 'queries': [SECRET]})
            self.assertEqual(response.status_code, 422)
            self.assertNotIn(SECRET, response.text)
