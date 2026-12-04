"""Offline structural/citation validation of an existing private report; no semantic certification."""
import argparse
import json
from patent_agent.online_store import load_report
from patent_agent.private_workflow import private_root
from patent_agent.generation import validate_feature_coverage, GenerationError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run-id', required=True)
    args = parser.parse_args()
    try:
        report = load_report(args.run_id, private_root())
        context = report['private_context']
        validate_feature_coverage(context.get('feature_coverage'), context['features'], report['evidence'])
        counts = {kind: sum(d['kind'] == kind for d in report['documents']) for kind in ('paper', 'patent')}
        generated = report['generation']['status'] == 'generated_citations_checked' and report.get('analysis') is not None
        passed = generated and all(counts.values())
        print(json.dumps({'run_id': report['run_id'], 'status': 'passed' if passed else 'incomplete',
                          'counts': counts, 'selected_passages': len(report['evidence']),
                          'features': len(context['features']), 'hashes_offsets_quotes_coverage': 'passed',
                          'validation_scope': 'saved_structure_only; not attestation of live execution',
                          'reported_model': report['generation'].get('reported_model'),
                          'semantic_correctness': 'not_verified'}, indent=2))
        return 0 if passed else 2
    except (OSError, ValueError, KeyError, TypeError, GenerationError):
        print(json.dumps({'status': 'failed', 'message': 'Saved report missing, incomplete or failed structural/citation checks; preserve original files.', 'semantic_correctness': 'not_verified'}))
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
