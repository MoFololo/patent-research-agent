# Patent Research Agent — Project Handoff

## Current reliability increment — December 3, 2026

Startup now checks Python/web dependencies and port ownership and reuses an
existing healthy app. The local UI shows actual model discovery and repair
instructions. New jobs have mode-isolated durable journals/checkpoints, cooperative
cancellation and a ten-minute deadline. Interrupted jobs are never automatically
resent. Generation retries use only saved hash/offset-checked evidence and create
new immutable parent-linked versions; duplicate submissions are idempotent.

Online evidence uses sentence/paragraph windows and per-feature local BM25,
merged under total/per-document caps. Private report feature coverage is shown
first; citations focus exact original excerpts without replacing the run URL.
Private history remains separate from public history/caches. External source
retry remains disabled; new searches require new reviewed approval.

No manual labels, new evaluation dataset or manual report review is required for
this increment. Synthetic fault/privacy/UI tests are distinct from the real
service/browser validation recorded in docs/local_prototype_validation.md.
See [operational contracts and limits](docs/prototype_reliability.md).

Validation for this increment: backend 130 tests, frontend 19 tests, type checking,
production build and shell/diff checks passed. Real new-search run
`122bd846-ea92-400c-971b-f6d314f0a94c` retained six papers/five patents and two
feature-specific excerpts; real generated version
`240c6727-f6d6-431b-a779-b1992fd865fd` used zero external requests and two model
completions from saved evidence. Browser refresh, server restart, citation focus,
private history/version recovery, a real cancellation and Markdown download were
verified. Automated structure checks pass; semantic correctness is not claimed.
The persistent model disk remains ACL-blocked. Model-offline startup now still
allows saved-report/offline access with clear repair guidance.

## Earlier prototype closeout — December 3, 2026

The local invention flow now has real model preparation and synthesis, explicit
query/recipient approval, real Europe PMC papers and historical patent abstracts,
local BM25, exact quote validation, private report downloads and restart recovery.
Use [local startup and demo](docs/local_prototype.md) and
[real validation](docs/local_prototype_validation.md) as the current operational
record. `scripts/check_local_prototype.py` is read-only; the launcher refuses
missing trust/model/build configuration. The original input and proposed technical
features remain in the private report, with a model assessment for every feature.
Related evidence does not mean full feature equivalence; gaps do not mean absence
from prior art. Model comparisons still require human review.

The authorized Qwen3-4B-Instruct-2507 service and existing SSH tunnel were reused.
No unrelated GPU task, embedding setup, frozen data or untracked `output/` was
changed. The remote model cache remains volatile in `/dev/shm`; no authorized
writable persistent location is available. Interactive SSH authentication was completed at closeout; the active tunnel
continues to work. The only large persistent mount, `/mnt/biometrics`, has about
998 GB free but its ACL denies this account traversal/write access; the root
filesystem has only about 2.4 GB free. EPO credentials
are optional and outside this closeout. Changes are committed locally; no push.

Final fresh UI run: `c08c6978-b211-4605-929b-e5993ed5e0bb`, six papers/five
patents, two bodies/nine abstracts, eight BM25 excerpts, real synthesis and
per-feature assessment. Approval invalidation, app restart recovery and both
actual downloads passed. The fixed real acceptance script also passed on final
code (`2203189c-66d9-4242-91be-3ac726e8fb7b`); one body/ten abstracts and six
captured approved external requests. Main factual/shared-element claims were
spot-checked against saved E1/E3. Model coverage is conservative and incomplete;
all observations explicitly scope to obtained excerpts. Backend 122 / frontend
17 tests, type check, production build, shell syntax and diff checks passed.

## Historical online continuation (superseded)

The earlier statement that generation was unconfigured is superseded by the local
prototype above. The public online source expansion and original course milestones
below remain historical records, not the current local prototype status.

## Previous milestone — November 18, 2026

Public online research now adds Europe PMC MED/PAT adapters, immutable local
material snapshots, BM25 evidence and optional trusted loopback synthesis. See
[online research](docs/online_research.md) for contracts and validation. The live
search demo passed; generation is not configured and no real synthesis is claimed.
Original confidential-invention goals remain unfinished. The semester freeze
and next-step recommendations below are historical; frozen data remain unchanged.

**Last updated:** November 17, 2026 (America/New_York)
**Current phase:** Semester MVP implemented: public/fictional query → local
two-stage retrieval → exact candidate excerpts → JSON/Markdown → human judgment.
Default BM25 is offline and `--verification-mode off` completely bypasses the
verifier. Lexical verification remains experimental; all PatentMatch positives
were rejected. No legal conclusions or expert validation are claimed.

