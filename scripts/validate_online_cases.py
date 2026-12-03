"""Explicit real network validation; outputs are new immutable run snapshots."""
import argparse
import json
from patent_agent.online import run_online
from patent_agent.online_options import OnlineOptions
from patent_agent.online_store import load_report

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--allow-network', required=True, action='store_true')
args = parser.parse_args()
for query in ('insulin delivery', 'battery thermal management'):
    report = run_online(query=query, public_query=args.allow_network,
        options=OnlineOptions(page_size=3, pages=1, date_to='2025-12-31', open_access_only=True))
    restored = load_report(report['run_id'])
    assert report == restored
    print(json.dumps({'case': query, 'run_id': report['run_id'],
        'sources': [{'source': s['source'], 'status': s['status'], 'count': s['returned'], 'error': s['error']} for s in report['searches']],
        'content': [{'id': d['source_id'], 'scope': d['content_scope'], 'chars': len(d['text'])} for d in report['documents']],
        'generation': report['generation'], 'evidence': len(report['evidence']), 'restored': True}), flush=True)
