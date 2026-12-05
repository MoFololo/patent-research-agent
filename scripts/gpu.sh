#!/usr/bin/env bash
# Laptop-side control of the GPU server: SSH tunnel and the two model services.
# Settings come from .env.local (see .env.example, "GPU server" section).
#
#   bash scripts/gpu.sh connect      open the SSH connection and port forwards (you type the password)
#   bash scripts/gpu.sh status       tunnel, services, weights and GPU memory
#   bash scripts/gpu.sh start        start any model service that is not running (waits until ready)
#   bash scripts/gpu.sh stop|restart [generation|embedding]
#   bash scripts/gpu.sh logs [generation|embedding]
#   bash scripts/gpu.sh install      first time on a new server: create a vLLM environment
#   bash scripts/gpu.sh download     first time / after a reboot of a RAM cache: fetch model weights
#   bash scripts/gpu.sh disconnect   close the SSH connection
# Passwords are never stored: SSH asks for them in this terminal.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ -f .env.local ]]; then set -a; source .env.local; set +a; fi

HOST="${PATENT_GPU_SSH:-}"
SOCKET="${PATENT_SSH_SOCKET:-$HOME/.ssh/patent-gpu.sock}"
SOCKET="${SOCKET/#\~/$HOME}"
port_from_url() { local p; p="$(printf '%s' "$1" | sed -nE 's#^https?://[^/:]+:([0-9]+).*#\1#p')"; echo "${p:-$2}"; }
LOCAL_GEN="$(port_from_url "${PATENT_GENERATION_URL:-}" 8003)"
LOCAL_EMB="$(port_from_url "${PATENT_EMBEDDING_URL:-}" 8002)"
REMOTE_GEN="${PATENT_REMOTE_GENERATION_PORT:-8003}"
REMOTE_EMB="${PATENT_REMOTE_EMBEDDING_PORT:-8001}"

need_host() {
  [[ -n "$HOST" && "$HOST" != "user@gpu-host" ]] && return 0
  echo "Set PATENT_GPU_SSH=user@host in .env.local (the GPU server's SSH login)." >&2
  exit 2
}
alive() { ssh -S "$SOCKET" -O check "$HOST" >/dev/null 2>&1; }
answers() { curl -fsS --noproxy '*' -m 3 "http://127.0.0.1:$1/v1/models" 2>/dev/null | grep -o '"id":"[^"]*","object":"model"' | cut -d'"' -f4 | paste -sd, - ; }
show() { if [[ -n "$1" ]]; then echo "OK ($1)"; else echo "NOT ANSWERING"; fi; }

connect() {
  need_host
  if alive; then echo "Already connected to $HOST (socket $SOCKET)."; else
    mkdir -p "$(dirname "$SOCKET")"; chmod 700 "$(dirname "$SOCKET")"
    echo "Connecting to $HOST. Type the SSH password if asked; it is not stored."
    ssh -f -N -M -S "$SOCKET" -o ControlPersist=yes -o ExitOnForwardFailure=yes \
      -o ServerAliveInterval=30 -o ServerAliveCountMax=3 \
      -L "127.0.0.1:$LOCAL_GEN:127.0.0.1:$REMOTE_GEN" -L "127.0.0.1:$LOCAL_EMB:127.0.0.1:$REMOTE_EMB" "$HOST" || {
        echo "SSH failed. If a port is busy, an older tunnel may still run: lsof -nP -iTCP:$LOCAL_GEN -sTCP:LISTEN" >&2; exit 1; }
    echo "Connected. Forwarding 127.0.0.1:$LOCAL_GEN -> server:$REMOTE_GEN (generation) and 127.0.0.1:$LOCAL_EMB -> server:$REMOTE_EMB (embedding)."
  fi
  remote status
  tunnel_check
}

tunnel_check() {
  local g e; g="$(answers "$LOCAL_GEN" || true)"; e="$(answers "$LOCAL_EMB" || true)"
  echo "From this computer: generation $(show "$g") on 127.0.0.1:$LOCAL_GEN; embedding $(show "$e") on 127.0.0.1:$LOCAL_EMB"
  if [[ -z "$g" || -z "$e" ]]; then echo "Next: bash scripts/gpu.sh start"; fi
}

remote() {
  need_host
  alive || { echo "Not connected. Run: bash scripts/gpu.sh connect" >&2; exit 2; }
  local vars=() name
  for name in PATENT_REMOTE_DIR PATENT_MODEL_CACHE PATENT_MODEL_ENV PATENT_VLLM_VERSION PATENT_GPU \
              PATENT_GENERATION_GPU PATENT_EMBEDDING_GPU PATENT_GENERATION_MODEL PATENT_EMBEDDING_MODEL \
              PATENT_REMOTE_GENERATION_PORT PATENT_REMOTE_EMBEDDING_PORT PATENT_GENERATION_GPU_MEMORY \
              PATENT_EMBEDDING_GPU_MEMORY PATENT_GENERATION_MAX_LEN PATENT_START_TIMEOUT PATENT_LOG_LINES; do
    [[ -n "${!name:-}" ]] && vars+=("$name=$(printf '%q' "${!name}")")
  done
  # The script is streamed over the existing connection; nothing is copied to the server.
  ssh -S "$SOCKET" "$HOST" "env ${vars[*]:-} bash -s -- $(printf '%q ' "$@")" < scripts/gpu/model_services.sh
}

case "${1:-status}" in
  connect) connect ;;
  disconnect) need_host; if alive; then ssh -S "$SOCKET" -O exit "$HOST" 2>/dev/null; echo "Disconnected."; else echo "Not connected."; fi ;;
  status) need_host; if alive; then echo "SSH: connected to $HOST"; remote status; tunnel_check; else echo "SSH: not connected. Run: bash scripts/gpu.sh connect"; fi ;;
  start|restart) remote "$1" "${2:-all}"; tunnel_check ;;
  stop|logs|download) remote "$1" "${2:-all}" ;;
  install) remote install ;;
  shell) need_host; alive || { echo "Not connected. Run: bash scripts/gpu.sh connect" >&2; exit 2; }; ssh -S "$SOCKET" "$HOST" ;;
  *) sed -n '2,14p' "$0"; exit 2 ;;
esac
