# Local academic research workbench

The original **Research** tab remains the offline workflow described below. The
new **Public online search** tab has its own explicit Europe PMC disclosure checkbox,
reviewed queries, multiple sources, real search/fetch/retrieval/generation stages,
saved materials, persistent history, local-library reuse and optional local synthesis. See [online research](online_research.md). Statements below about no
outbound calls and ephemeral reports apply only to the offline route.

The CMU-inspired workbench is an independent academic prototype, not an official
university service. It runs the existing two-stage pipeline and displays real
retrieval candidates and verbatim candidate passages. It makes no validity,
infringement, patentability, legal-risk, or definitive prior-art determination.

## Setup and startup

Use Python 3.11+ and Node.js 22.12+ (or a compatible newer LTS). The commands below
run from the repository root. Install pnpm if it is not already available.
Dependency installation requires network access or a populated package cache;
research itself works offline.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e '.[web]'
cd frontend
pnpm install --frozen-lockfile
pnpm build
cd ..
python -m uvicorn patent_agent.web:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open <http://127.0.0.1:8000>. For a live demonstration this production build uses
one server and one origin. Build **before** starting the API so the static mount
is registered. Stop with Ctrl+C. Use one worker; do not add `--workers`, expose the
server on a network interface, or use this prototype as a hosted multi-user app.

For frontend development, run the API command above in one terminal and this in
another:

```bash
cd frontend
pnpm dev
```

Open <http://127.0.0.1:5173>. Vite forwards `/api` to `127.0.0.1:8000`.
The development port is fixed; a busy port fails instead of silently changing it.
The origin allowlist supports localhost/127.0.0.1 on ports 5173 and 8000.
There are no required environment variables. Optional `PATENT_DATA_DIR` points to
an existing public corpus containing `metadata.json` and `patents.jsonl` (default:
`data/public_patents_v2/pilot`). The original public-data validation still applies.
Do not point this at confidential documents. The wheel does not bundle corpus or
frontend assets; run from the checkout root.

## Architecture and contracts

- `frontend/`: React + TypeScript, Vite, Tailwind, a locally owned shadcn-style
  Radix/CVA button, Lucide, TanStack Query, and react-markdown. No external fonts.
  `pnpm-lock.yaml` locks resolved dependencies; esbuild is the only approved
  dependency build script. Components separate form, progress, evidence, report,
  and system information. `src/types.ts` mirrors the adapter and schema-3 fields.
- `src/patent_agent/web.py`: optional FastAPI adapter. One background thread runs
  `run_research(..., retriever="bm25", verification_mode="off", candidate_k=20,
  top_k=5)`. The existing renderer produces Markdown. Neither retrieval algorithms
  nor report schema were changed. No new dataset, verifier, or annotation layer.
- JSON reports include candidates, selected passages, diagnostics, source spans,
  configuration, and input SHA-256 hashes. The UI uses only returned citations and
  excerpts. Raw Markdown HTML and remote images are not enabled in the viewer.
- The adapter exposes queued → retrieval → report → complete, or failed. Retrieval
  includes both ranking stages and excerpt extraction because the existing
  pipeline has no finer progress callback. Polling is indeterminate, every 750 ms;
  fast runs may complete before the first poll. Timing is measured by the backend
  and includes queue time. No artificial delay or percentage is used.

| Route | Behavior |
| --- | --- |
| `GET /api/health` | Validates the configured corpus; returns actual document count, local BM25, verifier off. 503 if unavailable. |
| `POST /api/research` | JSON `{query, public_query: true, request_id: UUID}`; 202 with job status. Query is trimmed, required, at most 4,000 characters. Extra fields, embedding options and missing acknowledgement are rejected. |
| `GET /api/research/{id}/status` | State, stage, elapsed seconds, sanitized error, counts when complete. |
| `GET /api/research/{id}/candidates` | Actual `patent_candidates` and `candidate_passages`; 409 before successful completion. |
| `GET /api/research/{id}/report` | Original schema-3 JSON attachment; 409 before successful completion. |
| `GET /api/research/{id}/report?format=markdown` | Existing Markdown report as an attachment. |

