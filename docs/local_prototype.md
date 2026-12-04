# Local invention prototype

The Mac runs the existing app, BM25 and local storage. A separate generative
Qwen3-4B-Instruct-2507 service runs on the authorized RTX 4090 server, reached through SSH.
Qwen3-Embedding-4B remains separate and is not a generation substitute. No external
LLM API or automatic fallback is used. This is a small technical research prototype,
not a legal assessment or a production confidentiality guarantee.

## Start

The deployment inspected the supplied server before starting any GPU task. The
existing generative model cache and `patent-agent` Conda environment were reused;
the initial 0.6B model produced unsupported comparisons and failed manual review.
The official Qwen3-4B-Instruct-2507 weights were then downloaded; the existing
Conda environment was reused. No embedding process was running
at inspection; its cached model and environment were preserved. GPU 5 was idle and is now allocated 65% of its 24 GB VRAM to generation.
The root disk had only about 3 GB free and the large disk was not writable by
this account. To avoid filling the root disk, the 7.6 GB model cache is stored
in `/dev/shm/patent-generation-models` (126 GB available tmpfs, 240 GB available
RAM at inspection). **This cache disappears after a server reboot**. For durable
deployment, provide an authorized writable disk with at least 9 GB free and set
`PATENT_MODEL_CACHE` to it. This is the remaining deployment limitation.

On the GPU server, **only if the service is not already running**, run the deployed
`~/patent-generation/serve_generation.sh` (a copy of `scripts/serve_generation.sh`):

```bash
umask 077
mkdir -p ~/patent-generation
PATENT_GENERATION_GPU=5 nohup bash ~/patent-generation/serve_generation.sh \
  > ~/patent-generation/service.log 2>&1 < /dev/null &
echo $! > ~/patent-generation/service.pid
```

Check current GPU allocation before restarting; do not stop unrelated services.
The script requires the downloaded cache and existing environment. After a reboot,
repopulate the RAM cache (or use an approved persistent disk):

```bash
mkdir -p -m 700 /dev/shm/patent-generation-models
HF_HUB_CACHE=/dev/shm/patent-generation-models \
  ~/miniconda3/envs/patent-agent/bin/python -c \
  "from huggingface_hub import snapshot_download; snapshot_download('Qwen/Qwen3-4B-Instruct-2507')"
```

The root disk and existing embedding cache are not used for the new weights. It binds only
`127.0.0.1:8003`, disables request/output/access logs, and disables FlashInfer
sampling because the installed CUDA compiler rejects its build flags. The simpler
eager path avoids a new CUDA/toolchain installation. The script targets the
installed vLLM 0.32.0 flags. SSH credentials are never stored in this repository.

On the Mac, keep this tunnel running (enter the SSH password interactively):

```bash
ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -L 127.0.0.1:8003:127.0.0.1:8003 interns2026@172.24.32.217
```

In a second Mac terminal, from the repository root:

```bash
source .venv/bin/activate
export PATENT_GENERATION_URL=http://127.0.0.1:8003/v1
export PATENT_GENERATION_MODEL=Qwen/Qwen3-4B-Instruct-2507
# Set only after approving the local disk and remote model server for raw input.
export PATENT_PRIVATE_ENABLED=1
export PATENT_GENERATION_TRUSTED=1
python scripts/check_local_prototype.py
# First setup or after frontend edits only:
pnpm --dir frontend build
bash scripts/start_local_prototype.sh
```

If the app-bundled Node rejects a native Rollup binary with a Team ID signature
error, use an installed standalone Node on PATH. The verified runtime here was
`~/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node`.
No dependency lockfile change is required. `.env.example` is documentation;
variables must be exported explicitly.

