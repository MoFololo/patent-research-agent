# Patent Research Agent

Describe an invention, approve the search queries once, and get the original documents
and a cited comparison report. Your invention text goes only to your own model server;
the web and the databases receive only the short queries you approve.

## Quick start (macOS / Linux)

You need Python 3.11+ on this computer and SSH access to a GPU server with an NVIDIA
GPU (about 17 GB of weights, two models). Node.js is optional: the built UI is included.

```bash
git clone <repository-url> patent-research-agent && cd patent-research-agent
bash scripts/setup.sh          # Python environment, UI, and a private .env.local
```

Open `.env.local` and fill in the lines marked REQUIRED: the server login
(`PATENT_GPU_SSH`), and `PATENT_PRIVATE_ENABLED=1` / `PATENT_GENERATION_TRUSTED=1` once you
approve this computer and the server for private text. Add `OPENAI_API_KEY` for web search
(optional; the databases work without it). Then:

```bash
bash scripts/gpu.sh connect    # type the server password; it is never stored
bash scripts/gpu.sh install    # first time only: vLLM environment on the server
bash scripts/gpu.sh download   # first time only: model weights on the server
bash scripts/gpu.sh start      # starts both models on the freest GPU
bash scripts/start.sh          # the app, at http://127.0.0.1:8000
```

`bash scripts/doctor.sh` checks everything and prints the command that fixes each problem.
`bash scripts/gpu.sh status` shows the tunnel, the GPUs and both models. Moving to another
computer or server is the same five steps: see [setup and migration](docs/setup_and_migration.md).

## Tutorial: from an idea to a cited report

```mermaid
flowchart LR
  A[Your idea] --> B[Local model<br/>lists features<br/>and queries] --> C[You approve<br/>what is sent] --> D[Web and databases<br/>searched in parallel]
  D --> E[Originals<br/>downloaded] --> F[Evidence<br/>selected] --> G[Cited report<br/>+ support check] --> H[Check the<br/>original page]
  H -. new queries .-> B
```

The screenshots follow one real run with a fictional idea: a cooling sleeve for an insulin pump.

### 1. Describe the invention

**Invention search** is the first page. The right-hand panel says whether the models and
web search are ready, and how to fix anything that is not. Type the idea and choose
**Prepare with local model**.

![The invention search page with the readiness panel](docs/tutorial/01-describe.jpg)

### 2. Check the features and queries

The local model lists the technical features and proposes short English queries, one per
line. Edit them and choose the sources, then **Review exact disclosure plan**.

![Features, editable queries and the sources](docs/tutorial/02-queries.jpg)

### 3. Approve once

The plan lists exactly what each service receives. Tick the approval and choose
**Approve and run**. Nothing is searched before this.

![The plan and the approval checkbox](docs/tutorial/03-approve.jpg)

### 4. Wait for the report

All sources are searched at the same time and up to four documents download at once. The
stage list shows progress; you can cancel at any time. A run takes about three minutes.
When it finishes, the page says how many statements the support check found supported.

![A finished run with its stages and the support check summary](docs/tutorial/04-finished.jpg)

### 5. See what each source returned

The table lists each source and query, and below it every document found. Where the PDF
could be saved, **Download original** gives you the file. If a publisher refuses the
download, the app tries Google Patents (for patents) and the open-access copy listed by
OpenAlex (for papers).

![Results per source and query](docs/tutorial/05-channels.jpg)

### 6. Read the report

**View and download private report** opens it; save it as Markdown or JSON. Every
statement cites a passage such as **E4**, followed by the support check: a second model
reading that says whether the quote supports, partly supports or does not support it.
Read the quotes marked "not supported" first.

![Findings with citations and support-check notes](docs/tutorial/06-report.jpg)

### 7. Check the original page

Each passage links to the original source and to the saved PDF at the cited page. The app
proves that each quote is in the saved text; whether it means what the statement says is
for you to judge. **Earlier runs** on the right reopens any past run.

![Evidence passages with links to the saved PDF page](docs/tutorial/07-evidence.jpg)

### If something goes wrong

- Run `bash scripts/doctor.sh`. Every problem line ends with the command that fixes it.
- **Models unreachable:** `bash scripts/gpu.sh status`, then `connect` (tunnel closed) or
  `start` (model stopped). After a server reboot, also `download` if the weights were in `/dev/shm`.
- **Port 8000 in use:** set `PATENT_APP_PORT` in `.env.local`. `scripts/start.sh` reuses an
  app that is already running; stop it with Ctrl+C to load new settings.