Runs stay only in memory. There is no persistent history, database or browser
query storage. The URL fragment contains only the run UUID so refreshing the same
page can reopen it. Up to four jobs may be queued/running, with one executing at a
time; excess submissions return 503. Up to 32 runs are retained. A new run evicts
the oldest finished run when full; old IDs then return 404. Restarting the API
clears all runs. Download reports before restarting.

Repeated submission with the same UUID and query returns the same run, including
concurrent duplicates. A conflicting query returns 409. The frontend disables the
submit button during submission and reuses its request UUID after a transport
failure. A failed pipeline retry creates a new run. Deduplication lasts only while
the run remains in memory; refreshing an interrupted submission before receiving
its UUID loses the client retry key. Starting new research does not cancel an
already submitted job. There is no hard execution timeout or cancellation; keep
this single-user demo on the small public corpus.

## Privacy and source boundaries

This web route hard-codes offline BM25 and verifier-off. It cannot invoke the
optional embedding client or external services, regardless of CLI configuration.
It writes no query/report files and does not read judgments, audits, adjudications
or PatentMatch data. Queries/reports are held in server and browser memory;
downloads are explicit user actions. Logging commands disable HTTP access logs;
validation and worker errors omit submitted content, paths and exception bodies.
Responses use `Cache-Control: no-store`, `Referrer-Policy: no-referrer` and
`X-Content-Type-Options: nosniff`. Host/origin checks reject unrelated browser
origins; CORS is not enabled. JSON-only POSTs and a streamed 20 KB body limit
bound request parsing. This is not an authentication or multi-user security layer.

No telemetry, analytics, remote fonts or new outbound calls are used by the
workbench. Clicking **Public source** explicitly opens an external patent website
in a new tab without a referrer. The UI does not automatically fetch those pages.
The optional existing CLI embedding workflow has separate local-service/SSH-tunnel
boundaries and is not exposed here. The public-content checkbox is an explicit
acknowledgement, not automatic privacy filtering or permission to submit secrets.

The default corpus is the HUPD pilot, 60 public patent records, CC-BY-SA-4.0.
Corpus provenance remains in its existing metadata and README. The report's hashes
identify exact inputs. Only locally supplied sections can be inspected; source
websites may differ from this snapshot. Publication dates and a generated executive
summary are absent from the current backend and are not synthesized by the UI.

## Live demo procedure

1. Start the production server and open the local URL. Check **60 patent documents
   available** for the default corpus.
2. Choose **Battery cooling**, or enter a public/fictional technical description.
3. Confirm the public/fictional-content checkbox and click **Start Research** once.
4. Observe the real job state. The small corpus often finishes before polling can
   visibly show the intermediate retrieval phase; this is expected.
5. Inspect the 20 returned candidates and five selected passages. These counts
   describe this query on the default corpus, not retrieval quality.
6. Select a patent. Read the untouched excerpt and expand **Source details** to inspect its chunk ID, source span and ranking values.
7. Select rank 6 in the battery run to show the explicit missing-selected-passage
   state. Use the title/ID filter; open **Options** for rank/title sorting and the passage-only checkbox.
8. Show the rank-4 marine-maintenance candidate as a real false positive. Its
   lexical overlap does not establish technical or legal relevance.
9. Open **Report**. Inspect the same candidates, evidence, methodology,
   limitations and input hashes. Download Markdown or JSON.
10. Open **About** to explain offline processing, source-link boundaries,
    corpus scope, ephemeral retention and the need for professional human review.

## Tests

```bash
source .venv/bin/activate
python -m unittest discover -s tests -v
cd frontend
pnpm typecheck
pnpm test
pnpm build
```