The preflight prints trust flags, the exact configured model and loopback URL,
UI build status, and application availability. Missing trust flags, missing
model configuration, unreachable/mismatched model or a missing UI build exits 2.
An app shown as STOPPED is normal before launch. The standalone check exits 2
for missing model/trust/build prerequisites. The launcher still permits saved-report
and offline UI access when only model/trust configuration is unavailable; private
model operations remain blocked, with repair instructions in the UI. The launcher never opens SSH,
changes a GPU, downloads a model, or substitutes an embedding/external model.
Run one worker only; an existing identified app is reused by the launcher. Stop
with Ctrl+C and repeat the launcher to restart. New task cancellation and
evidence-only generation retries are described in
[the reliability guide](prototype_reliability.md).
`diagnose_generation.py --call-public-example` remains available for an optional
real chat check; `/models` discovery alone does not verify chat generation.

Interactive SSH authentication succeeded at closeout. The existing tunnel and
model discovery also succeeded. Read-only inspection found `/mnt/biometrics`
(`/dev/sda`, ext4) with about 998 GB free, but its ACL does not grant
`interns2026` traversal or write access. Home is on the root filesystem with only
about 2.4 GB free. No safe writable persistent path is currently available.
An administrator must provide an account-writable directory on the large disk
and traversal access to it (for example `/mnt/biometrics/interns2026/patent-generation-models`);
that example path has not been created or granted. No ACLs or GPU jobs were changed. After server reboot: authenticate to SSH, inspect GPU
allocation and disk space, restore the same model cache with the command above,
start the same service only on an authorized available GPU, then recreate the
tunnel and rerun preflight. A persistent cache needs an explicitly authorized
writable directory with **at least 9 GB free**. Set `PATENT_MODEL_CACHE` when
starting the service after copying/downloading the same model there and checking
`/v1/models` plus real generation. Do not put the 7.6 GB weights on the nearly
full root filesystem. No persistent migration is claimed.

## Demo in the existing UI

1. Open <http://127.0.0.1:8000>, select **Online research**, then expand
   **Local invention → approved search → comparison report**.
2. Enter a fictional insulin delivery patch with glucose feedback, a low-glucose
   pump cutoff, user-confirmed adjustment of scheduled basal delivery after a local
   time-zone change, and a removable phase-change reservoir cooling sleeve.
3. Select **Prepare with local model**. Review its technical features and suggested
   queries. This operation sends raw invention text only to the trusted SSH model.
4. Edit the outbound queries to `insulin delivery` and `insulin pump`, one per
   line. Keep Europe PMC papers and patents selected. The minimal form uses one
   page, three results per query/source, no date filter, and local BM25.
5. Select **Review exact disclosure plan**, inspect the queries, recipients and
   settings, check approval, and select **Approve and run**. Editing queries or
   recipients discards approval and requires another review. No search occurs
   during model preparation or review.
6. Inspect the exact evidence passages, scope labels and **Feature evidence coverage**.
   Every model-proposed feature has `related_evidence` or `insufficient_evidence`,
   an explanation and exact citations where related evidence is claimed. This is
   model judgment, not verified equivalence. Comparisons are limited to obtained
   excerpts; a patent abstract does not establish full patent content. Open **View and download
   private report** for Markdown and JSON. The browser URL retains an opaque run
   ID; reopen it after restart to load the saved report. Downloaded reports include
   the original invention and must be treated as private.

The existing public/offline workflows remain available. Their public-content
requirements still apply: use the dedicated local invention workflow for raw
invention text. Europe PMC PAT is a historical biomedical patent collection, not
worldwide patent coverage. It generally supplies abstracts. Accessible open-access
paper bodies are fetched; body failures retain and label the abstract. Broader
EPO OPS access requires `EPO_CONSUMER_KEY` and `EPO_CONSUMER_SECRET` from an
approved account; it is optional for this minimal demonstration.

## Reproduce real acceptance

With the same exports and tunnel, run:

```bash
python scripts/run_local_prototype.py --approve-demo-disclosure
```

