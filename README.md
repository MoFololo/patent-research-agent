# Patent Research Agent

An experimental, privacy-conscious research system for supporting patent and
prior-art analysis. The long-term goal is to research public patents and papers
without disclosing a user's confidential invention details to unapproved
third-party services, then produce the final report in a trusted environment.

The repository currently implements only the embedding access layer. It is not
yet a complete patent-writing or retrieval-augmented generation system.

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

## Not Yet Implemented

- Patent or paper collection
- Document normalization and chunking
- Vector indexing or Top-K retrieval
- Retrieval evaluation or BM25 comparison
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

The client has no third-party Python runtime dependencies.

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

## Repository Layout

```text
environment.yml
scripts/
  smoke_test_embeddings.py
src/patent_agent/
  embedding_client.py
tests/
  test_embedding_client.py
HANDOFF.md
```

The `finite-lifespan-nn/` directory is an unrelated local research project and
is intentionally excluded through `.gitignore`.

## Recommended Next Milestone

Build a small, public-data retrieval benchmark before introducing FAISS or a
generative model:

1. Collect 30-50 public patent titles and abstracts with stable source metadata.
2. Create 10-15 labeled research queries using no confidential material.
3. Embed documents and queries with the existing client.
4. Rank documents using exact cosine similarity with NumPy.
5. Report Recall@1, Recall@5, MRR, latency, and qualitative failure cases.
6. Compare the results against a BM25 baseline.

This milestone will determine whether the embedding model provides enough
retrieval value to justify a larger RAG implementation.
