# Patent Research Agent — Project Handoff

**Last updated:** November 4, 2026 (America/New_York)
**Current phase:** The remote embedding access layer is implemented and
verified. Patent retrieval, privacy filtering, local report generation, and the
end-to-end agent are not yet implemented.

## 1. Project Goal

The project is intended to help research public patents and papers for a user's
potentially confidential invention and eventually generate a patent research
report.

The central safety requirement is that confidential invention details must not
be disclosed to unapproved external services. Running one component locally is
not sufficient by itself: remote GPU hosts, shared accounts, logs, storage,
network requests, and research queries all need an explicit trust boundary.

## 2. Confirmed Direction and Open Architecture Question

The following direction was communicated by Anudeep:

- A custom search retriever may not be necessary.
- ChatGPT or Claude may be used for web research.
- Final report writing should happen locally.
- The current requested technical component is an embedding model.

The exact role of the embedding model has not been confirmed. The leading
hypothesis is that it will support local semantic retrieval over public patent
and paper evidence returned by research tools. This remains a design
assumption, not an approved final architecture.

The current candidate architecture is:

```text
Confidential invention
  -> local generative model for decomposition and generalized queries
  -> privacy and disclosure gate
  -> external research using only approved, non-confidential queries
  -> public evidence with provenance and citations
  -> local embedding model and retrieval layer
  -> local generative model for analysis and report writing
  -> patent research report stored in a trusted environment
```

Changing confidential text into keywords does not automatically make it safe.
A unique combination of generalized features may still disclose the invention.

## 3. Implemented Components

### Remote embedding service

- Model: `Qwen/Qwen3-Embedding-4B`
- Serving framework: vLLM pooling/embedding mode
- Precision observed during deployment: BF16
- Configured model context limit: 4096 tokens
- Server binding: `127.0.0.1:8001`
- Previously deployed on an authorized NVIDIA RTX 4090
- The endpoint is not intentionally exposed to the public network

Reference server command:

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

Do not treat a previous GPU availability snapshot as continuing authorization.
Check the lab's current allocation before starting the service.

### SSH access path

The Mac client connects to `127.0.0.1:8002`. An SSH tunnel forwards that local
port to the embedding service at `127.0.0.1:8001` on the GPU host.

```bash
ssh -N \
  -o ExitOnForwardFailure=yes \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=3 \
  -L 8002:127.0.0.1:8001 \
  <ssh-user>@<gpu-host>
```

The real host and account details are intentionally not stored in the
repository.

### Local Python client

The repository contains a standard-library-only client at
`src/patent_agent/embedding_client.py`.

It provides:

- model health checks through `/v1/models`;
- single and batch embedding requests through `/v1/embeddings`;
- timeout and limited retry behavior;
- validation of response indexes, numeric values, and vector dimensions;
- loopback-only URL validation;
- disabled proxy handling;
- rejected redirects; and
- logs that omit source text, response bodies, and embedding values.

The client does not depend on the OpenAI Python SDK or any other third-party
runtime package.

## 4. Verified Results

The live service was previously tested through the SSH tunnel with public or
fictional text.

Verified behavior:

- `/v1/models` returned `Qwen/Qwen3-Embedding-4B`;
- a single embedding request succeeded;
- a batch request containing two inputs succeeded;
- every returned vector had 2,560 dimensions; and
- every tested value was finite and numeric.

The live smoke-test summary was:

```text
SMOKE TEST PASSED
single_dimension=2560
batch_count=2
batch_dimensions=[2560, 2560]
```

The repository also has standard-library unit tests for request construction,
response parsing, dimension validation, and rejection of non-loopback hosts.
The current unit-test suite passes.

## 5. Current Operational Status

As of November 4, 2026, no process was listening on the Mac at port `8002`.
The SSH tunnel was therefore not active during the latest repository audit.
The current state of the remote vLLM process was not checked.

This does not invalidate the earlier successful live test. It means the service
and tunnel must be restored before the next live experiment.

## 6. Not Yet Implemented

- Public patent or paper ingestion
- A stable document schema with provenance
- Chunking of abstracts, descriptions, or claims
- Persistent embedding storage
- Exact cosine-similarity retrieval
- FAISS or another approximate vector index
- BM25 baseline retrieval
- Labeled retrieval benchmark
- Recall@K, MRR, or ranking-quality evaluation
- Privacy filtering and external disclosure review
- ChatGPT or Claude research integration
- Local generative model deployment
- Local report synthesis
- Citation validation
- End-to-end patent report generation

The current system can generate embeddings. It cannot yet perform patent
research or write reports.

## 7. Recommended Next Milestone

Build a small public-data retrieval benchmark before committing to FAISS or a
full RAG architecture.

Suggested scope:

1. Collect 30-50 public patent titles and abstracts with publication IDs and
   stable source URLs.
2. Create 10-15 non-confidential labeled queries.
3. Generate document and query embeddings using the existing client.
4. Rank documents using exact cosine similarity.
5. Measure Recall@1, Recall@5, MRR, request latency, and qualitative failures.
6. Add a BM25 baseline and compare retrieval quality.

Use exact search first. At this scale it is easier to inspect and debug than an
approximate index. Add FAISS only after retrieval quality has been demonstrated
and scale makes it useful.

## 8. Commands

Create or update the Mac client environment:

```bash
conda env create -f environment.yml
conda activate patent-agent-client
```

Run unit tests:

```bash
conda run -n patent-agent-client \
  python -m unittest discover -s tests -v
```

Run the live smoke test after restoring the service and tunnel:

```bash
conda activate patent-agent-client
python scripts/smoke_test_embeddings.py
```

Check the local tunnel:

```bash
lsof -nP -iTCP:8002 -sTCP:LISTEN
curl http://127.0.0.1:8002/v1/models
```

## 9. Repository Notes

- This repository had no commits before the November 4, 2026 baseline.
- The `finite-lifespan-nn/` directory is an unrelated local research project.
  It is excluded through `.gitignore` and must not be included in patent-agent
  commits.
- Generated Python and test caches are ignored.
- Connection details, credentials, confidential documents, prompts, embeddings,
  and reports must not be committed.
