"""Read-only readiness check ("doctor"). Never starts SSH, downloads weights or sends input.

Each line is OK, WARN (optional or degraded) or FAIL (the private invention flow cannot run),
followed by the command that fixes it. Run through scripts/doctor.sh so .env.local is loaded.
"""
import argparse
import hashlib
import json
import os
import socket
import sys
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / 'frontend'


def ui_source_hash(frontend=FRONTEND):
    """Must match frontend/scripts/stamp.mjs."""
    files = {'index.html', 'package.json', 'pnpm-lock.yaml', 'vite.config.ts', 'tsconfig.json'}
    for path in (frontend / 'src').rglob('*'):
        if path.is_file() and '.test.' not in path.name and not path.name.startswith('test-setup'):
            files.add(path.relative_to(frontend).as_posix())
    digest = hashlib.sha256()
    for name in sorted(files):
        digest.update(name.encode() + b'\0')
        digest.update((frontend / name).read_bytes())
        digest.update(b'\0')
    return digest.hexdigest()


class Report:
    def __init__(self):
        self.failed = False

    def line(self, level, name, detail, fix=''):
        print(f'[{level:4}] {name}: {detail}')
        if fix:
            print(f'       fix: {fix}')
        if level == 'FAIL':
            self.failed = True


def check_ui(report):
    index = FRONTEND / 'dist' / 'index.html'
    if not index.exists():
        report.line('FAIL', 'UI build', 'frontend/dist is missing', 'bash scripts/setup.sh (needs Node.js 22.12+ and pnpm)')
        return False
    stamp = FRONTEND / 'dist' / 'source-hash.txt'
    try:
        current = ui_source_hash()
    except OSError:
        current = None  # sources not present (e.g. installed elsewhere); the build is all we need
    if current and stamp.exists() and stamp.read_text().strip() != current:
        report.line('WARN', 'UI build', 'frontend/dist is older than frontend/src', 'pnpm --dir frontend build')
    else:
        report.line('OK', 'UI build', 'frontend/dist present')
    return True


def check_app(report, port, launch):
    """Returns 3 when a healthy app already runs (the launcher reuses it), 2 when the port is taken."""
    opener = build_opener(ProxyHandler({}))
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=2):
            pass
    except OSError:
        report.line('OK', 'App', f'not running; port {port} is free')
        return None
    try:
        with opener.open(f'http://127.0.0.1:{port}/api/health', timeout=3) as response:
            app = json.load(response)
    except Exception:
        app = {}
    if app.get('application') == 'patent-research-agent' and app.get('status') == 'ready':
        report.line('OK', 'App', f'already running at http://127.0.0.1:{port}' + (' (reusing it)' if launch else ''),
                    'to restart with new settings: press Ctrl+C in its terminal, then start again' if launch else '')
        return 3
    report.line('FAIL', 'App', f'port {port} is used by another program; nothing was stopped',
                f'set PATENT_APP_PORT=<free port> in .env.local, or inspect: lsof -nP -iTCP:{port} -sTCP:LISTEN')
    return 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--launch', action='store_true', help='Exit 3 when a healthy existing app can be reused')
    args = parser.parse_args()
    port = int(os.getenv('PATENT_APP_PORT', '8000'))
    report = Report()
    print(f'Patent Research Agent readiness ({ROOT})')
    ok_python = sys.version_info >= (3, 11)
    report.line('OK' if ok_python else 'FAIL', 'Python', f'{sys.version.split()[0]} at {sys.executable}',
                '' if ok_python else 'install Python 3.11+ and rerun bash scripts/setup.sh')
    try:
        import fastapi, uvicorn, numpy, pypdf  # noqa: F401
        from patent_agent.embedding_client import EmbeddingClient, EmbeddingClientError
        from patent_agent.generation import GenerationClient, GenerationError
        report.line('OK', 'Python packages', 'installed')
    except ImportError as exc:
        report.line('FAIL', 'Python packages', f'missing ({exc.name})', 'bash scripts/setup.sh')
        return 2
    env_file = ROOT / '.env.local'
    report.line('OK' if env_file.exists() else 'WARN', 'Settings', '.env.local found' if env_file.exists() else '.env.local not found',
                '' if env_file.exists() else 'bash scripts/setup.sh creates it from .env.example; then fill it in')
    built = check_ui(report)
    app_state = check_app(report, port, args.launch)
    if args.launch and app_state is not None:
        return app_state

    print('Private invention flow:')
    flags = [n for n in ('PATENT_PRIVATE_ENABLED', 'PATENT_GENERATION_TRUSTED') if os.getenv(n) != '1']
    report.line('FAIL' if flags else 'OK', 'Private mode', 'not approved: ' + ', '.join(flags) if flags else 'approved',
                'after approving this computer and the model server for private text, add ' + ' and '.join(f + '=1' for f in flags) + ' to .env.local' if flags else '')
    tunnel = 'bash scripts/gpu.sh status   (then: bash scripts/gpu.sh connect / start)'
    try:
        client = GenerationClient.configured()
        client.health_check()
        report.line('OK', 'Generation model', f'{client.model} via {client.base_url}')
    except GenerationError as exc:
        configured = os.getenv('PATENT_GENERATION_URL') and os.getenv('PATENT_GENERATION_MODEL')
        report.line('FAIL', 'Generation model', str(exc),
                    tunnel if configured else 'set PATENT_GENERATION_URL and PATENT_GENERATION_MODEL in .env.local')
    url, model = os.getenv('PATENT_EMBEDDING_URL'), os.getenv('PATENT_EMBEDDING_MODEL')
    if not url or not model:
        report.line('FAIL', 'Embedding model', 'not configured', 'set PATENT_EMBEDDING_URL and PATENT_EMBEDDING_MODEL in .env.local')
    else:
        try:
            EmbeddingClient(base_url=url, model=model, timeout_seconds=5, max_retries=0).health_check()
            report.line('OK', 'Embedding model', f'{model} via {url}')
        except (EmbeddingClientError, ValueError) as exc:
            report.line('FAIL', 'Embedding model', str(exc), tunnel)
    key = os.getenv('OPENAI_API_KEY', '').strip()
    report.line('OK' if key else 'WARN', 'OpenAI web search', 'API key set' if key else 'no OPENAI_API_KEY (the web source will fail; databases still work)',
                '' if key else 'add OPENAI_API_KEY to .env.local, or untick OpenAI Web Search')
    epo = os.getenv('EPO_CONSUMER_KEY') and os.getenv('EPO_CONSUMER_SECRET')
    report.line('OK' if epo else 'INFO', 'EPO OPS', 'credentials set' if epo else 'not configured (optional worldwide patent source)')

    if args.launch:
        if not built:
            return 2
        if report.failed:
            print('Starting anyway: saved reports and public search work; private preparation stays blocked until the FAIL lines are fixed.')
        return 0
    print('Result: ' + ('READY' if not report.failed else 'NOT READY — fix the FAIL lines above'))
    return 2 if report.failed or not built else 0


if __name__ == '__main__':
    raise SystemExit(main())
