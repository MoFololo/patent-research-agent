"""Real model + real sources acceptance run; no fixtures or fallback analysis.

Explicitly approves the fixed public queries below for this fictional invention.
Does not print raw invention text, HTTP URLs, model prompts or credentials.
"""
import argparse
import hashlib
import json
import logging
from pathlib import Path
from uuid import uuid4
from urllib.parse import unquote
from urllib.request import OpenerDirector

from patent_agent.private_workflow import PrivateWorkflow
from patent_agent.online_options import OnlineOptions
from patent_agent.generation import validate_analysis

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--approve-demo-disclosure', action='store_true', required=True,
                    help='Approve insulin delivery / insulin pump queries to Europe PMC papers and patents, 3 results each, including available body fetches')
parser.add_argument('--library', action='store_true',
                    help='Reuse real source snapshots already acquired into artifacts/private/library; no external calls')
args = parser.parse_args()
canary = 'FICTIONAL_LOCAL_CANARY_81e29c'
invention = ('A fictional insulin delivery patch uses a glucose sensor and a local controller '
             'to suspend an insulin pump when glucose falls below a threshold. '
             'The pump also adjusts scheduled basal delivery times after the user confirms a local time-zone change read from an external clock. '
             'A removable phase-change cooling sleeve protects its reservoir. '
             'Internal project label: ' + canary + '. This description is fictional.')
workflow = PrivateWorkflow()
network = []
real_open = OpenerDirector.open

def capture(opener, request, *a, **kw):
    url = request.full_url if hasattr(request, 'full_url') else str(request)
    body = getattr(request, 'data', None) or b''
    # Model context may go only through the explicitly configured trusted tunnel.
    from urllib.parse import urlsplit
    trusted = urlsplit(url).hostname in ('127.0.0.1', 'localhost', '::1')
    if not trusted:
        encoded = unquote(url) + body.decode(errors='replace') + str(getattr(request, 'headers', {}))
        assert canary not in encoded and invention not in encoded, 'Unapproved original egress'
        assert reserved, 'External request before approval'
        assert url.startswith('https://www.ebi.ac.uk/europepmc/webservices/rest/'), 'Unexpected recipient'
        if '/search?' in url:
            from urllib.parse import parse_qs, urlsplit
            params = parse_qs(urlsplit(url).query)
            allowed = {f'("insulin" AND "{word}") AND SRC:{scope}'
                       for word in ('delivery', 'pump') for scope in ('MED', 'PAT')}
            assert params.get('query', [''])[0] in allowed, 'Unapproved query parameters'
            assert params.get('pageSize') == ['3']
        network.append({'operation': 'fetch' if url.endswith('fullTextXML') else 'search',
                        'sha256': hashlib.sha256(encoded.encode()).hexdigest()})
    return real_open(opener, request, *a, **kw)

reserved = None
OpenerDirector.open = capture
try:
    d = workflow.create(invention)
    assert not network
    opts = OnlineOptions(queries=('insulin delivery', 'insulin pump'), sources=('europe_pmc', 'europe_pat'), page_size=3, mode='library' if args.library else 'online')
    review = workflow.review(d['id'], opts)
    assert not network
    reserved = workflow.reserve(d['id'], review['id'], review['sha256'], True, str(uuid4()))
    report = workflow.execute(reserved)
finally:
    OpenerDirector.open = real_open
counts = {kind: sum(d['kind'] == kind for d in report['documents']) for kind in ('paper', 'patent')}
summary = {'run_id': report['run_id'], 'counts': counts, 'generation': report['generation'],
           'scopes': {scope: sum(d['content_scope'] == scope for d in report['documents'])
                      for scope in {d['content_scope'] for d in report['documents']}},
           'mode': opts.mode, 'external_requests': len(network), 'original_canary_egress': False,
           'report': str(workflow.root / 'runs' / report['run_id'] / 'report.md')}
# Keep actual evidence even if acceptance fails; never label it as completed synthesis.
(workflow.root / 'acceptance.json').write_text(json.dumps(summary, indent=2))
(workflow.root / 'acceptance.json').chmod(0o600)
print(json.dumps(summary, indent=2))
assert all(counts.values()), 'Acceptance incomplete: paper and patent sources both required'
assert report['generation']['status'] == 'generated_citations_checked', 'Acceptance incomplete: real model analysis required'
validate_analysis(report['analysis'], report['evidence'])
assert len(report['private_context'].get('feature_coverage', [])) == len(d['features']), 'Acceptance incomplete: per-feature model assessment required'
print('REAL MODEL AND SOURCE FLOW PASSED; semantic review still required')