- **Report wrong but sources fine:** **Regenerate from saved evidence (no search)**.

More detail: [setup and migration](docs/setup_and_migration.md),
[search behaviour and limits](docs/dual_search.md),
[models and tunnel](docs/local_prototype.md),
[task recovery](docs/prototype_reliability.md).

## About the project

A privacy-conscious semester MVP for retrieving public patent candidates from a
local corpus, locating exact source excerpts, and producing traceable Markdown
and JSON reports. Outputs are unverified retrieval candidates for human judgment,
not prior-art, validity, infringement or patentability determinations.

**Offline workflow default: BM25 + `--verification-mode off`.** No verifier is
constructed or called in that mode. Confidential inventions must not be entered
in the offline/public forms; use only the **Invention search** page.
The optional lexical verifier is an experimental diagnostic and rejected every
positive pair in the frozen PatentMatch experiment.

See the [final project report](docs/final_project.md) for scope, architecture,
results, failed verification experiment, reproducibility and limitations. Three
[tracked example reports](examples/final_mvp/README.md) make the final output
reviewable without relying on ignored local artifacts. The battery report retains
its rank-4 marine-maintenance false positive (only `management` matches), recorded
in the example manifest and final report; candidate counts are not accuracy claims.

## Other pages of the app

**Public online search** searches public or fictional text only. **Offline corpus**
ranks a local public corpus with BM25 and needs no model or network. Both are reachable
from the top bar after `bash scripts/start.sh`. To rebuild the UI after changing
`frontend/src` (needs Node.js 22.12+ and pnpm): `pnpm --dir frontend install --frozen-lockfile && pnpm --dir frontend build`.
The doctor warns when the built UI is older than its sources.
See the [web workbench guide](docs/web_workbench.md) for details, or use the CLI below.

## Install and run the offline MVP

From the cloned repository root, use Python 3.11 or newer (tested with 3.12):

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
patent-research --help
patent-research demo --output-prefix artifacts/my_demo
patent-research research \
  --query "battery thermal management during charging" \
  --data-dir data/public_patents_v2/pilot \
  --retriever bm25 --verification-mode off \
  --json-output artifacts/my_query.json \
  --markdown-output artifacts/my_query.md
```

Dependency installation may need a package index or pre-cached wheels. Once
installed, BM25 and all three demonstrations require **no network, GPU or model
service**. The only runtime dependency is NumPy. Existing Conda users can activate
`patent-agent-client` and install with `python -m pip install .` instead.

Run commands from the clone root: data defaults to `data/public_patents_v2/pilot`,
and outputs/cache must be distinct files inside the current directory's
`artifacts/`. The wheel contains Python code, not the public data or examples.
Outside the clone, supply `--data-dir` pointing to the public dataset; missing
metadata or patent records produces a dataset error. Do not enter confidential
queries. The fixed demo uses BM25 with verification off and does not read labels.

A demo writes six files: JSON and Markdown for battery, video and security. Each
has 20 patent candidates and 5 unverified passages on this pilot; these are not
five validated pieces of evidence. Omit `--output-prefix` for a fresh random
prefix, or use `artifacts/my_demo_retry` on a second run. Existing paths are
always refused. The original script commands remain compatible when run from
**the repository root**; Python imports remain compatible too. Unlike older
script versions, neither wrapper anchors default paths to its source location.
When invoking either script from another directory, explicitly pass `--data-dir`;
output and cache paths still must be inside that working directory's `artifacts/`.
The installed wheel contains program code, not demo data. For example, from the
repository root:

```bash
python scripts/run_demo_cases.py --output-prefix artifacts/legacy_demo
python scripts/run_public_research.py --query "battery thermal management during charging" \
  --json-output artifacts/legacy_query.json --markdown-output artifacts/legacy_query.md
