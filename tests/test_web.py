"""Web adapter acceptance against the real corpus; no frozen artifact writes."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import threading
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
try:
    from fastapi.testclient import TestClient
    from patent_agent.web import create_app
except ImportError:
    TestClient = None
from patent_agent.documents import load_public_documents
from patent_agent.research import run_research

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data/public_patents_v2/pilot'


@unittest.skipUnless(TestClient, 'Install .[web] for web integration tests')
class WebTest(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(create_app(DATA))
        self.client.__enter__()
        self.addCleanup(lambda: self.client.__exit__(None, None, None))

    def payload(self, **changes):
        return {'query': 'battery thermal management during charging', 'public_query': True,
                'request_id': str(uuid4()), **changes}

    def wait(self, job_id):
        for _ in range(200):
            response = self.client.get(f'/api/research/{job_id}/status')
            self.assertEqual(response.status_code, 200)
            if response.json()['state'] in ('complete', 'failed'):
                return response.json()
            time.sleep(.01)
        self.fail('Job did not finish')

    def test_real_pipeline_no_network_traceability_and_exports(self):
        with patch('socket.socket.connect', side_effect=AssertionError('No network')):
            health = self.client.get('/api/health').json()
            self.assertEqual(health['document_count'], 60)
            payload = self.payload()
            response = self.client.post('/api/research', json=payload)
            self.assertEqual(response.status_code, 202)
            job_id = response.json()['id']
            result = self.wait(job_id)
            self.assertEqual(result['state'], 'complete')
            self.assertEqual(result['candidate_count'], 20)
            self.assertEqual(result['passage_count'], 5)
            report = self.client.get(f'/api/research/{job_id}/report').json()
            self.assertEqual(report, run_research(query=payload['query'], data_dir=DATA))
            docs = {d.patent_id: d for d in load_public_documents(DATA)}
            for passage in report['candidate_passages']:
                self.assertEqual(passage['excerpt'], docs[passage['patent_id']].sections[passage['section']][passage['source_start']:passage['source_end']])
            md = self.client.get(f'/api/research/{job_id}/report?format=markdown')
            self.assertIn('Public Patent Candidate Research Report', md.text)
            self.assertIn('attachment;', md.headers['content-disposition'])
            self.assertEqual(md.headers['cache-control'], 'no-store')
            self.assertEqual(self.client.get(f'/api/research/{job_id}/candidates').json()['candidate_passages'], report['candidate_passages'])

    def test_validation_does_not_echo_input(self):
        for changes in ({'query': ' '}, {'query': 'x' * 4001}, {'public_query': False}, {'public_query': 1}, {'request_id': 'PRIVATE_PAYLOAD'}, {'retriever': 'embedding'}):
            response = self.client.post('/api/research', json=self.payload(**changes))
            self.assertEqual(response.status_code, 422)
            self.assertNotIn('PRIVATE_PAYLOAD', response.text)
        self.assertEqual(self.client.post('/api/research', content='x' * 20001, headers={'content-type': 'application/json'}).status_code, 413)
        self.assertEqual(self.client.post('/api/research', data={'query': 'private'}).status_code, 415)

    def test_origin_and_host_boundaries(self):
        self.assertEqual(self.client.post('/api/research', json=self.payload(), headers={'Origin': 'https://external.example'}).status_code, 403)
        self.assertEqual(self.client.get('/api/health', headers={'Host': 'external.example'}).status_code, 400)
        self.assertEqual(self.client.get('/api/health', headers={'Sec-Fetch-Site': 'cross-site'}).status_code, 403)

    def test_duplicate_requests_execute_once_and_conflict(self):
        with patch('patent_agent.web.run_research', wraps=run_research) as run:
            payload = self.payload()
            with ThreadPoolExecutor(max_workers=4) as pool:
                responses = list(pool.map(lambda _: self.client.post('/api/research', json=payload), range(4)))
            self.assertTrue(all(r.status_code == 202 for r in responses))
            self.wait(payload['request_id'])
            self.assertEqual(run.call_count, 1)
            self.assertEqual(self.client.post('/api/research', json={**payload, 'query': 'different'}).status_code, 409)

    def test_running_report_unavailable_queue_bound_and_failure_sanitized(self):
        entered, release = threading.Event(), threading.Event()
        def blocked(**kwargs):
            entered.set()
            release.wait(5)
            raise RuntimeError('PRIVATE_PAYLOAD /home/private')
        with patch('patent_agent.web.run_research', side_effect=blocked):
            try:
                payload = self.payload()
                self.client.post('/api/research', json=payload)
                self.assertTrue(entered.wait(2))
                self.assertEqual(self.client.get(f"/api/research/{payload['request_id']}/report").status_code, 409)
                for _ in range(3):
                    self.assertEqual(self.client.post('/api/research', json=self.payload()).status_code, 202)
                self.assertEqual(self.client.post('/api/research', json=self.payload()).status_code, 503)
            finally:
                release.set()
            status = self.wait(payload['request_id'])
            self.assertEqual(status['state'], 'failed')
            self.assertNotIn('PRIVATE_PAYLOAD', status['error'])

    def test_missing_run_and_dataset_errors(self):
        self.assertEqual(self.client.get(f'/api/research/{uuid4()}/status').status_code, 404)
        with TestClient(create_app(ROOT / 'nonexistent-dataset')) as client:
            self.assertEqual(client.get('/api/health').status_code, 503)
            result = client.post('/api/research', json=self.payload()).json()
            for _ in range(100):
                status = client.get(f"/api/research/{result['id']}/status").json()
                if status['state'] == 'failed':
                    break
                time.sleep(.01)
            self.assertEqual(status['state'], 'failed')
            self.assertIn('corpus', status['error'])
            self.assertNotIn(str(ROOT), status['error'])


if __name__ == '__main__':
    unittest.main()
