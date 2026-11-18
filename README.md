# Patent Research Agent

A privacy-conscious semester MVP for retrieving public patent candidates from a
local corpus, locating exact source excerpts, and producing traceable Markdown
and JSON reports. Outputs are unverified retrieval candidates for human judgment,
not prior-art, validity, infringement or patentability determinations.

**Current default: offline BM25 + `--verification-mode off`.** No verifier is
constructed or called in this mode. Confidential inventions must not be entered.
The optional lexical verifier is an experimental diagnostic and rejected every
positive pair in the frozen PatentMatch experiment.

See the [final project report](docs/final_project.md) for scope, architecture,
results, failed verification experiment, reproducibility and limitations. Three
[tracked example reports](examples/final_mvp/README.md) make the final output
reviewable without relying on ignored local artifacts. The battery report retains
its rank-4 marine-maintenance false positive (only `management` matches), recorded
in the example manifest and final report; candidate counts are not accuracy claims.

```bash
conda activate patent-agent-client
python scripts/run_demo_cases.py
```

This generates three fixed public-query reports under unique names in `artifacts/`,
without network, GPU, models or benchmark labels. To choose names, append
`--output-prefix artifacts/my_final_demo`; existing files are refused.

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
- Privacy filtering for externally submitted research queries
- External web-research integration
- Local generative model for analysis and report writing
- Generative patent analysis and report writing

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

## GPU Embedding Service

On the authorized GPU server:

```bash
conda activate patent-agent
CUDA_VISIBLE_DEVICES=<approved-gpu-index> \
  vllm serve Qwen/Qwen3-Embedding-4B \
  --runner pooling \
  --host 127.0.0.1 \
  --port 8001 \
  --max-model-len 4096 \
  --gpu-memory-utilization 0.5
```

GPU selection and use must follow the lab's current authorization and resource
allocation rules.

## SSH Tunnel

On the MacBook:

```bash
ssh -N \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -L 8002:127.0.0.1:8001 \
  <ssh-user>@<gpu-host>
```

The host address may require the campus network or VPN and may change.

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

## Recommended Next Milestone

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

**73 tests passed (November 17 MVP acceptance).** Historical results: On 12 pilot queries, the primary instructed embedding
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