This explicitly authorizes the fixed fictional demo's public queries and sources.
It calls the real local model for both feature/query preparation and evidence-based
analysis, and real Europe PMC paper/patent APIs. Its suggestions are edited to two
fixed reviewed queries. It captures HTTP destinations, headers and bodies, asserts
no external request precedes approval, and rejects the original invention/canary
in external traffic. A summary goes to `artifacts/private/acceptance.json`.
Use `--library` to regenerate from the already acquired real snapshots with no
external requests. This records library provenance and is not a new live search.
Only a generated, quote-checked report containing real paper and patent results
passes; an evidence-only/failed-generation report fails acceptance. Fixtures are
used only in isolated regression tests, never as acceptance evidence.

## Storage, approval and limits

- `artifacts/private/drafts/<UUID>.json` stores raw invention, model features,
  proposed queries, reviewed envelope, digest and one-shot run reservation.
  The private root/drafts directories use 0700; draft and report files use 0600.
  Generated reports and fetched materials stay below this protected root and do
  not enter the public history/library. This is account-level access control,
  not encryption. The user approved this Mac location. Disk encryption, backups,
  shared-account policy, retention and downloaded-file permissions remain local
  operating responsibilities.
- Each review has a fresh revision ID and SHA-256 of the canonical envelope.
  The run endpoint accepts only the revision, digest, explicit approval and an
  opaque run ID; it cannot accept replacement queries or recipients. A new review
  invalidates the old one. The worker reloads the stored envelope immediately
  before search. Search adapters receive only approved query text and fixed
  provider parameters. Approval includes bounded fetches of provider-returned
  documents from the selected provider. Original text is used for local BM25
  and trusted model comparison only.
- Reserved runs are never automatically resent, including after restart or a
  timeout. A completed private report reopens by its run URL; new jobs also appear in
  the dedicated Private research history with state and creation time. If a request is
  interrupted before report publication, inspect the draft's `run_id` and saved
  files; create a new draft and explicitly approve a new run to retry. New UI jobs have durable journals, cooperative cancellation and evidence
  checkpoints. Model generation can be retried as a separate immutable version
  from saved evidence, without another external search. Interrupted search is
  never automatically resumed; start a new draft and approve a new search if
  substantive saved material is unavailable. Run one API worker. See
  [task recovery details](prototype_reliability.md). Do not edit the private store
  while a job runs.
- Model and retrieved content are untrusted data, with no tool execution. A
  suggestion can disclose sensitive combinations; user review authorizes that
  disclosure and does not prove anonymization. Raw data goes to the trusted model
  server, which must remain authorized and configured without prompt logging.
- Reports contain local-model technical features, source metadata, source-reported
  findings, similarities/differences labeled as comparisons, evidence gaps and
  exact quoted references. Citation validation checks saved IDs and quote spans;
  it does not prove entailment. The 4B model is intentionally modest; manual review
  is required and incorrect analysis is possible. Constrained decoding selects exact saved quote options for each evidence ID.
  Invalid model JSON, incomplete completions and invented quotations fail validation; no fabricated analysis is
  substituted. A separate real model call assesses every proposed technical feature against the
  same saved evidence; its citations are also checked. Failure makes the run
  incomplete rather than substituting handwritten coverage. At most eight
  1,000-character excerpts reach each generation call.
- This prototype does not protect against a compromised Mac/server, malicious
  local accounts, operating-system crash dumps, arbitrary proxies installed
  outside the app, or deliberate manual copying into the public workflow.
  Application HTTP clients disable environment proxies and redirects. Error
  responses omit submitted text. Start the API with access logs disabled.

## Tests

```bash
python -m unittest discover -s tests -v
cd frontend
pnpm test
pnpm build
```

The disclosure tests capture outbound HTTP and error logs with original/model
canaries, cover no-approval/no-egress, changed queries/recipients/parameters,
restart, one-shot reservation, invalid payloads, provider failures, and exact
source scope/quote handling. They are regression evidence for these code paths,
not a universal confidentiality certification.

Actual run IDs, source counts, main-claim review, test results and known gaps are
recorded in [the validation record](local_prototype_validation.md).
