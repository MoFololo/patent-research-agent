# Public online research milestone

The original product direction is confidential-invention research with controlled
external disclosure and trusted local synthesis. The earlier semester MVP and
its frozen experiments are a baseline, not the final product. This milestone
accepts **only explicitly acknowledged public or fictional questions**. It adds
external research and optional local synthesis, not confidential input handling,
automatic redaction, disclosure approval, legal analysis or a multi-agent system.

## Run

Use the existing README setup, then build and start from the repository root:

```bash
source .venv/bin/activate
cd frontend
pnpm build
cd ..
python -m uvicorn patent_agent.web:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open http://127.0.0.1:8000 and choose **Online research**. Enter a public question
such as `insulin delivery`, acknowledge the named external recipient, and submit.
The original **Research** tab remains offline. Real backend stages are queued,
search, fetch, retrieval, generation, report and complete/failed; polling can
miss short stages. There are no artificial delays or progress percentages.

CLI (same pipeline and disclosure acknowledgement):

```bash
patent-research online --query 'insulin delivery' --public-query
python scripts/smoke_test_online.py --allow-network
```

The smoke script sends only its fixed public question, requires both document
types, verifies saved excerpt offsets, and reports generation independently.
It is never run by the normal test suite. CLI success means an evidence report
was saved; inspect source statuses and generation status for partial completion.

## Sources and disclosure

Both adapters use the official [Europe PMC REST service](https://dev.europepmc.org/RestfulWebService):
MED papers and PAT biological patent abstracts originating from EPO. The official
[source types](https://dev.europepmc.org/AnnotationsApi) include MED and PAT.
No API account or key is required. These are distinct source collections behind
one provider; this is not two independent search providers. Patent coverage is
limited and can be old; no comprehensive patent-family, legal-status, claims,
priority-date or global novelty search is claimed.

The entire question's literal word tokens, combined with AND, plus a source
filter and result limit are sent to `www.ebi.ac.uk`. The report records the actual
encoded search parameters and provider hit counts. Provider relevance order is
used; five results per collection, no date filter and no pagination. There is no
external generative model. Only official PMC open-access XML URLs derived from
validated PMC identifiers are fetched. External links in records are not crawled.
The network client ignores proxy variables, rejects redirects, uses a 20-second
socket timeout, a process-wide one-request-per-second start limit and an 8 MB
response cap. No automatic retry bypasses 429 or access restrictions. Failures
are explicit, not disguised as zero hits. This is a small single-user workflow;
there is no hard whole-job deadline or cancellation.

## Storage, evidence and reports

New output is isolated under ignored `artifacts/online/`:

- `library/<document-id>-<text-sha256>.json`: immutable document text snapshots.
- `runs/<new-uuid>/report.json` and `report.md`: complete run snapshots and reports.

Documents carry paper/patent type, source ID/URL, supplied creators and date,
retrieval time, exact extracted text, content scope and SHA-256. Dates are provider
metadata, not independently verified legal priority/publication dates. Identical
source IDs or identical text within a type are deduplicated per run; duplicate
source references remain in the report. Repeated runs reuse immutable library
files and never replace old reports. Each run's report retains its fetched
metadata. The library accumulates research; retrieval currently uses only the
current run's materials, not a cross-run library search interface.

`metadata` means title-only text, `abstract` means abstract-only, and `full_text`
means the accessible XML body text. Figure layout, references and supplements
are not reconstructed. No PDF parsing is attempted. Missing, oversized or invalid
full text leaves the abstract with a note. Text is not silently truncated.
Titles alone do not become evidence. Existing normalization/span mapping and BM25
rank 1,000-character windows with 150-character overlap. At most eight
positive-score chunks, two per document, are selected; all obtained text is saved.
Scores are ranking values, never confidence or proof of technical relevance.

Online reports use independent schema `online-1`; offline schema 3, labels,
benchmarks and tracked examples are unchanged. The UI displays failures,
content scope, saved text, exact evidence offsets and original links; Markdown
and JSON downloads use the existing report routes. Source/model text is rendered
as data, with no raw HTML or remote images. Markdown export escapes untrusted
formatting. New material and reports persist on disk, while job lookup remains
in memory: download before restarting or navigating away. Disk artifacts remain
available after restart; there is no persistent job-history API. Use one server
worker. Queue limits, local origin protections and no-access-log startup still
apply; this is not an authenticated multi-user application.

## Optional trusted generation

Inspect `.env.example`; variables must be exported explicitly (no automatic dotenv
loading). Configure a pre-existing, approved OpenAI-compatible chat-completions
service, separate from the embedding/pooling service:

```bash
export PATENT_GENERATION_URL=http://127.0.0.1:8003/v1
export PATENT_GENERATION_MODEL=your-local-generative-model
# export PATENT_GENERATION_TOKEN=...  # only if your approved service needs it
```

Only explicit loopback HTTP URLs with a port and `/v1` are accepted. For trusted
self-hosting use an approved SSH tunnel. Proxy variables and redirects are
rejected; there is no remote fallback. The app never downloads models, starts
GPU jobs or changes allocation. The service receives the question, the selected
evidence (up to 8 × 1,000 characters before whitespace expansion), provenance,
and fixed instructions. It receives no tools. Treat retrieved content as
untrusted data; model instructions prohibit following embedded instructions and
prohibit legal determinations. These measures do not prove model immunity to
prompt injection or guarantee safe/accurate prose; human review remains required.

Output must be structured JSON: findings, differences and limitations contain
observations with explicit citation ID and exact quote fields. Every observation
requires citations to selected evidence. Unknown IDs, empty/nonmatching quotes,
invalid JSON, truncated completion or unavailable service reject the entire
synthesis while preserving evidence. Socket timeout is 60 seconds, output is
capped at 200 KB and 2,500 requested tokens. Checked citation structure and literal
quote integrity do **not** establish semantic support, factual correctness,
completeness or legal validity. Missing configuration is visibly
`not_generated` / “未生成综合分析”.

## Validation on November 18, 2026

Live `insulin delivery` run `2bce5ee8-c1b9-48cb-bbb6-13de384c6c06` fetched five MED
results and five PAT results. Two duplicate patent texts were removed, leaving
five papers, three patents and eight checked excerpts. All obtained content was
**abstract-only**; this run did not fetch full text. Example real records:

- [MED 43037945](https://europepmc.org/abstract/MED/43037945), *Evolution of Automated
  Insulin Delivery Devices in the Era of Artificial Intelligence: A Narrative Review*.
- [PAT US2012078221](https://europepmc.org/abstract/PAT/US2012078221), *Methods and
  Systems for Adjusting an Insulin Delivery Profile of an Insulin Pump*.

Initial network attempts timed out; the explicit live smoke subsequently passed.
The machine had no generation configuration. No real model synthesis was run or
claimed; only its offline transport/validation/failure contracts were tested.
The XML full-text path is fixture-tested, not live-validated by this demo.

Validation passed: **106 Python tests**, **14 frontend tests**, TypeScript checking
and the Vite production build. Python coverage includes source failures/timeouts,
size limits, partial results, deduplication, missing full text, saved offsets,
invalid citations, generation failure/success contracts and offline regressions.

Run normal checks without external dependencies:

```bash
python -m unittest discover -s tests -v
cd frontend
pnpm typecheck
pnpm test
pnpm build
```

Remaining work toward the original product includes confidential-data threat
modeling and approved disclosure workflows, broader patent coverage and accessible
full documents, cross-run library browsing/retrieval, expert relevance evaluation,
and an actually deployed/validated trusted generation model. This milestone does
not certify confidential data handling or complete the original product goal.