Run `python scripts/run_demo_cases.py` in `patent-agent-client` for three fixed
queries (battery, video tracking, secure networks); each yields 20 patents and
5 passages, without network or labels. Outputs use unique prefixes under
`artifacts/`; an explicit `--output-prefix artifacts/my_final_demo` is supported.
See [final project report](docs/final_project.md) and [README](README.md).

The earlier infrastructure and dated experiment records below are retained as
history; the current MVP scope and next step supersede earlier proposals.

## 1. Historical course project goal

The current project retrieves candidate public patents and exact source passages
from a local corpus. Confidential inventions must not be input. No automatic
privacy filtering, external search or legal analysis is implemented. Metadata
must explicitly declare non-confidential data; this is a declaration gate.

## 2. Historical Long-Term Direction (outside current MVP)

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

Instructed title-plus-abstract embedding is the historical semantic baseline;
the course MVP defaults to offline BM25 with verification off. It
improves both Recall and nDCG while preserving MRR. Fixed RRF demonstrates
lexical/semantic complementarity but is not recommended as the default: it
reduces instructed nDCG and MRR and promotes a q09 false positive to rank one.

The full methodology, per-query comparison, and cautions are in
`docs/retrieval_baseline.md`.

### Benchmark v2 tooling

`docs/benchmark_v2.md` freezes a separate multidomain benchmark protocol. The
tracked v2 directory now also contains a frozen 60-patent, 12-query pilot over
six domains. The completed pilot has 177 primary judgments plus a partial blind audit;
its results are diagnostic only. Tooling supports ranking before
labels exist, blind union pooling over BM25/plain/instructed Top-10 results,
hard-negative validation, query-level bootstrap confidence intervals, domain
slices, win/loss/tie counts, failure types, and weighted inter-annotator
agreement. Tests pin the two v1 judgment files by SHA-256.

The pilot has completed BM25, plain embedding, and instructed embedding
rankings through the authorized SSH tunnel. Its blind union pool contains 177
primary judgments, including one hard negative per query. A second blinded AI
pass reviewed 48 pairs (27.1%): exact grade agreement was 75.0% and linearly
weighted Cohen's kappa was 0.6484, with no highly-relevant versus not-relevant
conflicts. All 21 grade or hard-negative disagreements were adjudicated. The
agreement result is below the project's 0.70 expansion gate, and neither pass
is an independent domain expert, so the pilot remains diagnostic rather than a
formal model-selection benchmark. See `docs/benchmark_v2_pilot.md`.

## 5. Historical operational status

As of the latest November 5, 2026 evaluation, the SSH tunnel and remote vLLM
service were reachable and successfully processed 30 documents and 10 queries.
This is a point-in-time observation, not a guarantee that the shared service
will remain available.

## 6. Historical not-yet-implemented list (superseded by section 15)

- FAISS or another approximate vector index
- Weighted or learned hybrid retrieval beyond fixed RRF
- Exhaustive corpus-wide relevance judgments beyond the pooled results
- Privacy filtering and external disclosure review
- ChatGPT or Claude research integration
- Local generative model deployment
- Local report synthesis
- External citation/status verification beyond supplied source-span validation
- Generative patent analysis and report writing

The current system can generate embeddings and rank a fixed local public
corpus and write cited extractive reports. It cannot perform open-ended research
or synthesize legal/technical analysis.

## 7. Historical next milestone

Complete the semester demonstration and project report using
[docs/final_project.md](docs/final_project.md). Keep all existing benchmark,
audit/adjudication and PatentMatch data/results frozen. Do not create more
verifier labels or tune rules on the frozen test set.

Future work: human review and professional data, complex verification, semantic
rerankers, broader public sources, external search, privacy query filtering,
local generation and generative legal analysis. None is required for this MVP.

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
- Connection details, credentials, confidential inputs, embedding vectors and
  local reports/caches in `artifacts/` must not be committed. Reviewed public
  examples in `examples/final_mvp/` are intentionally tracked.


## 10. Public research loop completed — November 15, 2026

