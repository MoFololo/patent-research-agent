# Patent Research Agent

An experimental, privacy-conscious research system for supporting patent and
prior-art analysis. The long-term goal is to research public patents and papers
without disclosing a user's confidential invention details to unapproved
third-party services, then produce the final report in a trusted environment.

The repository currently implements the embedding access layer, a small public
patent benchmark, and exact cosine-similarity retrieval with evaluation. It is
not yet a complete patent-writing or retrieval-augmented generation system.

## Current Architecture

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
- A completed 60-patent, 12-query, six-domain workflow pilot with 177
  single-reviewer judgments; its results are diagnostic, not a formal benchmark

## Not Yet Implemented

- Document normalization and chunking
- Validated weighted or learned hybrid retrieval beyond fixed RRF
- Privacy filtering for externally submitted research queries
- External web-research integration
- Local generative model for analysis and report writing
- End-to-end patent report generation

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
CUDA_VISIBLE_DEVICES=4 \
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
  analyze_benchmark_v2.py
  build_benchmark_v2_pool.py
  collect_benchmark_v2_pilot.py
  compare_retrieval.py
  deblind_benchmark_v2_review.py
  collect_public_patents.py
  evaluate_bm25.py
  evaluate_retrieval.py
  experiment_retrieval_variants.py
  validate_benchmark_v2.py
  validate_benchmark_v2_pilot.py
  smoke_test_embeddings.py
data/public_patents/
  graded_judgments.jsonl
  graded_judgments_variants.jsonl
  metadata.json
  patents.jsonl
  queries.jsonl
data/public_patents_v2/
  README.md
  metadata.json
  pilot/
    README.md
    metadata.json
    patents.jsonl
    queries.jsonl
src/patent_agent/
  bm25.py
  embedding_client.py
  retrieval.py
  rrf.py
tests/
  test_bm25.py
  test_embedding_client.py
  test_public_patent_dataset.py
  test_retrieval.py
  test_rrf.py
docs/
  benchmark_v2.md
  benchmark_v2_pilot.md
  retrieval_baseline.md
HANDOFF.md
```

The `finite-lifespan-nn/` directory is an unrelated local research project and
is intentionally excluded through `.gitignore`.

## Recommended Next Milestone

Expand retrieval coverage before introducing FAISS or a generative model:

1. Use instructed queries with title-plus-abstract documents as the default.
2. Populate the frozen benchmark v2 protocol with 150–300 public patents and
   25–40 queries across 4–6 domains, then conduct blind pooled review.
3. Use the implemented bootstrap intervals and domain slices before tuning any
   hybrid weights.
4. Revisit hybrid retrieval only after the larger evaluation is stable.

This milestone will determine whether the embedding model provides enough
retrieval value to justify a larger RAG implementation.