python -m unittest discover -s tests -v
```

### Output reliability and errors

All report strings are generated in memory before writing. Complete same-directory
temporary files are published using hard links that fail if the destination
already exists, including a race after preflight. A single report pair or all six
demo files form one rollback batch: handled write failures remove this call's
files and temporary files, preserve existing/concurrently created files, and
leave reusable embedding caches intact. New output names permit retry. If rollback
cleanup itself fails, exit code 4 includes the fixed warning: "output may be
incomplete; inspect the output directory before retrying". This does not expose
the underlying exception or private paths and does not promise automatic recovery.

Files become visible individually, not as one filesystem transaction. Hard-link
support is required. Power loss/SIGKILL, hostile directory replacement or loss of
cleanup permissions cannot guarantee rollback; inspect the output directory in
those cases. This is not crash-recovery journaling. Cache access remains
single-writer. CLI errors omit exception bodies, private paths, query text,
source excerpts and vectors.

| Exit | Category | Action |
| ---: | --- | --- |
| 0 | success | Inspect unverified candidates and their sources. |
| 1 | internal | Unexpected failure; retry with new output names or report the category. |
| 2 | configuration | Check arguments and `--help`. |
| 3 | dataset | Check public JSON/JSONL files or supply `--data-dir`. |
| 4 | output | Choose unused names/prefix inside `artifacts/`; check permissions. |
| 5 | cache | Supply a new `--cache` path; preserve the existing cache. |
| 6 | embedding | Check the loopback service or SSH tunnel; BM25 is independent. |

Embedding is optional: select `--retriever embedding` with an authorized local
service/tunnel and a compatible `--cache`. No silent fallback or automatic cache
deletion occurs. Lexical verification is also optional and experimental.

### Delivery validation

Current regression: **145 Python tests and 21 UI tests pass** (`python -m unittest discover -s tests`, `pnpm --dir frontend test`), including the reliability tests.
Independent subprocesses with `PYTHONHASHSEED=1` and `98765` produce byte-identical
JSON and Markdown for all three cases. BM25 deduplicates query tokens in their
original order; score ties retain original document order. This guarantee covers
the same inputs/runtime, not arbitrary Python/NumPy/platform versions.

A fully independent temporary venv (without `--system-site-packages`) was verified
on macOS arm64 with Python 3.12.15 and NumPy 2.5.5. Python environment variables
were cleared; installation/provenance checks used isolated Python mode (`-I`).
`sys.executable` and `sys.prefix` identified the temporary venv, and NumPy and
`patent_agent` loaded from its site-packages, not the checkout or old environment.
As usual for venv, the base interpreter supplies the standard library.

The first sandboxed build could not resolve the package source. An authorized
retry fetched the declared build/runtime dependencies from PyPI, built the wheel,
and installed from local wheels with `--no-index`. Installed CLI help, three
demos, a single query, overwrite refusal, new-prefix retry and missing-data
classification passed outside the source directory, using explicit public data.
A network-denial audit hook was verified active during those runtime checks.
No global/Conda packages were changed; no models or GPU services were used.
This validates this platform/runtime, not every supported OS or dependency version.

## Optional Embedding Architecture

```text
MacBook
  -> Python EmbeddingClient
  -> http://127.0.0.1:8002/v1
  -> SSH tunnel
  -> GPU server http://127.0.0.1:8001/v1
  -> vLLM
  -> Qwen/Qwen3-Embedding-4B
  -> 2,560-dimensional embeddings
```

The client accepts loopback endpoints only, ignores HTTP proxy environment
variables, rejects redirects, validates response structure and dimensions, and
does not log input text or vector values.

## Implemented

- Qwen3-Embedding-4B served with vLLM on an RTX 4090
- SSH-tunneled access from a MacBook
- Model health checks
- Single-input and batch embedding requests
- Timeout, retry, HTTP error, JSON, index, dimension, and finite-value checks
- Dependency-free Python client using the standard library
- Unit tests with an in-memory mocked transport
- Live smoke test confirming 2,560-dimensional single and batch outputs
- Public benchmark with 30 patent titles and abstracts, stable source metadata,
  and 10 manually labeled retrieval queries
- Batched document and query embedding
- Exact NumPy cosine-similarity ranking with Top-1 and Top-5 results
- Recall@5, nDCG@5, MRR, latency, and human-readable result reporting
- Dependency-free Okapi BM25 baseline and side-by-side comparison
- Fixed-constant Reciprocal Rank Fusion over complete BM25 and embedding ranks
- 108 pooled, graded relevance judgments with written rationales
- Query-instruction and document-representation experiments
- A separate benchmark v2 protocol with immutable-v1 checks, blind three-system
  pooling, hard-negative labels, bootstrap confidence intervals, domain slices,
  query win/loss counts, failure types, and inter-annotator agreement
- A completed 60-patent, 12-query, six-domain workflow pilot with 177 primary
  judgments and a blinded 48-pair audit; its results remain diagnostic

## Not Yet Implemented

- Validated weighted or learned hybrid retrieval beyond fixed RRF
- Reliable semantic anonymization (review authorizes disclosure; it does not prove redaction)
- Live validation of credential-gated worldwide EPO OPS search
- Persistent disk space for the generation weights (current server cache is in RAM)
- Expert-validated technical/legal interpretation

## Safety Boundaries

- Use public or fictional text for development and testing.
- Do not send confidential invention details to external APIs or search tools.
- Do not assume that a shared GPU server is approved for confidential data.
- Keep the vLLM endpoint bound to the server loopback interface.
- Access the service through an SSH tunnel rather than exposing it publicly.
- Do not log prompts, source documents, embeddings, or generated reports that
  may contain confidential information.

## Environment Setup

Create the local client environment with Conda:

```bash
conda env create -f environment.yml
conda activate patent-agent-client
```

The embedding HTTP client has no third-party Python runtime dependencies. The
retrieval layer uses NumPy for vector operations.

## GPU model services and SSH tunnel

`bash scripts/gpu.sh` manages both: `connect` opens one SSH connection that forwards local
port 8003 (generation) and 8002 (embedding) to the server, and `start` / `stop` / `status`
/ `logs` run vLLM on the server, bound to 127.0.0.1 only. It picks the GPU with the most
free memory unless `PATENT_GPU` is set. GPU use must follow the lab's current authorization
rules. Manual commands and every setting are in [setup and migration](docs/setup_and_migration.md).

## Verification

Run the unit tests:

```bash
conda run -n patent-agent-client \
  python -m unittest discover -s tests -v