Web tests require `.[web]`; the original NumPy-only installation skips them.
`tests/test_web.py` runs the real pipeline with network connections forbidden,
checks report equality with direct invocation, and verifies every selected excerpt
against its source section and exact span. Other coverage includes request
validation, cross-origin/host rejection, deduplication, queue bounds, premature
report access, missing runs/corpora, and sanitized failures. UI fixtures are
synthetic and confined to test files; production has no fixture or demo-data mode.

## Troubleshooting and limitations

- **API unavailable:** start the API from the checkout root on port 8000; use Retry.
  Vite alone does not run research. Submission retry after a connection timeout
  reuses the same request key while the page remains open.
- **Public corpus unavailable:** check `PATENT_DATA_DIR`, public declarations,
  metadata/JSONL validity and filesystem access; restart the API after correction.
- **Run unavailable:** the server restarted or evicted it. Start new research.
- **Queue full:** let existing work finish, then retry. Repeated browser refreshes
  do not stop running work.
- **Blank page / 404 at `/`:** run `pnpm build` and restart the API from the root.
- **Dependency or build errors:** use the specified Node/Python versions and the
  locked pnpm install. pnpm must permit the declared esbuild build script. The web
  extra pins FastAPI/Uvicorn/httpx; other Python dependencies retain bounded ranges.
- **No selected passage:** up to five passages are selected across the top 20
  patents, with one per patent. First-stage inclusion does not guarantee a passage.
- Scores are uncalibrated BM25 ranking values; zero-score candidates can appear.
  No model confidence, annotation, verifier tuning, external search, legal analysis,
  full patent database coverage or generative report writing has been added.

## Validation performed for this implementation

On November 17, 2026, the full Python suite passed **92 tests**, including six web
adapter tests. Vitest passed **nine tests** across component and application
lifecycle coverage. TypeScript checking and the Vite production build passed.

The built app was also exercised through the browser against the real default
corpus: battery query submission, 20 candidate patents, five original passages,
selection, the rank-6 empty-evidence state, report rendering, run recovery after
refresh, and a successfully downloaded Markdown report. The five excerpt strings
were checked against their actual source spans by the integration test. Layout
was checked at 1440×900, 1920×1080 and 390×844; candidate and report views had no
horizontal overflow at mobile width. No browser warning/error logs were observed.
These are workflow checks, not new retrieval-quality measurements.

Initial SHA-256 snapshots confirmed preservation of all pre-existing data,
artifacts and example reports. Existing uncommitted code changes were left
byte-for-byte intact; only additive changes were made to the pre-existing README,
.gitignore and pyproject.toml. No benchmark, audit, adjudication, PatentMatch or
verifier data was generated, tuned or overwritten. No Git commit was created.


## Minimal interface refinement

The compact header now contains only the product title and Research/About links.
Completed results place the editable query, one count/status row and Candidates /
Report navigation directly above the 40/60 candidate/evidence split. **New search**
opens the edited query in the submission form and requires a fresh public-content
acknowledgement; it does not submit automatically. The home screen retains the
corpus indicator, example queries and privacy boundary without decorative headings.

Candidate titles are limited to two visual lines; selecting a patent shows its full
title. **Options** contains the existing sort and selected-passage filter. The
keyboard-accessible BM25 information button explains uncalibrated scores and
unverified status. **Source details** contains exact section-relative spans, chunk
IDs, verification status, ranks/scores and diagnostics. No original excerpt text,
source links, report contents or backend behavior changed.

Refinement validation: 12 frontend tests and 92 Python tests passed, along with
TypeScript checking and the production build. A real battery query returned 20
candidates and five passages; browser checks covered selection, source details,
sorting, passage filtering and report navigation. At 1440×900 the candidate list
starts at approximately y=277 and the full first excerpt fits above the fold.
The 1920×1080 layout was also visually checked; a 390-pixel mobile check showed
no horizontal overflow, and full patent titles remained available in the reader.
No browser warning/error logs were observed. No dependencies or backend files were
changed for this refinement; existing research artifacts were preserved.
