"""Explicit real-network smoke; never imported by normal tests."""
import argparse
import json
from patent_agent.online import run_online

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--allow-network', action='store_true', required=True,
                    help='Send the fixed public insulin delivery question to Europe PMC')
args = parser.parse_args()
report = run_online(query='insulin delivery', public_query=args.allow_network)
by_id = {d['document_id']: d for d in report['documents']}
for e in report['evidence']:
    assert by_id[e['document_id']]['text'][e['source_start']:e['source_end']] == e['excerpt']
counts = {kind: sum(d['kind'] == kind for d in report['documents']) for kind in ('paper', 'patent')}
print(json.dumps({'run_id': report['run_id'], 'counts': counts,
                  'scopes': [d['content_scope'] for d in report['documents']],
                  'evidence_count': len(report['evidence']), 'generation': report['generation'],
                  'sources': [{'source': s['source'], 'status': s['status'], 'error': s['error']} for s in report['searches']]}, indent=2))
if not all(counts.values()):
    raise SystemExit('LIVE SEARCH INCOMPLETE: both paper and patent results are required')
print('LIVE SEARCH AND SAVED SPANS PASSED; generation status above is independent')