```

With the remote service and SSH tunnel running, execute the live smoke test:

```bash
conda activate patent-agent-client
python scripts/smoke_test_embeddings.py
```

Expected summary:

```text
SMOKE TEST PASSED
single_dimension=2560
batch_count=2
batch_dimensions=[2560, 2560]
```

Only public or fictional strings are used by the smoke test.

Run the retrieval evaluation:

```bash
conda run -n patent-agent-client \
  python scripts/evaluate_retrieval.py --query-mode plain --batch-size 16
conda run -n patent-agent-client \
  python scripts/evaluate_retrieval.py --query-mode instruction --batch-size 16
```

The command prints aggregate metrics and per-query Top-5 results. It also writes
the complete machine-readable report to
`artifacts/public_patent_evaluation.json`. See
`docs/retrieval_baseline.md` for the verified baseline and manual review.

Run BM25 and compare both systems against the pooled graded judgments:

```bash
conda run -n patent-agent-client python scripts/evaluate_bm25.py
conda run -n patent-agent-client python scripts/compare_retrieval.py
```

The three primary metrics are complementary: Recall@5 measures coverage,
nDCG@5 measures graded relevance and ranking quality, and MRR measures the
position of the first relevant result. None replaces the others.

The verified comparison is:

| System | Recall@5 | Recall@10 | nDCG@5 | nDCG@10 | MRR |
| --- | ---: | ---: | ---: | ---: | ---: |
| BM25 | 0.5205 | 0.7824 | 0.7622 | 0.7977 | 0.9000 |
| Plain embedding | 0.6238 | 0.7929 | 0.8766 | 0.8852 | 1.0000 |
| **Instructed embedding** | **0.6984** | **0.9014** | **0.9734** | **0.9513** | **1.0000** |
| RRF with plain embedding | 0.6256 | 0.8058 | 0.8798 | 0.8854 | 0.9500 |
| RRF with instructed embedding | 0.6298 | 0.8843 | 0.8834 | 0.9089 | 0.9500 |

The labels are pooled title-and-abstract judgments for retrieval evaluation,
not legal prior-art determinations. Capacity-Normalized Recall@5 is not used as
a primary metric. Top-5 emphasizes front-page quality; Top-10 provides a wider
coverage view. This benchmark has only 30 patents and 10 queries, so its results
must not be treated as representative of a real patent collection.

## Repository Layout

```text
pyproject.toml
environment.yml
scripts/
  run_public_research.py
  run_demo_cases.py
  evaluate_two_stage.py
  import_patentmatch_subset.py
  evaluate_bm25.py
  evaluate_retrieval.py
data/public_patents/
data/public_patents_v2/pilot/
  patents.jsonl
  queries.jsonl
  judgments.jsonl
  audit_judgments.jsonl
  audit_adjudications.jsonl
data/patentmatch_small/
  metadata.json
  pairs.jsonl
src/patent_agent/
  bm25.py
  cli.py
  errors.py
  output.py
  reporting.py
  report_types.py
  documents.py
  embedding_cache.py
  embedding_client.py
  patentmatch.py
  research.py
  research_evaluation.py
  retrieval.py
  rrf.py
  staged_retrieval.py
  verification.py
