"""Read immutable public run snapshots; never import frozen evaluation material."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID
from patent_agent.generation import validate_analysis, validate_feature_coverage, GenerationError


def storage_root():
    return Path.cwd() / 'artifacts' / 'online'


def load_report(run_id, root=None):
    key = str(UUID(str(run_id)))
    root = root or storage_root()
    report = json.loads((root / 'runs' / key / 'report.json').read_text())
    if report.get('run_id') != key or report.get('schema_version') not in ('online-1', 'online-2'):
        raise ValueError('Invalid saved report')
    validate_documents(report['documents'])
    docs = {d['document_id']: d for d in report['documents']}
    for e in report['evidence']:
        d = docs[e['document_id']]
        if d['content_hash'] != e['content_hash'] or d['text'][e['source_start']:e['source_end']] != e['excerpt']:
            raise ValueError('Saved evidence mismatch')
    if report.get('analysis'):
        validate_analysis(report['analysis'], report['evidence'])
    context = report.get('private_context') or {}
    if 'feature_coverage' in context:
        validate_feature_coverage(context['feature_coverage'], context['features'], report['evidence'])
    return report


def validate_documents(documents):
    for row in documents:
        if row['kind'] not in ('paper', 'patent') or hashlib.sha256(row['text'].encode()).hexdigest() != row['content_hash']:
            raise ValueError('Saved document hash mismatch')


def history(root=None):
    root = root or storage_root()
    runs, unreadable = [], 0
    for path in sorted((root / 'runs').glob('*/report.json'), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            r = load_report(path.parent.name, root)
            runs.append({'id': r['run_id'], 'query': r['query'], 'created_at': r.get('created_at', ''),
                         'mode': r.get('configuration', {}).get('mode', 'online'),
                         'documents': len(r['documents']), 'generation': r['generation']['status'], 'state': 'complete'})
        except (ValueError, OSError, KeyError, TypeError, GenerationError):
            unreadable += 1
    for path in (root / 'requests').glob('*.json'):
        if (root / 'runs' / path.stem / 'report.json').exists():
            continue
        try:
            key = str(UUID(path.stem))
            receipt = json.loads(path.read_text())
            runs.append({'id': key, 'query': receipt['query'], 'created_at': datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat(),
                         'mode': receipt.get('mode', 'online'), 'documents': 0,
                         'generation': 'not_generated', 'state': 'interrupted_or_failed'})
        except (ValueError, OSError, KeyError, TypeError, GenerationError):
            unreadable += 1
    runs.sort(key=lambda r: r['created_at'], reverse=True)
    return {'runs': runs, 'unreadable': unreadable}


def library(root=None):
    root = root or storage_root()
    documents, unreadable = {}, 0
    for path in sorted((root / 'library').glob('*.json')):
        try:
            row = json.loads(path.read_text())
            validate_documents([row])
            key = row['document_id']
            # A later failed full-text fetch must not hide a previously saved body.
            scopes = {'metadata': 0, 'abstract': 1, 'body_text': 2, 'full_text': 2, 'patent_sections': 2}
            quality = lambda d: (scopes.get(d['content_scope'], 0), d['fetched_at'])
            if key not in documents or quality(row) > quality(documents[key]):
                documents[key] = row
        except (ValueError, OSError, KeyError, TypeError, GenerationError):
            unreadable += 1
    return list(documents.values()), unreadable
