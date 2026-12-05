#!/usr/bin/env bash
# Start the app at http://127.0.0.1:${PATENT_APP_PORT:-8000}. Reuses a running copy.
# It never opens SSH, starts GPU services or downloads models: see scripts/gpu.sh for that.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  echo "First-time setup is missing. Run: bash scripts/setup.sh" >&2
  exit 2
fi
# Git-ignored local configuration; exported only to the processes started here.
if [[ -f .env.local ]]; then set -a; source .env.local; set +a; fi
PORT="${PATENT_APP_PORT:-8000}"
export PATENT_APP_PORT="$PORT"
if .venv/bin/python scripts/check_local_prototype.py --launch; then
  echo "Open http://127.0.0.1:$PORT  (stop with Ctrl+C)"
  exec .venv/bin/python -m uvicorn patent_agent.web:app --host 127.0.0.1 --port "$PORT" --no-access-log
else
  result=$?
  if [[ "$result" == 3 ]]; then echo "Open http://127.0.0.1:$PORT"; exit 0; fi
  exit "$result"
fi
