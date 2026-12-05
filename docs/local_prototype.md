# Local invention prototype

The Mac runs the existing app, BM25 and local storage. A separate generative
Qwen3-4B-Instruct-2507 service runs on the authorized RTX 4090 server, reached through SSH.
Qwen3-Embedding-4B remains separate and is not a generation substitute. No external
LLM API or automatic fallback is used. This is a small technical research prototype,
not a legal assessment or a production confidentiality guarantee.

## Start

Use the scripts described in [setup and migration](setup_and_migration.md):

```bash
bash scripts/gpu.sh connect && bash scripts/gpu.sh start
bash scripts/start.sh
```

`scripts/start_local_prototype.sh` still works and runs `scripts/start.sh`.
`scripts/check_local_prototype.py` (run through `bash scripts/doctor.sh`) prints OK, WARN
or FAIL for each requirement with the command that fixes it; exit code 2 means not ready.
The launcher never opens SSH, changes a GPU, downloads a model or substitutes an external
model. Run one worker only; an existing app is reused.

### Deployment history

The first deployment reused an existing `patent-agent` Conda environment and kept the
weights in `/dev/shm` because the account had no writable persistent disk with room (the
home filesystem had about 2.4 GB free; `/mnt/biometrics` was not writable by the account).
`scripts/gpu.sh` finds and reuses those locations. **A `/dev/shm` cache disappears after a
server reboot**; `bash scripts/gpu.sh download` restores it, or set `PATENT_MODEL_CACHE`
to an authorized disk folder with at least 20 GB free. FlashInfer sampling stays disabled
because the server's CUDA compiler rejects its build flags.

## Demo in the existing UI

1. Open <http://127.0.0.1:8000>; **Invention search** is the first page.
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
  **Earlier runs** on the Invention search page with state and creation time. If a request is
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
