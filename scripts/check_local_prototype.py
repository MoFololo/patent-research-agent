"""Read-only readiness check. Never starts SSH, downloads weights or sends input."""
import json
import os
from pathlib import Path
from urllib.request import build_opener, ProxyHandler
from patent_agent.generation import GenerationClient, GenerationError


def main():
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
    built = (Path(__file__).resolve().parents[1] / 'frontend/dist/index.html').exists()
    print('UI build: ' + ('OK' if built else 'MISSING — pnpm --dir frontend build'))
    ready &= built
    try:
        with build_opener(ProxyHandler({})).open('http://127.0.0.1:8000/api/health', timeout=3) as response:
            ok = json.load(response).get('status') == 'ready'
        print('App: ' + ('READY — http://127.0.0.1:8000' if ok else 'NOT READY'))
    except Exception:
        print('App: STOPPED — start with bash scripts/start_local_prototype.sh')
    return 0 if ready else 2


if __name__ == '__main__':
    raise SystemExit(main())
