#!/usr/bin/env bash
# Reuse the authorized SSH tunnel/model; no downloads or process termination.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  echo "Missing .venv: follow README first-time setup." >&2
  exit 2
fi
if ! .venv/bin/python -c 'import sys; assert sys.version_info >= (3, 11); import uvicorn, fastapi, numpy, pypdf, patent_agent' >/dev/null 2>&1; then
  echo "Python 3.11+ and project/web dependencies required. Run .venv/bin/python -m pip install -e '.[web]'" >&2
  exit 2
fi
# Git-ignored local configuration; exported only to the processes started here.
if [[ -f .env.local ]]; then
  set -a
  source .env.local
  set +a
fi
if .venv/bin/python scripts/check_local_prototype.py --launch; then
  exec .venv/bin/python -m uvicorn patent_agent.web:app --host 127.0.0.1 --port 8000 --no-access-log
else
  result=$?
  [[ "$result" == 3 ]] && exit 0
  exit "$result"
fi