Added section-aware normalization/chunking, exact source-span evidence,
BM25/embedding chunk retrieval with a per-patent cap, persistent content-hash
embedding cache, and extractive JSON/Markdown reports. CLI and design details:
[public research documentation](docs/public_research.md); runnable command is in
[README](README.md#two-stage-public-research).

Verification in the existing `patent-agent-client` Conda environment:

- Full unit suite: **51 tests passed**, including 7 new research tests.
- Offline CLI on all **60 pilot patents**, **126 chunks**, **5 evidence records**.
- Both generated files (`artifacts/public_research.json` and `.md`) checked:
  all 5 patent IDs, titles, source links, sections and exact excerpts match source
  records; offsets reproduce the excerpts.
- SHA-256 comparison: all **32 pre-existing data/artifact files unchanged**, including
  primary judgments, blind audit judgments, adjudications and saved metrics.
- `git diff --check` passed. No benchmark labels regenerated; no commit created.

System default Python lacks NumPy; use the existing Conda environment. Embedding
integration/cache tests use a fake client; no GPU service or third-party service
was called in this milestone. Live GPU integration was not revalidated.

Reports/caches stay in ignored artifacts. Existing report paths are refused;
use new filenames for another run. Metadata declarations are trusted rather than
semantic confidentiality detection. Current evidence is title/abstract only,
BM25 tokenization is English-only, and fixed character windows can split words.
Cache is single-writer and cannot detect changed model weights under an unchanged
model name. Results are candidates, never prior-art, validity or infringement
conclusions. Existing uncommitted benchmark work was preserved.


## 11. Two-stage retrieval and verification — November 16, 2026

Stage one ranks full title+abstract patents (Top-20 default). Stage two ranks
only candidate abstract/claims/description chunks. `EvidenceVerifier` sees query
and raw excerpt, not retrieval scores or labels. Reports record both stage
ranks/scores and source spans; rejected diagnostics stay in JSON and never fill
Evidence. Top-K is a maximum, with one accepted passage per patent by default.
Old single-stage caches fail configuration checks; use `two_stage_embeddings.json`.

New modules: `staged_retrieval.py`, `verification.py`, `patentmatch.py`,
`research_evaluation.py`. Updated research pipeline/CLI. Added
`import_patentmatch_subset.py`, `evaluate_two_stage.py`, two new test files and
`data/patentmatch_small/` (12 claims, 24 pairs, about 74 KB including original rows).
The external source ZIP (1,646,064 bytes) is pinned by SHA-256 and not committed.
Source/version/license/selection/provenance are in the subset metadata and README.

Acceptance:

- **65 tests pass** in `patent-agent-client`; new tests forbid HTTP.
- Battery/charging query returns `insufficient_evidence`, without unrelated titles.
- Video object-tracking query returns **4** accepted candidates instead of padding
  to 5; exact excerpts, IDs, URLs and source offsets are checked against pilot data.
- Pilot patent metrics (Recall@5 / nDCG@5 / MRR): **0.8150 / 0.8927 / 1.0000**
  for historical instructed-embedding ranks; **0.6463 / 0.6715 / 0.7986** for the
  current offline BM25 run. Primary reviewer labels remain the explicit gold;
  audit judgments and adjudications are retained separately.
- PatentMatch BM25 passage metrics: **0.9167 / 0.7207 / 0.6599** before filtering;
  **0 / 0 / 0** after filtering. All 24 passages are ranked per query, not just
  the two labeled choices. Cross-query passages are unjudged, treated as zero.
- Rule counts: pilot **0 direct / 14 partial / 256 rejected**; external
  **0 / 1 / 287** across all 288 pairs, **0 / 1 / 59** in raw Top-5. The accepted
  external pair is negative gold. The rules are not a validated semantic verifier.

GPU endpoint `127.0.0.1:8002` refused connection outside the sandbox as well.
No live two-stage embedding or external passage embedding metrics are claimed;
the primary patent baseline reuses existing ranks, with explicit provenance and
legacy source-hash limitations. Download/import of PatentMatch is complete.

Run commands and full limitations: [docs/public_research.md](docs/public_research.md).
New output: `artifacts/two_stage_evaluation.json`, `two_stage_research.{json,md}`,
`two_stage_video_research.{json,md}`. Existing benchmark labels, audit/adjudication
records and metric artifacts were not rewritten. No Git commit created.


## 12. Final semester MVP — November 17, 2026

Schema 3 introduces `candidate_passages`, `report_status`, `verification_mode`,
limitations and deterministic input hashes. Legacy `evidence`/`status` aliases
remain for compatibility and do not imply verification. Candidate terms are
exact normalized lexical intersections, never generated semantic explanations.
Markdown lists stage-one patents and selected body passages with exact source
spans, both ranks/scores, public URLs and explicit verification status.

- Default off never constructs/calls a verifier, even if one is injected.
- Optional lexical retains all original rules and insufficient-evidence behavior;
  every heuristic status is flagged experimental, without professional review.
- Historical evaluation now explicitly opts into lexical to retain its meaning.
- Full suite: **73 tests passed**. Three offline demos: **20 patents / 5 passages each**.
- Tracked public Markdown examples: `examples/final_mvp/{battery,video,security}.md`;
  full JSON diagnostics remain reproducible ignored artifacts.
- Existing data/artifacts were hash-checked unchanged; no labels or metrics regenerated.
- No live GPU evaluation, external search, cloud call, new labels or Git commit.

The demo/test commands are in the README and final report. A deterministic test
requires the tracked examples to match the current pipeline exactly.


## 13. Course delivery freeze

The tracked [examples](examples/final_mvp/README.md) include battery, video and
security Markdown reports plus a SHA-256 manifest. Reports use repository-relative
dataset identifiers, not personal checkout paths. The battery rank-4 marine
maintenance result (US20160239743A1) matches only `management` and is explicitly
recorded as a retrieval false positive in the manifest and final report.
PatentMatch's rejection of all positives remains documented; lexical verification
is experimental and off by default. Local `artifacts/` remain reproducible,
untracked outputs. No new retrieval, model, verifier or annotation work is part
of this freeze.


## 14. Installation and reliability preparation

The current suite has 86 offline tests (73 previous plus 13 delivery tests).
`pyproject.toml` installs `patent-research research` and `patent-research demo`;
old scripts share that implementation and `research.render_markdown` remains an
alias to the new renderer. JSON schema 3 and tracked examples are unchanged.
Reports are prepared in memory and published without overwrite via same-directory
temporary files/hard links, with batch rollback for handled failures. Caches are
not rolled back. Error categories and stable exit codes are documented in README.
BM25 query-token iteration is now ordered; two subprocess hash seeds produce
byte-identical JSON/Markdown. No ranking-statistics reuse was introduced.

A fully independent temporary venv (no system site-packages) now passes installed
CLI help, three demos, single-query generation, overwrite refusal, new-prefix
retry and missing-data classification outside the source directory. Dependencies
were fetched from PyPI after a sandbox DNS failure, then installed from local
wheels. Python 3.12.15 / NumPy 2.5.5 on macOS arm64 were checked for venv provenance;
no old site-packages/source imports were used, and runtime network operations
were blocked. Existing Conda/global packages were not modified.

OutputError now carries a default-false cleanup_incomplete flag. Failed rollback
propagates it to the CLI's fixed warning to inspect the output directory before
retrying, retaining output category/exit 4 without exposing exception details.
Fault injection verifies the flag, residual file, old-file/cache protection and
safe retry. No crash recovery or recovery after lost cleanup permissions is promised.
Old script commands remain compatible from the repository root; elsewhere supply
--data-dir, with outputs/cache confined to the current directory's artifacts/.
Source data, labels, historical artifacts and tracked examples remain untouched.
Installation, web workbench, and documentation changes are grouped into separate commits.

## 15. Local invention end-to-end prototype — December 3, 2026

The continuation implements the original minimum flow in the existing UI, using
separate `artifacts/private` storage and the existing online source adapters,
BM25, citation validation and report viewer. Raw input goes only to local storage
and the authorized SSH model server. Query preparation cannot invoke search;
approval binds a persisted revision ID and canonical plan digest, queries,
recipients, filters and bounded document fetching. Changes require a new review.
One-shot reservations prevent automatic duplicate/restart sends. Public/offline
flows are retained. See [setup, demo and limitations](docs/local_prototype.md).

Read-only server inspection found six idle RTX 4090s, cached Qwen3-0.6B and
Qwen3-Embedding-4B, and the existing `patent-agent` Conda environment. The cached
0.6B chat model was tried first, but manual review found unsupported comparisons;
its report is a failed semantic trial, not accepted delivery. Qwen3-4B-Instruct-2507
was downloaded and served on authorized GPU 5 via vLLM, loopback port 8003, SSH
forwarded to the Mac. Request/output/access logs are disabled. No existing
embedding process was running; its cache/environment were preserved. No unrelated
processes were stopped. The root disk lacked room for 4B weights and the large
mount denied this account access, so weights reside in a dedicated RAM cache.
They must be downloaded again after reboot until a writable persistent disk is
provided. No external LLM API or Mac model deployment was introduced.

Backend disclosure tests use fixtures solely for regression checks. The real
acceptance script requires an explicit fixed public-query approval, actual model
synthesis and real paper/patent results; incomplete/invalid synthesis fails.
All reports, raw text, SSH credentials and model logs remain untracked. Feature
changes are committed locally in batches; no push is requested or performed.

Final real online run: `7e8effa3-591b-42bc-9894-f6611070b9ab`, six papers/three
patents, one body/eight abstracts, six captured external requests, real 4B model
analysis with exact citations checked. Main clock-adjustment comparisons match
retained E1; scope/coverage limitations are recorded separately above unchanged
model output in `reviewed_report.md`. Browser report reopen and actual Markdown
download passed. Backend 121 / frontend 17 tests and production build passed.
See [validation record](docs/local_prototype_validation.md). Automatic semantic
correctness remains unverified; the generated analysis underuses paper evidence.
