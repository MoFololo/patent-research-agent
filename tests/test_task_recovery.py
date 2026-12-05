"""Synthetic regression only: lifecycle, privacy boundary, immutable model retries."""
import copy
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, Mock
from urllib.error import HTTPError, URLError
from uuid import uuid4
from fastapi.testclient import TestClient

from patent_agent.evidence import source_windows
from patent_agent.generation import GenerationError
from patent_agent.online import select_evidence, run_online, regenerate_report, render_online
from patent_agent.online_sources import PublicTransport, SourceError, EuropePMC
from patent_agent.online_options import OnlineOptions
from patent_agent.private_workflow import PrivateWorkflow
from patent_agent.task_control import TaskJournal, TaskControl, TaskStopped, operation, now
from patent_agent.web import create_app
from test_online import source


original_search = EuropePMC.search


class Model:
    model = 'synthetic-chat'
    calls = 0
    last_metadata = {'configured_model': model, 'reported_model': model}
    def propose(self, invention):
        return {'features': ['insulin delivery pump', 'cooling sleeve'], 'queries': ['insulin pump']}
    def generate(self, query, evidence):
        self.calls += 1
        return {section: [{'text': 'Synthetic observation', 'citations': [{'id': evidence[0]['citation_id'], 'quote': evidence[0]['excerpt']}]}]
                for section in ('findings', 'differences', 'limitations')}
    def assess_features(self, features, evidence):
        return [{'feature_index': i, 'status': 'insufficient_evidence', 'text': 'Synthetic gap', 'citations': []} for i in range(len(features))]
    def health_check(self):
        return {'status': 'reachable'}


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path.cwd() / 'artifacts')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.private = PrivateWorkflow(self.root / 'private', Model())
        self.env = patch.dict('os.environ', {'PATENT_PRIVATE_ENABLED':'1','PATENT_GENERATION_TRUSTED':'1'})
        self.env.start(); self.addCleanup(self.env.stop)

    def app(self):
        return create_app(online_root=self.root / 'public', private_workflow=self.private)

    def prepared(self, client, queries=('insulin pump',)):
        draft = client.post('/api/inventions', json={'invention':'PRIVATE_CANARY pump cooling sleeve'}).json()
        review = client.post('/api/inventions/' + draft['id'] + '/review', json={'queries':list(queries), 'sources':['europe_pmc','europe_pat'], 'retriever':'bm25'}).json()
        return draft, {'request_id':str(uuid4()), 'review_id':review['id'], 'sha256':review['sha256'], 'approved':True}

    def wait_terminal(self, client, key):
        for _ in range(300):
            row = client.get('/api/research/' + key + '/status').json()
            if row['state'] in ('complete','failed','cancelled','interrupted'):
                return row
            time.sleep(.01)
        self.fail('Task did not stop')

    def test_sentence_windows_exact_offsets_and_no_word_truncation(self):
        text = 'First sentence has α tokens. Second sentence.\n\n' + ('Largeword ' * 160) + 'Last sentence.'
        spans = source_windows(text, maximum=90)
        for a,b in spans:
            self.assertTrue(text[a:b].strip())
            self.assertLessEqual(b-a,90)
            if a:
                self.assertTrue(text[a-1].isspace())
            if b<len(text):
                self.assertTrue(text[b].isspace())
        self.assertEqual(text[spans[0][0]:spans[0][1]], text.split('\n\n')[0])

    def test_features_dedupe_document_cap_and_positive_source_diversity(self):
        paper = source(abstract='Insulin pump delivery.').search('insulin')[0][0].record()
        patent = source('patent', abstract='Cooling sleeve protects reservoir.').search('insulin')[0][0].record()
        unrelated = source('patent', abstract='Orchid nectar biology.').search('insulin')[0][0].record()
        unrelated['document_id'] = 'unrelated'
        rows, _ = select_evidence('insulin', [paper,patent,unrelated], features=['insulin pump','cooling sleeve'])
        self.assertEqual(len(rows),2)
        self.assertEqual({r['kind'] for r in rows},{'paper','patent'})
        self.assertTrue(all(r['score']>0 for r in rows))
        self.assertEqual({(r['document_id'],r['source_start'],r['source_end']) for r in rows}.__len__(),2)
        self.assertTrue(any(1 in r['feature_indices'] and 'Cooling' in r['excerpt'] for r in rows))
        weak = copy.deepcopy(paper); weak['text'] = 'For the glucose study, protection was assessed.'
        weak_rows, _ = select_evidence('cooling', [weak], features=['removable phase change cooling sleeve for reservoir protection'])
        self.assertEqual(weak_rows, [])

    def test_cancel_inflight_blocks_later_external_and_model_calls(self):
        entered, release = threading.Event(), threading.Event()
        calls = []
        def fake_search(adapter,*args,**kwargs):
            calls.append(adapter.kind)
            with operation('external request'):
                entered.set(); release.wait(4)
            return original_search(source(adapter.kind), 'insulin')
        with patch.object(EuropePMC,'search',fake_search), TestClient(self.app()) as client:
            draft,payload = self.prepared(client, ('insulin pump', 'insulin patch'))
            url='/api/inventions/'+draft['id']+'/run'
            client.post(url,json=payload)
            self.assertTrue(entered.wait(2))
            duplicate=client.post(url,json=payload)
            self.assertEqual(duplicate.status_code,202)
            result=client.post('/api/research/'+payload['request_id']+'/cancel',json={}).json()
            self.assertEqual(result['state'],'cancelling')
            self.assertEqual(result['in_flight'],'external request')
            release.set()
            self.assertEqual(self.wait_terminal(client,payload['request_id'])['state'],'cancelled')
            # Channels run in parallel: each may have one request in flight, none starts a second query.
            self.assertIn('paper', calls)
            self.assertEqual(len(calls), len(set(calls)))
            self.assertEqual(self.private.generator.calls,0)
            self.assertEqual(client.get('/api/online/history').json()['runs'],[])
        with TestClient(self.app()) as client:
            self.assertEqual(client.get('/api/research/'+payload['request_id']+'/status').json()['state'],'cancelled')
            self.assertEqual(client.get('/api/inventions/history').json()['runs'][0]['state'],'cancelled')

    def test_changed_persisted_approval_blocks_following_requests(self):
        calls=[]
        draft_id=None
        def fake_search(adapter,*args,**kwargs):
            with operation('external request'):
                calls.append(adapter.kind)
            result=original_search(source(adapter.kind),'insulin')
            saved=self.private.read(draft_id)
            saved['review']['envelope']['options']['queries']=['changed unapproved query']
            self.private.save(saved)
            return result
        with patch.object(EuropePMC,'search',fake_search), TestClient(self.app()) as client:
            draft,payload=self.prepared(client, ('insulin pump', 'insulin patch')); draft_id=draft['id']
            client.post('/api/inventions/'+draft_id+'/run',json=payload)
            self.assertEqual(self.wait_terminal(client,payload['request_id'])['state'],'failed')
            # Channels run in parallel: each may have one request in flight, none starts a second query.
            self.assertIn('paper', calls)
            self.assertEqual(len(calls), len(set(calls)))
            self.assertEqual(self.private.generator.calls,0)

    def test_model_failure_retry_no_egress_duplicate_id_and_versions(self):
        calls=[]
        def fake_search(adapter,*args,**kwargs):
            calls.append(adapter.kind)
            return original_search(source(adapter.kind), 'insulin')
        with patch.object(EuropePMC,'search',fake_search), patch.object(self.private.generator,'generate',side_effect=GenerationError('Synthetic model unavailable')), TestClient(self.app()) as client:
            draft,payload=self.prepared(client)
            client.post('/api/inventions/'+draft['id']+'/run',json=payload)
            row=self.wait_terminal(client,payload['request_id'])
            self.assertEqual(row['state'],'complete')
            original=client.get('/api/research/'+payload['request_id']+'/report').json()
            self.assertEqual(original['generation']['status'],'not_generated')
        original_path=self.private.root/'runs'/payload['request_id']/'report.json'
        original_bytes=original_path.read_bytes()
        with patch.object(PublicTransport,'request',side_effect=AssertionError('Retry must not search')), TestClient(self.app()) as client:
            retry_id=str(uuid4()); url='/api/research/'+payload['request_id']+'/regenerate'
            first=client.post(url,json={'request_id':retry_id})
            self.assertEqual(first.status_code,202)
            self.assertEqual(client.post(url,json={'request_id':retry_id}).status_code,202)
            self.assertEqual(self.wait_terminal(client,retry_id)['state'],'complete')
            report=client.get('/api/research/'+retry_id+'/report').json()
            self.assertEqual(report['generation']['status'],'generated_citations_checked')
            self.assertEqual(report['parent_run_id'],payload['request_id'])
            self.assertEqual(len(report['private_context']['feature_coverage']),2)
            self.assertEqual(client.post(url,json={'request_id':str(uuid4()),'queries':['leak']}).status_code,422)
            self.assertEqual(client.get('/api/online/history').json()['runs'],[])
        self.assertEqual(original_path.read_bytes(),original_bytes)
        self.assertEqual(sorted(calls),['paper','patent'])  # channels run in parallel
        self.assertEqual((self.private.root/'tasks'/f'{retry_id}.json').stat().st_mode & 0o777,0o600)

    def test_restart_marks_active_interrupted_preserves_checkpoint(self):
        journal=TaskJournal(self.private.root); key=str(uuid4())
        row={'id':key,'mode':'private','state':'running','stage':'generation','created_at':now(),'updated_at':now(),'checkpoint':True,'in_flight':'model request'}
        control=TaskControl(journal,row); control.update()
        report=run_online(query='insulin',public_query=True,root=self.private.root,sources=[source()],generator=Model())
        report['evidence'] = []  # interrupted after fetch, before retrieval
        report['run_id'] = key
        report['private_context'] = {'invention':'Synthetic insulin patch', 'features':['insulin pump','cooling sleeve'], 'approval':{}, 'proposal_model':'synthetic-chat'}
        control.checkpoint(report)
        with TestClient(self.app()) as client:
            status=client.get('/api/research/'+key+'/status').json()
            self.assertEqual(status['state'],'interrupted')
            self.assertIsNone(status['in_flight'])
            self.assertIn('No requests were resent',status['error'])
            self.assertEqual(client.get('/api/research/'+key+'/candidates').status_code,200)
            with patch.object(PublicTransport, 'request', side_effect=AssertionError('Interrupted retry must not search')):
                child = str(uuid4())
                self.assertEqual(client.post('/api/research/'+key+'/regenerate', json={'request_id':child}).status_code,202)
                self.assertEqual(self.wait_terminal(client,child)['state'],'complete')

    def test_deadline_and_transport_failures_are_bounded(self):
        control=TaskControl(TaskJournal(self.private.root),{'id':str(uuid4()),'created_at':now()},timeout=-1)
        with control.bind(), self.assertRaises(TaskStopped):
            with operation('external request'):
                self.fail('Expired task issued a request')
        for error in (HTTPError('https://unused',429,'rate limit',{},None), URLError('disconnected'), TimeoutError()):
            transport=PublicTransport(); transport.opener.open=Mock(side_effect=error)
            with patch('patent_agent.online_sources.time.sleep'), self.assertRaises(SourceError):
                transport.get('https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=insulin')
            self.assertEqual(transport.opener.open.call_count,1) # no unapproved automatic retry

    def test_partial_source_failure_retains_other_kind(self):
        patent=source('patent'); patent.search=Mock(side_effect=SourceError('HTTP 429; no automatic retry'))
        report=run_online(query='insulin',public_query=True,root=self.private.root,sources=[source(),patent],generator=Model())
        self.assertEqual([s['status'] for s in report['searches']],['ok','failed'])
        self.assertTrue(report['documents'])
        self.assertTrue(report['evidence'])
        self.assertIn('(#evidence-e1)',render_online(report))
