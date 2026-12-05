"""Local invention workflow. Only immutable, explicitly approved plans reach search.

The private root must reside on a trusted local disk. Permissions do not provide
file encryption or protection from the account owner, backup agents or malware.
"""
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
from threading import RLock
from uuid import UUID, uuid4

from patent_agent.generation import GenerationClient, GenerationError
from patent_agent.online import run_online, regenerate_report
from patent_agent.task_control import current
from patent_agent.online_options import OnlineOptions
from patent_agent.originals import FALLBACK_HOSTS
from patent_agent.web_search import ENDPOINT, INSTRUCTIONS, search_model


def support_check(client, analysis, coverage, evidence):
    """Optional second reading of every citation; its failure never discards the report."""
    if not hasattr(client, 'check_support'):
        return {'status': 'not_run', 'message': 'This model client has no support check.'}
    try:
        return client.check_support(analysis, coverage, evidence)
    except GenerationError as exc:
        return {'status': 'unavailable', 'message': str(exc)}


class ApprovalError(ValueError):
    pass


def private_root():
    return Path.cwd() / 'artifacts' / 'private'


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


class PrivateWorkflow:
    def __init__(self, root=None, generator=None, embedder=None):
        self.root = root or private_root()
        self.generator = generator
        self.embedder = embedder
        self.lock = RLock()

    def client(self):
        if os.getenv('PATENT_PRIVATE_ENABLED') != '1' or os.getenv('PATENT_GENERATION_TRUSTED') != '1':
            raise GenerationError('Approve local private storage and trusted remote generation first; see docs/local_prototype.md')
        return self.generator or GenerationClient.configured()

    def path(self, key):
        return self.root / 'drafts' / (str(UUID(str(key))) + '.json')

    def read(self, key):
        return json.loads(self.path(key).read_text())

    def save(self, draft):
        directory = self.root / 'drafts'
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.root, 0o700)
        os.chmod(directory, 0o700)
        target = self.path(draft['id'])
        temp = directory / (str(uuid4()) + '.tmp')
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(fd, 'w') as file:
                file.write(canonical(draft))
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)

    def create(self, invention):
        client = self.client()  # fail closed before saving or sending any text
        proposal = client.propose(invention)
        draft = {'id': str(uuid4()), 'invention': invention, **proposal,
                 'model': getattr(client, 'model', 'configured'), 'review': None}
        with self.lock:
            self.save(draft)
        return {k: draft.get(k, []) for k in ('id', 'features', 'questions', 'queries', 'model')}

    def review(self, key, options):
        # No empty-query fallback to the original invention is possible.
        if not options.queries:
            raise ApprovalError('Explicit queries required')
        if 'openai_web' in options.sources and options.mode == 'online':
            options = replace(options, web_model=search_model())  # pinned by the approval digest
        options.plan('approved search')
        with self.lock:
            draft = self.read(key)
            if draft.get('run_id'):
                raise ApprovalError('This draft has already started; create a new draft')
            envelope = {'draft_id': draft['id'], 'purpose': 'search and fetch public evidence',
                        'options': options.record(),
                        'recipients': {'europe_pmc': 'https://www.ebi.ac.uk/europepmc/webservices/rest/',
                                       'europe_pat': 'https://www.ebi.ac.uk/europepmc/webservices/rest/',
                                       'crossref': 'https://api.crossref.org/works',
                                       'epo': 'https://ops.epo.org/3.2/',
                                       'openai_web': ENDPOINT}}
            envelope['recipients'] = {k: envelope['recipients'][k] for k in options.sources} if options.mode == 'online' else {}
            if options.web_model:
                envelope['web_search'] = {'model': options.web_model, 'fixed_instructions': INSTRUCTIONS,
                                          'note': 'OpenAI searches the web based on the approved queries and may rephrase them.'}
            if options.fetch_originals and options.mode == 'online':
                envelope['document_downloads'] = 'Public HTTPS hosts of returned results; only the document URL is requested.'
            if options.fallback_lookups and options.fetch_originals and options.mode == 'online':
                envelope['fallback_lookups'] = FALLBACK_HOSTS
            review = {'id': str(uuid4()), 'sha256': hashlib.sha256(canonical(envelope).encode()).hexdigest(), 'envelope': envelope}
            draft['review'] = review  # new revision always invalidates previous approval
            self.save(draft)
            return review

    def reserve(self, key, review_id, digest, approved, run_id):
        self.client()
        with self.lock:
            draft = self.read(key)
            review = draft.get('review')
            if approved is not True or not review or review['id'] != review_id or review['sha256'] != digest or hashlib.sha256(canonical(review['envelope']).encode()).hexdigest() != digest:
                raise ApprovalError('Review changed or approval missing; review and approve again')
            if draft.get('run_id'):
                raise ApprovalError('Already submitted; reopen the existing run; no automatic resend')
            draft['run_id'] = str(UUID(str(run_id)))
            draft['approved_review'] = review
            self.save(draft)
            return draft

    def execute(self, draft, progress=lambda stage: None):
        # Reload the approved immutable plan immediately before any source call.
        # Callers cannot substitute a modified in-memory payload after approval.
        with self.lock:
            saved = self.read(draft['id'])
            review = saved.get('approved_review')
            if saved.get('run_id') != draft.get('run_id') or not review or review != saved.get('review') or hashlib.sha256(canonical(review['envelope']).encode()).hexdigest() != review['sha256']:
                raise ApprovalError('Approved plan unavailable or changed')
            draft = saved
        if current():
            def approval_guard():
                latest = self.read(draft['id'])
                if latest.get('approved_review') != draft['approved_review'] or latest.get('review') != draft['approved_review']:
                    raise ApprovalError('Approved disclosure changed; no further requests allowed')
            current().guard = approval_guard
        client = self.client()
        options = OnlineOptions(**draft['approved_review']['envelope']['options'])
        invention = draft['invention']
        context = {'invention': invention, 'features': draft['features'],
                   'questions': draft.get('questions', []), 'approval': draft['approved_review'], 'proposal_model': draft['model']}
        class OriginalContext:
            def generate(self, _query, evidence):
                analysis = client.generate(invention, evidence)
                context['feature_coverage'] = client.assess_features(draft['features'], evidence)
                context['support_check'] = support_check(client, analysis, context['feature_coverage'], evidence)
                return analysis
            @property
            def last_metadata(self):
                return client.last_metadata
        # Public source adapters receive only approved queries, never the invention.
        # All generated reports (including partial failure evidence) remain private.
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.root, 0o700)
        report = run_online(query='; '.join(options.queries), public_query=True,
                            root=self.root, options=options, generator=OriginalContext(),
                            progress=progress, run_id=draft['run_id'],
                            local_retrieval_query=invention, embedding_client=self.embedder,
                            private_context=context)
        return report

    def regenerate(self, saved, run_id, progress):
        import copy
        context = copy.deepcopy(saved['private_context'])
        context.pop('feature_coverage', None)
        context.pop('support_check', None)
        client = self.client()
        class OriginalContext:
            def generate(self, _query, evidence):
                result = client.generate(context['invention'], evidence)
                context['feature_coverage'] = client.assess_features(context['features'], evidence)
                context['support_check'] = support_check(client, result, context['feature_coverage'], evidence)
                return result
            @property
            def last_metadata(self):
                return client.last_metadata
        report = copy.deepcopy(saved)
        report['private_context'] = context
        return regenerate_report(report, root=self.root, run_id=run_id,
                                 generator=OriginalContext(), progress=progress, private_context=context,
                                 embedding_client=self.embedder)
