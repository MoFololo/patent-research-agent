# Patent Research Agent — Project Handoff

**Last updated:** November 5, 2026 (America/New_York)
**Current phase:** The remote embedding access layer, a 30-patent public
retrieval seed set, graded relevance review, exact cosine retrieval, BM25
baseline, fixed-constant RRF, and representation experiments are implemented
and verified.
Privacy filtering, local report generation, and the end-to-end agent are not
yet implemented.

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

### Public retrieval seed set

`data/public_patents/` contains 30 public United States patent titles and
abstracts selected from the public `ExponentialScience/DLT-Patents` dataset.
It also contains 10 manually written, non-confidential queries with three
relevance labels per query. Source row indexes and public patent URLs are
retained for provenance. No claims or full descriptions are stored.

The labels express title-and-abstract retrieval relevance only. They are not
legal prior-art, validity, infringement, or claim-scope determinations.

### Exact retrieval and evaluation

`src/patent_agent/retrieval.py` implements exact cosine similarity with NumPy.
`scripts/evaluate_retrieval.py` batches document and query embeddings, returns
Top-1 and Top-5 results, measures embedding wall time, and reports Recall@5,
nDCG@5, and MRR.

### Graded comparison and representation experiment

The completed evaluation pool contains 108 title-and-abstract judgments: 37
highly relevant, 31 partially relevant, and 40 not relevant. It includes the
union of original labels and Top-5 results from BM25 and embedding variants.

Using highly and partially relevant documents as relevant for Recall and MRR,
and grades 2, 1, and 0 for nDCG, the full five-system comparison is:

```text
System                  R@5     R@10   nDCG@5  nDCG@10   MRR
BM25                  0.5205   0.7824   0.7622   0.7977  0.9000
Embedding plain       0.6238   0.7929   0.8766   0.8852  1.0000
Embedding instructed  0.6984   0.9014   0.9734   0.9513  1.0000
RRF plain             0.6256   0.8058   0.8798   0.8854  0.9500
RRF instructed        0.6298   0.8843   0.8834   0.9089  0.9500
```

Recall@5 measures coverage, nDCG@5 measures graded relevance and ranking
quality, and MRR measures the position of the first relevant result. They are
not substitutes. Capacity-Normalized Recall@5 is not a primary metric.
Top-5 emphasizes front-page quality, while Top-10 measures wider coverage.
The 30-patent, 10-query result is not representative of a real patent library.
All labels are title-and-abstract retrieval judgments, not legal prior-art
determinations.

Instructed title-plus-abstract embedding is the recommended default. It
improves both Recall and nDCG while preserving MRR. Fixed RRF demonstrates
lexical/semantic complementarity but is not recommended as the default: it
reduces instructed nDCG and MRR and promotes a q09 false positive to rank one.

The full methodology, per-query comparison, and cautions are in
`docs/retrieval_baseline.md`.

### Benchmark v2 tooling

`docs/benchmark_v2.md` freezes a separate multidomain benchmark protocol. The
tracked v2 directory now also contains a frozen 60-patent, 12-query pilot over
six domains. The pilot has no judgments yet and does not claim model-quality
results. Tooling supports ranking before
labels exist, blind union pooling over BM25/plain/instructed Top-10 results,
hard-negative validation, query-level bootstrap confidence intervals, domain
slices, win/loss/tie counts, failure types, and weighted inter-annotator
agreement. Tests pin the two v1 judgment files by SHA-256.

The pilot has completed BM25, plain embedding, and instructed embedding
rankings through the authorized SSH tunnel. Its blind union pool contains 177
single-reviewer judgments, including one hard negative per query. The full
diagnostic result is in `docs/benchmark_v2_pilot.md`. Because no second
independent reviewer participated, the pilot has no agreement statistic and
must not be treated as a formal model-selection benchmark.

## 5. Current Operational Status

As of the latest November 5, 2026 evaluation, the SSH tunnel and remote vLLM
service were reachable and successfully processed 30 documents and 10 queries.
This is a point-in-time observation, not a guarantee that the shared service
will remain available.

## 6. Not Yet Implemented

- Chunking of abstracts, descriptions, or claims
- Persistent embedding storage
- FAISS or another approximate vector index
- Weighted or learned hybrid retrieval beyond fixed RRF
- Exhaustive corpus-wide relevance judgments beyond the pooled results
- Privacy filtering and external disclosure review
- ChatGPT or Claude research integration
- Local generative model deployment
- Local report synthesis
- Citation validation
- End-to-end patent report generation

The current system can generate embeddings and rank a fixed local public
corpus. It cannot yet perform open-ended patent research or write reports.

## 7. Recommended Next Milestone

Expand retrieval coverage before committing to FAISS or a full RAG
architecture.

Suggested scope:

1. Keep instructed queries and title-plus-abstract documents as the default.
2. Populate benchmark v2 with 150–300 public patents and 25–40 queries across
   4–6 domains, then conduct the system-blinded pooled review.
3. Use the implemented confidence intervals, domain slices, and paired query
   comparisons before tuning hybrid weights.
4. Revisit fusion only after the larger evaluation is stable.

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

Run the public retrieval benchmark:

```bash
conda run -n patent-agent-client \
  python scripts/evaluate_retrieval.py --query-mode plain --batch-size 16
conda run -n patent-agent-client \
  python scripts/evaluate_retrieval.py --query-mode instruction --batch-size 16
```

Run BM25 and the graded comparison:

```bash
conda run -n patent-agent-client python scripts/evaluate_bm25.py
conda run -n patent-agent-client python scripts/compare_retrieval.py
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
