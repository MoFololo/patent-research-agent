#!/usr/bin/env bash
# Read-only check of everything the app needs, with a fix for each problem.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -x .venv/bin/python ]] || { echo "[FAIL] Python environment: .venv missing"; echo "       fix: bash scripts/setup.sh"; exit 2; }
if [[ -f .env.local ]]; then set -a; source .env.local; set +a; fi
exec .venv/bin/python scripts/check_local_prototype.py "$@"
