#!/usr/bin/env bash
# Run on the authorized GPU server, never on the Mac. No downloads or GPU reassignment.
set -euo pipefail
: "${PATENT_GENERATION_GPU:?Set the authorized GPU index}"
PATENT_MODEL_ENV="${PATENT_MODEL_ENV:-$HOME/miniconda3/envs/patent-agent}"
export PATH="$PATENT_MODEL_ENV/bin:$PATH"
export CUDA_VISIBLE_DEVICES="$PATENT_GENERATION_GPU"
export HF_HUB_OFFLINE=1
export HF_HUB_CACHE="${PATENT_MODEL_CACHE:-/dev/shm/patent-generation-models}"
# The installed CUDA compiler is older than FlashInfer's sampling build flags.
export VLLM_USE_FLASHINFER_SAMPLER=0
umask 077
exec "$PATENT_MODEL_ENV/bin/vllm" serve Qwen/Qwen3-4B-Instruct-2507 \
  --served-model-name Qwen/Qwen3-4B-Instruct-2507 \
  --host 127.0.0.1 --port 8003 --max-model-len 16384 \
  --gpu-memory-utilization 0.65 --enforce-eager \
  --no-enable-log-requests --no-enable-log-outputs --disable-uvicorn-access-log
