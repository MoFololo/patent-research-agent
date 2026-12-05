#!/usr/bin/env bash
# Runs ON THE GPU SERVER. Manages the two model services used by the app:
#   generation  Qwen/Qwen3-4B-Instruct-2507  (OpenAI-compatible chat, default port 8003)
#   embedding   Qwen/Qwen3-Embedding-4B      (OpenAI-compatible embeddings, default port 8001)
# Both bind 127.0.0.1 only and are reached from the laptop through an SSH tunnel.
# It only stops processes it started itself (recorded pid files).
#
# Usage: model_services.sh {status|install|download|start|stop|restart|logs} [all|generation|embedding]
# From the laptop, use scripts/gpu.sh, which streams this file over SSH (no copy needed).
set -euo pipefail
umask 077

ROOT="${PATENT_REMOTE_DIR:-$HOME/patent-models}"
ROOT="${ROOT/#\~/$HOME}"
RUN_DIR="$ROOT/run"
SET_CACHE="${PATENT_MODEL_CACHE:-}"
SET_CACHE="${SET_CACHE/#\~/$HOME}"
# Places where weights may already be; the first one holding a model is used for it.
CACHES=()
[[ -n "$SET_CACHE" ]] && CACHES+=("$SET_CACHE")
CACHES+=("$ROOT/hf-cache" /dev/shm/patent-models /dev/shm/patent-generation-models "${HF_HUB_CACHE:-$HOME/.cache/huggingface/hub}")
VLLM_VERSION="${PATENT_VLLM_VERSION:-0.32.0}"
GEN_MODEL="${PATENT_GENERATION_MODEL:-Qwen/Qwen3-4B-Instruct-2507}"
EMB_MODEL="${PATENT_EMBEDDING_MODEL:-Qwen/Qwen3-Embedding-4B}"
GEN_PORT="${PATENT_REMOTE_GENERATION_PORT:-8003}"
EMB_PORT="${PATENT_REMOTE_EMBEDDING_PORT:-8001}"
GEN_MEM="${PATENT_GENERATION_GPU_MEMORY:-0.65}"
EMB_MEM="${PATENT_EMBEDDING_GPU_MEMORY:-0.45}"

# Python environment that has vLLM. Default: our own venv; otherwise an existing conda env.
find_env() {
  local candidate
  for candidate in "${PATENT_MODEL_ENV:-}" "$ROOT/venv" "$HOME/miniconda3/envs/patent-agent" "$HOME/anaconda3/envs/patent-agent"; do
    candidate="${candidate/#\~/$HOME}"
    if [[ -n "$candidate" && -x "$candidate/bin/vllm" ]]; then echo "$candidate"; return 0; fi
  done
  return 1
}

