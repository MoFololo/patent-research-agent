"""Diagnose an explicitly configured trusted generation service without printing secrets."""
import argparse
import json
from patent_agent.generation import GenerationClient, GenerationError

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--call-public-example', action='store_true', help='Also send a small fictional public evidence example')
args = parser.parse_args()
try:
    client = GenerationClient.configured()
    result = client.health_check()
    if args.call_public_example:
        evidence = [{'citation_id': 'E1', 'excerpt': 'In this fictional experiment, a pump delivered water at 2 ml per minute. No temperature measurements were recorded.'}]
        client.generate('Compare the measured flow and missing temperature evidence.', evidence)
        result.update(client.last_metadata, generation='completed', citation_integrity='passed', semantic_correctness='not_verified')
except GenerationError as exc:
    result = {'status': 'blocked', 'reason': str(exc)}
print(json.dumps(result, indent=2))
raise SystemExit(0 if result['status'] != 'blocked' else 2)
