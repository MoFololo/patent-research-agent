"""Read-only readiness check. Never starts SSH, downloads weights or sends input."""
import argparse
import socket
import sys
import json
import os
from pathlib import Path
from urllib.request import build_opener, ProxyHandler
from patent_agent.embedding_client import EmbeddingClient, EmbeddingClientError
from patent_agent.generation import GenerationClient, GenerationError


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--launch', action='store_true', help='Exit 3 when a healthy existing app can be reused')
    args = parser.parse_args()
    print(f'Python: {sys.version.split()[0]} — {sys.executable}')
    opener = build_opener(ProxyHandler({}))
    occupied = False
    try:
        with socket.create_connection(('127.0.0.1', 8000), timeout=2):
            occupied = True
        with opener.open('http://127.0.0.1:8000/api/health', timeout=3) as response:
            app = json.load(response)
        if app.get('application') == 'patent-research-agent' and app.get('status') == 'ready':
            print('Port / app: READY — reusing http://127.0.0.1:8000')
            with opener.open('http://127.0.0.1:8000/api/runtime', timeout=12) as response:
                runtime = json.load(response)
            print(f"Running app model / tunnel: {runtime['state']} — {runtime.get('model', '')}; {runtime['message']}")
            if args.launch:
                return 3  # do not launch a duplicate, even when model needs repair
        elif args.launch:
            print('Port 8000 is occupied by an unrecognized/unready app; inspect it before choosing a port. No process was stopped.')
            return 2
    except Exception:
        if occupied:
            print('Port 8000 is occupied but readiness could not be verified. Do not launch another worker.')
            if args.launch:
                return 2
    ready = True
    for name in ('PATENT_PRIVATE_ENABLED', 'PATENT_GENERATION_TRUSTED'):
        ok = os.getenv(name) == '1'
        print(f'{name}: {"OK" if ok else "MISSING — export " + name + "=1 after approving storage/server"}')
        ready &= ok
    try:
        client = GenerationClient.configured()
        client.health_check()
        print(f'Model / tunnel: OK — {client.model} via {client.base_url}')
    except GenerationError as exc:
        print(f'Model / tunnel: BLOCKED — {exc}; see docs/local_prototype.md for SSH and model recovery')
        ready = False
    # Optional for saved reports, but required for the default private search and filtering.
    print('OpenAI web search: ' + ('configured' if os.getenv('OPENAI_API_KEY', '').strip() else 'MISSING — set OPENAI_API_KEY in .env.local'))
    url, model = os.getenv('PATENT_EMBEDDING_URL'), os.getenv('PATENT_EMBEDDING_MODEL')
    try:
        if not url or not model:
            raise ValueError('set PATENT_EMBEDDING_URL and PATENT_EMBEDDING_MODEL')
        EmbeddingClient(base_url=url, model=model, timeout_seconds=5, max_retries=0).health_check()
        print(f'Embedding: OK — {model} via {url}')
    except (EmbeddingClientError, ValueError) as exc:
        print(f'Embedding: UNAVAILABLE — {exc}; evidence filtering will fail until it is reachable')
    built = (Path(__file__).resolve().parents[1] / 'frontend/dist/index.html').exists()
    print('UI build: ' + ('OK' if built else 'MISSING — pnpm --dir frontend build'))
    ready &= built
    try:
        with build_opener(ProxyHandler({})).open('http://127.0.0.1:8000/api/health', timeout=3) as response:
            ok = json.load(response).get('status') == 'ready'
        print('App: ' + ('READY — http://127.0.0.1:8000' if ok else 'NOT READY'))
    except Exception:
        print('App: STOPPED — start with bash scripts/start_local_prototype.sh')
    if args.launch and built:
        if not ready:
            print('Starting the UI for saved reports/offline use. Private preparation and generation remain blocked until configuration/tunnel is repaired.')
        return 0
    return 0 if ready else 2


if __name__ == '__main__':
    raise SystemExit(main())