say() { printf '%s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 2; }

port_of() { [[ "$1" == generation ]] && echo "$GEN_PORT" || echo "$EMB_PORT"; }
model_of() { [[ "$1" == generation ]] && echo "$GEN_MODEL" || echo "$EMB_MODEL"; }

answering() {  # prints served model ids when /v1/models answers on the port
  local port="$1"
  if command -v curl >/dev/null 2>&1; then
    curl -fsS --noproxy '*' -m 3 "http://127.0.0.1:$port/v1/models" 2>/dev/null | grep -o '"id":"[^"]*","object":"model"' | cut -d'"' -f4 | paste -sd, -
  else
    python3 - "$port" <<'PY' 2>/dev/null
import json, sys, urllib.request
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
print(",".join(m["id"] for m in json.load(opener.open(f"http://127.0.0.1:{sys.argv[1]}/v1/models", timeout=3))["data"]))
PY
  fi
}

pid_alive() { local f="$RUN_DIR/$1.pid"; [[ -f "$f" ]] && kill -0 "$(cat "$f")" 2>/dev/null; }

# Our service's process: from its pid file, or a vLLM process of this user serving the same
# model on the same port (for services started by hand before this script existed).
service_pid() {
  local svc="$1"
  if pid_alive "$svc"; then cat "$RUN_DIR/$svc.pid"; return 0; fi
  pgrep -u "$(id -u)" -f "vllm serve $(model_of "$svc") .*--port $(port_of "$svc")( |$)" | head -n 1
}

cache_for() {  # prints the cache directory that holds the model snapshot
  local cache dir
  for cache in "${CACHES[@]}"; do
    dir="$cache/models--${1//\//--}/snapshots"
    if [[ -d "$dir" && -n "$(ls -A "$dir" 2>/dev/null)" ]]; then echo "$cache"; return 0; fi
  done
  return 1
}
cached() { cache_for "$1" >/dev/null; }

free_gb() { mkdir -p "$1" 2>/dev/null || return 1; df -Pk "$1" | awk 'NR==2 {print int($4/1048576)}'; }

download_cache() {  # where new weights go: the configured cache, else a disk with room
  if [[ -n "$SET_CACHE" ]]; then echo "$SET_CACHE"; return 0; fi
  local candidate
  for candidate in "$ROOT/hf-cache" /dev/shm/patent-models; do
    if [[ "$(free_gb "$candidate" || echo 0)" -ge 20 ]]; then echo "$candidate"; return 0; fi
  done
  return 1
}

gpu_table() {
  command -v nvidia-smi >/dev/null 2>&1 || { say "nvidia-smi not found"; return 0; }
  nvidia-smi --query-gpu=index,memory.used,memory.total,utilization.gpu --format=csv,noheader,nounits |
    awk -F', *' '{printf "  GPU %s: %5d / %5d MiB used, %3d%% busy\n", $1, $2, $3, $4}'
}

# Pick the GPU with the most free memory that can hold the requested fraction.
pick_gpu() {
  local fraction="$1" avoid="${2:-}"
  nvidia-smi --query-gpu=index,memory.used,memory.total --format=csv,noheader,nounits |
    awk -F', *' -v f="$fraction" -v avoid="$avoid" '
      { free=$3-$2; need=$3*f+512; if (free>=need) { score=free-($1==avoid?1e9:0); if (!found || score>best) {best=score; pick=$1; found=1} } }
      END { if (found) print pick }'
}

status() {
  say "Server: $(hostname)  root: $ROOT"
  local env; env="$(find_env || true)"
  say "vLLM env: ${env:-NOT INSTALLED (run: install)}"
  for svc in generation embedding; do
    local port model served state gpu=""
    port="$(port_of $svc)"; model="$(model_of $svc)"
    served="$(answering "$port" || true)"
    [[ -f "$RUN_DIR/$svc.gpu" ]] && gpu=" on GPU $(cat "$RUN_DIR/$svc.gpu")"
    if [[ -n "$served" ]]; then state="RUNNING ($served)$gpu"
    elif pid_alive "$svc"; then state="STARTING (pid $(cat "$RUN_DIR/$svc.pid"))$gpu — see: logs $svc"
    else state="STOPPED"; fi
    say "$svc: $state  port 127.0.0.1:$port"
    say "  weights: $(cache_for "$model" || echo 'MISSING (run: download)')"
  done
  say "GPUs:"; gpu_table
}

install() {
  local env; env="$(find_env || true)"
  if [[ -n "$env" ]]; then say "vLLM already available in $env"; return 0; fi
  command -v python3 >/dev/null || die "python3 not found on the server"
  mkdir -p "$ROOT"
  say "Creating $ROOT/venv and installing vllm==$VLLM_VERSION (several GB; needs internet)…"
  python3 -m venv "$ROOT/venv"
  "$ROOT/venv/bin/python" -m pip install --upgrade pip
  "$ROOT/venv/bin/python" -m pip install "vllm==$VLLM_VERSION" huggingface_hub
  say "Installed. Next: download"
}

download() {
  local env target; env="$(find_env)" || die "vLLM env missing; run install first"
  for svc in $(targets "$1"); do
    local model; model="$(model_of $svc)"
    if cached "$model"; then say "$model already in $(cache_for "$model")"; continue; fi
    target="$(download_cache)" || die "no disk with 20 GB free; set PATENT_MODEL_CACHE to a folder with room"
    say "Downloading $model to $target ($(free_gb "$target") GB free; each model needs about 8 GB)…"
    [[ "$target" == /dev/shm/* ]] && say "Note: $target is in RAM and is emptied by a server reboot; run download again after one."
    HF_HUB_CACHE="$target" "$env/bin/python" -c "import sys; from huggingface_hub import snapshot_download; snapshot_download(sys.argv[1])" "$model"
  done
}

targets() { case "${1:-all}" in all) echo generation embedding;; generation|embedding) echo "$1";; *) die "unknown service: $1";; esac; }

start_one() {
  local svc="$1" env port model mem gpu served
  env="$(find_env)" || die "vLLM env missing; run install first"
  port="$(port_of $svc)"; model="$(model_of $svc)"
  served="$(answering "$port" || true)"
  if [[ -n "$served" ]]; then say "$svc already running on port $port ($served)"; return 0; fi
  if pid_alive "$svc"; then say "$svc is still starting (pid $(cat "$RUN_DIR/$svc.pid"))"; return 0; fi
  local cache; cache="$(cache_for "$model")" || die "$model weights not found in ${CACHES[*]}; run download first"
  if [[ "$svc" == generation ]]; then mem="$GEN_MEM"; gpu="${PATENT_GENERATION_GPU:-${PATENT_GPU:-auto}}"
  else mem="$EMB_MEM"; gpu="${PATENT_EMBEDDING_GPU:-${PATENT_GPU:-auto}}"; fi
  if [[ "$gpu" == auto ]]; then
    local other=""; [[ "$svc" == embedding && -f "$RUN_DIR/generation.gpu" ]] && pid_alive generation && other="$(cat "$RUN_DIR/generation.gpu")"
    gpu="$(pick_gpu "$mem" "$other")"
    [[ -n "$gpu" ]] || die "no GPU has $(awk -v f="$mem" 'BEGIN{print f*100}')% of its memory free; set PATENT_GPU or lower PATENT_${svc^^}_GPU_MEMORY"
  fi
  mkdir -p "$RUN_DIR"
  local args=(serve "$model" --served-model-name "$model" --host 127.0.0.1 --port "$port"
              --gpu-memory-utilization "$mem" --no-enable-log-requests --disable-uvicorn-access-log)
  if [[ "$svc" == generation ]]; then
    args+=(--max-model-len "${PATENT_GENERATION_MAX_LEN:-16384}" --enforce-eager --no-enable-log-outputs)
  else
    args+=(--runner pooling --max-model-len 4096)
  fi
  say "Starting $svc ($model) on GPU $gpu, port 127.0.0.1:$port…"
  (
    export PATH="$env/bin:$PATH" CUDA_VISIBLE_DEVICES="$gpu" HF_HUB_OFFLINE=1 HF_HUB_CACHE="$cache"
    export VLLM_USE_FLASHINFER_SAMPLER=0   # older CUDA compilers reject FlashInfer's sampler build flags
    nohup setsid "$env/bin/vllm" "${args[@]}" > "$RUN_DIR/$svc.log" 2>&1 < /dev/null &
    echo $! > "$RUN_DIR/$svc.pid"
  )
  echo "$gpu" > "$RUN_DIR/$svc.gpu"
}

wait_ready() {
  local svc deadline=$((SECONDS + ${PATENT_START_TIMEOUT:-420}))
  for svc in "$@"; do
    while [[ -z "$(answering "$(port_of $svc)" || true)" ]]; do
      pid_alive "$svc" || { say "$svc exited during startup. Last log lines:"; tail -n 25 "$RUN_DIR/$svc.log" >&2; exit 1; }
      (( SECONDS < deadline )) || { say "$svc not ready yet; check: logs $svc"; exit 1; }
      sleep 5
    done
    say "$svc ready: $(answering "$(port_of $svc)")"
  done
}

stop_one() {
  local svc="$1" f="$RUN_DIR/$1.pid" pid
  pid="$(service_pid "$svc" || true)"
  if [[ -z "$pid" ]]; then
    rm -f "$f"
    [[ -n "$(answering "$(port_of $svc)" || true)" ]] && say "$svc answers on port $(port_of $svc) but is not a vLLM process of this user serving $(model_of $svc); left running" || say "$svc not running"
    return 0
  fi
  kill -TERM -- "-$pid" 2>/dev/null || kill -TERM "$pid"
  for _ in $(seq 1 30); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
  kill -0 "$pid" 2>/dev/null && { kill -KILL -- "-$pid" 2>/dev/null || kill -KILL "$pid"; }
  rm -f "$f" "$RUN_DIR/$svc.gpu"
  say "$svc stopped"
}

command="${1:-status}"; which="${2:-all}"
case "$command" in
  status) status ;;
  install) install ;;
  download) download "$which" ;;
  start) for s in $(targets "$which"); do start_one "$s"; done; wait_ready $(targets "$which") ;;
  stop) for s in $(targets "$which"); do stop_one "$s"; done ;;
  restart) for s in $(targets "$which"); do stop_one "$s"; done; for s in $(targets "$which"); do start_one "$s"; done; wait_ready $(targets "$which") ;;
  logs) for s in $(targets "$which"); do say "== $s"; tail -n "${PATENT_LOG_LINES:-40}" "$RUN_DIR/$s.log" 2>/dev/null || say "(no log)"; done ;;
  *) die "usage: $0 {status|install|download|start|stop|restart|logs} [all|generation|embedding]" ;;
esac
