# Setup and migration

The project has two machines:

- **This computer** (macOS or Linux) runs the app, the browser UI and all private storage
  (`artifacts/private`). It needs Python 3.11+. Node.js is only needed to change the UI.
- **The GPU server** runs two vLLM model services, bound to `127.0.0.1` only:
  Qwen3-4B-Instruct-2507 (generation, server port 8003) and Qwen3-Embedding-4B
  (embedding, server port 8001). It needs an NVIDIA GPU with about 16 GB free in total
  (one 24 GB card fits both), about 17 GB of disk for the weights and Python 3.10+.

The two are joined by one SSH connection that forwards local ports 8003 and 8002 to the
server. Every step below is a script; none of them stores a password or key.

## First setup on a new computer

```bash
git clone <repository-url> patent-research-agent && cd patent-research-agent
bash scripts/setup.sh
```

`setup.sh` creates `.venv`, installs the package, builds the UI if Node.js and pnpm are
present (otherwise it uses the built UI in `frontend/dist`), creates `.env.local` from
`.env.example` with owner-only permissions, and runs the doctor. Running it again is safe;
it never overwrites `.env.local`.

Fill in `.env.local`:

| Setting | Meaning |
|---|---|
| `PATENT_GPU_SSH` | **Required.** SSH login of the GPU server, e.g. `alice@10.0.0.5`. |
| `PATENT_PRIVATE_ENABLED`, `PATENT_GENERATION_TRUSTED` | **Required, set to 1** only after you approve storing private text on this computer and sending it to the server. |
| `OPENAI_API_KEY` | Optional. Enables the web-search source; the databases work without it. |
| `EPO_CONSUMER_KEY`, `EPO_CONSUMER_SECRET` | Optional worldwide EPO patent source. |
| `PATENT_APP_PORT` | App port, default 8000. |
| `PATENT_GPU`, `PATENT_GENERATION_GPU`, `PATENT_EMBEDDING_GPU` | GPU index; default `auto` = most free memory. |
| `PATENT_MODEL_CACHE`, `PATENT_MODEL_ENV`, `PATENT_REMOTE_DIR` | Where the server keeps weights, the vLLM environment, logs. |

`.env.local` is git-ignored. Never copy it into the repository or a chat.

## First setup on a new GPU server

```bash
bash scripts/gpu.sh connect    # type the password; SSH keeps one connection open
bash scripts/gpu.sh install    # creates ~/patent-models/venv with vLLM 0.32.0
bash scripts/gpu.sh download   # both models into the cache (needs ~17 GB free)
bash scripts/gpu.sh start      # starts both services and waits until they answer
bash scripts/doctor.sh         # should print "Result: READY"
```

`install` and `download` are skipped automatically when an existing environment or cache
is found. The server script looks for weights in `PATENT_MODEL_CACHE`,
`~/patent-models/hf-cache`, `/dev/shm/patent-models`, `/dev/shm/patent-generation-models`
and `~/.cache/huggingface/hub`, and for vLLM in `PATENT_MODEL_ENV`,
`~/patent-models/venv` and `~/miniconda3/envs/patent-agent`. `download` writes to
`PATENT_MODEL_CACHE` or the first of those folders with 20 GB free.

`start` chooses the GPU with the most free memory (unless `PATENT_GPU` is set), runs
vLLM offline (`HF_HUB_OFFLINE=1`), without request or output logging, and adopts a service
that is already running on the same port instead of starting a second one. Check the GPU
allocation rules of your lab before choosing a GPU.

## Every day

```bash
bash scripts/gpu.sh connect    # once after the computer wakes or the network changes
bash scripts/gpu.sh status     # tunnel, both services, weights, GPU memory
bash scripts/start.sh          # app at http://127.0.0.1:8000; Ctrl+C stops it
```

Other commands: `bash scripts/gpu.sh stop|restart|logs [generation|embedding]`,
`disconnect`, and `shell` (an interactive shell on the server through the same connection).

## Moving

- **To another computer:** clone, `bash scripts/setup.sh`, copy your settings into the new
  `.env.local` by hand. To keep past runs, copy `artifacts/private` with its permissions
  (`rsync -a`); it contains your invention texts, so treat it like the originals.
- **To another GPU server:** change `PATENT_GPU_SSH` (and the cache or GPU settings if the
  defaults do not fit), then `disconnect`, `connect`, `install`, `download`, `start`.
  Nothing on this computer changes. Stop the old services with `bash scripts/gpu.sh stop`
  before switching if you no longer need them.
- **After a server reboot:** a cache in `/dev/shm` is erased. Run `download` again, or set
  `PATENT_MODEL_CACHE` to a disk folder once and download there. Then `start`.

## Without the scripts

The scripts only wrap these commands, for a server where you prefer to run them yourself:

```bash
# on the server (replace the GPU index and cache)
CUDA_VISIBLE_DEVICES=0 HF_HUB_OFFLINE=1 HF_HUB_CACHE=<cache> VLLM_USE_FLASHINFER_SAMPLER=0 \
  vllm serve Qwen/Qwen3-4B-Instruct-2507 --host 127.0.0.1 --port 8003 \
  --gpu-memory-utilization 0.65 --max-model-len 16384 --enforce-eager \
  --no-enable-log-requests --no-enable-log-outputs --disable-uvicorn-access-log
CUDA_VISIBLE_DEVICES=0 HF_HUB_OFFLINE=1 HF_HUB_CACHE=<cache> \
  vllm serve Qwen/Qwen3-Embedding-4B --runner pooling --host 127.0.0.1 --port 8001 \
  --gpu-memory-utilization 0.25 --max-model-len 4096 \
  --no-enable-log-requests --disable-uvicorn-access-log
# on this computer
ssh -N -L 127.0.0.1:8003:127.0.0.1:8003 -L 127.0.0.1:8002:127.0.0.1:8001 <user>@<server>
```

When both services share one 24 GB GPU, keep the two memory fractions below 0.9 together.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Doctor: `Generation model` or `Embedding model` FAIL | `bash scripts/gpu.sh status`, then `connect` or `start`. |
| `start` reports weights missing | `bash scripts/gpu.sh download` (after a reboot of a `/dev/shm` cache). |
| `start` times out | `bash scripts/gpu.sh logs generation`; usually too little free GPU memory: set `PATENT_GPU` to another card. |
| `connect`: port already in use | An older tunnel runs: `lsof -nP -iTCP:8003 -sTCP:LISTEN`, close it, connect again. |
| Doctor: UI build older than sources | `pnpm --dir frontend build` (needs Node.js 22.12+ and pnpm). |
| App says private mode not approved | Set both trust flags to 1 in `.env.local`, restart `scripts/start.sh`. |
| Web source fails, databases work | Add `OPENAI_API_KEY`, or untick OpenAI Web Search. |
