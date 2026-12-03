#!/usr/bin/env bash
# Reuse the authorized SSH tunnel/model; no downloads, credentials or GPU changes.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -x .venv/bin/python ]]; then
  echo "Missing .venv: follow README first-time setup." >&2
  exit 2
fi
.venv/bin/python scripts/check_local_prototype.py
exec .venv/bin/python -m uvicorn patent_agent.web:app --host 127.0.0.1 --port 8000 --no-access-log