tests/
  test_delivery_reliability.py
  test_final_mvp.py
  test_two_stage_research.py
  test_patentmatch_evaluation.py
  ...
docs/
  final_project.md
  public_research.md
  benchmark_v2.md
  benchmark_v2_pilot.md
  retrieval_baseline.md
examples/final_mvp/
  README.md
  manifest.json
  battery.md
  video.md
  security.md
HANDOFF.md
```

The `finite-lifespan-nn/` directory is an unrelated local research project and
is intentionally excluded through `.gitignore`.

## Historical semester milestone

The following describes the earlier semester freeze; current continuation and
remaining work are in [online research](docs/online_research.md).

Complete the final demonstration and project report. Keep benchmark, blind audit,
adjudication and PatentMatch data frozen. No new verifier labels or tuning are
part of this milestone. Complex verification, professional annotation, semantic
reranking, external search, privacy query filtering and generative legal analysis
remain future work. The pilot did not meet the 0.70 agreement gate.

## Two-stage public research

Public/fictional query → **title + abstract patent retrieval (Top-20)** →
**body passage retrieval within candidate patents** → traceable candidate excerpts
→ JSON/Markdown report → human judgment. Title-only chunks never become passages.

```bash
conda activate patent-agent-client
python scripts/run_public_research.py \
  --query "battery thermal management during charging" \
  --data-dir data/public_patents_v2/pilot \
  --retriever bm25 --verification-mode off --candidate-k 20 --top-k 5 \
  --json-output artifacts/demo_battery.json \
  --markdown-output artifacts/demo_battery.md
python scripts/run_demo_cases.py
```

The three demo queries cover battery thermal management during charging, video
object detection/tracking, and secure authentication/encrypted network communication.
Each returns 20 patent candidates and 5 candidate passages on the frozen pilot.

BM25 works offline. Embedding uses instructed queries, the loopback client,
content-hash caching and exact cosine ranking; select `--retriever embedding
--cache artifacts/two_stage_embeddings.json` when the service is available.
Service failure produces a short error and does not affect BM25. Existing report
paths are refused. Defaults: 1,000-character windows, 150 overlap, one passage
per patent; `--candidate-k` controls patents and `--top-k` selected passages.

Schema 3 records `candidate_passages`, diagnostics, both stage ranks/scores,
source spans, raw excerpts, links and deterministic source hashes. Off mode marks
all candidates `not_verified` / `none`, returning `no_candidate_passages` if no
rankable body passages exist. Scores and matched terms explain ranking only.

`--verification-mode lexical` retains unchanged `lexical-facets-v1` as an
**experimental heuristic**, without professional validation. Its direct/partial/
rejected diagnostics have `experimental_heuristic: true`. Rejected passages never
enter the Markdown candidate list; no accepted passages yields `insufficient_evidence`.
Public-data declarations are required, not automatically verified for confidentiality.

### Evaluation and acceptance

```bash
python scripts/evaluate_two_stage.py --retriever bm25 \
  --instructed-rankings artifacts/v2_pilot_embedding_instructed.json \
  --output artifacts/two_stage_evaluation_recheck.json
python -m unittest discover -s tests -v
```

**145 Python tests pass (current regression).** Historical results: On 12 pilot queries, the primary instructed embedding
baseline (reused frozen patent rankings) scores Recall@5 **0.8150**, nDCG@5
**0.8927**, MRR **1.0000**. The new offline BM25 patent run scores **0.6463 /
0.6715 / 0.7986**. Original benchmark metrics/labels are untouched.

A real, frozen [PatentMatch subset](data/patentmatch_small/README.md) now contains
12 claims and 24 prior-art passage pairs with official archive/row hashes,
selection rules and CC-BY-4.0 attribution. BM25 passage Recall@5 is **0.9167** and
nDCG@5 **0.7207** before verification, but both are **0 after verification**.
Over all 288 query–passage pairs the rules yield **0 direct / 1 partial / 287
rejected**; the accepted pair is negative gold. This exposes a verifier limitation,
not a validated relevance filter. The frozen subset is for evaluation, not tuning.

The GPU endpoint is unavailable; new two-stage/PatentMatch embedding evaluation
has not run. `evaluate_two_stage.py` defaults to instructed embedding when the
service is restored. See [technical details and reproduction commands](docs/public_research.md)
for metric definitions, provenance, cache compatibility and limitations.
