#!/usr/bin/env bash
# First-time setup on a new computer (macOS or Linux). Safe to run again.
#  1. Python 3.11+ virtual environment in .venv with the app installed
#  2. The web UI: built with Node.js + pnpm when available, otherwise the prebuilt copy in frontend/dist
#  3. .env.local created from .env.example (private, git-ignored) if it does not exist
#  4. A readiness check that lists what is still missing
set -euo pipefail
cd "$(dirname "$0")/.."

PY=""
for candidate in "${PYTHON:-}" python3.13 python3.12 python3.11 python3; do
  [[ -n "$candidate" ]] || continue
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    PY="$candidate"; break
  fi
done
[[ -n "$PY" ]] || { echo "Python 3.11 or newer is required (macOS: brew install python@3.12)." >&2; exit 2; }

echo "== 1/4 Python environment ($($PY --version))"
[[ -x .venv/bin/python ]] || "$PY" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -e '.[web]'
echo "Installed into .venv"

echo "== 2/4 Web UI"
PNPM=""
if command -v pnpm >/dev/null 2>&1; then PNPM="pnpm"
elif command -v corepack >/dev/null 2>&1; then PNPM="corepack pnpm"; fi
if [[ -n "$PNPM" ]] && command -v node >/dev/null 2>&1; then
  (cd frontend && $PNPM install --frozen-lockfile && $PNPM build)
  echo "UI built from source"
elif [[ -f frontend/dist/index.html ]]; then
  echo "Node.js/pnpm not found: using the prebuilt UI in frontend/dist (fine unless you change frontend/src)"
else
  echo "Node.js 22.12+ and pnpm are needed to build the UI (macOS: brew install node pnpm)." >&2; exit 2
fi

echo "== 3/4 Settings"
if [[ -f .env.local ]]; then
  echo ".env.local already exists; left unchanged"
else
  (umask 077; cp .env.example .env.local)
  echo "Created .env.local from .env.example. Open it and fill in the values marked REQUIRED."
fi

echo "== 4/4 Readiness"
bash scripts/doctor.sh || true
cat <<'NEXT'

Next steps:
  bash scripts/gpu.sh connect     # SSH tunnel to the GPU server (asks for your password)
  bash scripts/gpu.sh start       # start the two model services if they are not running
  bash scripts/start.sh           # start the app, then open http://127.0.0.1:8000
NEXT
