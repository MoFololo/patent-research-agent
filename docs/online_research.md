# Continuing public online research

This extends the existing online workflow, not a separate system. For the dedicated local invention intake, trusted SSH generation deployment,
and server-enforced approval workflow, see [local prototype](local_prototype.md).
This guide describes the separate public online form and CLI: inputs there must
remain public or fictional. User approval authorizes query disclosure; it does
not certify anonymization or overall confidentiality.

## Start and reproduce

From the repository root, use the existing Python environment and installed web
extra. Build before starting; one worker serves both the API and UI.

```bash
source .venv/bin/activate
cd frontend
pnpm build
cd ..
python -m uvicorn patent_agent.web:app --host 127.0.0.1 --port 8000 --no-access-log
```

Open http://127.0.0.1:8000 and choose **Public online search**. Enter the original
question, review/edit up to three queries, select services, limits, dates and
retrieval method, then approve the public content and settings. Semicolons and
newlines split literal clauses; a keyword query stays unchanged. This simple
rule is not natural-language understanding or privacy redaction. Services apply
their own query semantics; Europe PMC/EPO AND the words in each reviewed query.
The report maps every actual search to its original question and reviewed query.
Changing any query, service or setting clears UI approval.

```bash
# Public network search; each repeated --search-query is reviewable.
patent-research online --query 'battery thermal management' --public-query \
  --search-query 'battery cooling' --search-query 'battery phase change' \
  --sources crossref europe_pmc epo --pages 2 --page-size 3 \
  --date-from 2020-01-01 --date-to 2025-12-31 --open-access-only

# Saved material only: no external search or document-fetch requests.
patent-research online --query 'battery thermal management' --public-query --mode library

# Explicit real-network cases, separate from ordinary tests.
python scripts/validate_online_cases.py --allow-network
python scripts/diagnose_generation.py
# Only with a configured, approved service:
python scripts/diagnose_generation.py --call-public-example
```

Online and library reports are saved under `artifacts/online/runs/<UUID>/`.
Select **Saved research history** to reopen them, including after a server
restart. Refresh history to pick up other runs. Online page URLs retain the run
UUID. Markdown/JSON downloads and exact saved evidence remain available.
The offline **Research** tab and CLI schema 3 remain unchanged and ephemeral.

## Sources, bounds and honest failures

| Source | Scope and official documentation | Credentials / text |
| --- | --- | --- |
| Europe PMC MED | Biomedical papers; [REST API](https://dev.europepmc.org/RestfulWebService) | No key. Abstracts plus available open-access XML body. |
| Europe PMC PAT | Historical biological patent collection behind Europe PMC | No key. Usually abstracts only. Not global patent coverage. |
| Crossref | Cross-disciplinary journal-article metadata; [official API](https://www.crossref.org/documentation/retrieve-metadata/rest-api), [parameters](https://github.com/Crossref/rest-api-doc) | No key. Metadata and deposited abstracts only; publisher links are not crawled. New queries use `type:journal-article`, excluding standards and standalone supplements. |
| EPO OPS | Broader worldwide patent bibliography; [official service](https://www.epo.org/en/searching-for-patents/data/web-services/ops), [reference](https://link.epo.org/web/ops_v3.2_documentation_-_version_1.3.19_en.pdf) | Authorized consumer key/secret required. Attempts claims and description separately when search succeeds. Coverage/access can vary. |

Bounds: 1–3 queries, 1–3 pages per query/source, 1–10 results per page. No
unbounded paging, implicit query expansion or automatic date relaxation. Search
records include actual encoded parameters, requested dates, page, hit count,
returned count and errors. Counts are not relevance judgments. A later-page
failure retains earlier results. OPS authentication is attempted only when
configured; missing credentials produce an explicit source failure. No mock
results are used in production.

Date filters use each provider's publication-date semantics, not legal priority
dates. The open-access checkbox applies **only to Europe PMC papers**, as its
label states; it does not imply Crossref or patent full text is available.
Library mode applies selected sources and dates locally; unknown/incomplete dates
are excluded when a date range is requested, with an exclusion count recorded.

External traffic is restricted to `www.ebi.ac.uk`, `api.crossref.org` and
`ops.epo.org` fixed API paths. Queries go only to selected sources. API credentials
are environment variables, sent only to OPS authentication. Redirects/proxy
environment variables are disabled. Request starts are spaced at least one second
apart per process. Socket timeout is 20 seconds; responses above 8 MB are rejected
with a note, never silently truncated. There are no automatic retries, login or
paywall bypasses. There is no hard whole-job deadline or cancellation.

## Text, retrieval and persistence

The material schema remains a common paper/patent representation. Snapshots record
title, supplied creators/date, source IDs/URLs, retrieval time, exact extracted
text and SHA-256. Text scopes are:

- `metadata`: title text only; excluded from evidence.
- `abstract`: abstract text only.
- `body_text`: accessible XML body, without original layout, supplements or a
  complete original document. Legacy `online-1` reports called this `full_text`.
- `patent_sections`: obtained claims and/or description, not the complete patent.

Source failures retain available abstracts. XML is parsed only for supported
providers; entity declarations are rejected. No general crawler or PDF parser is
introduced. Full obtained text is saved. Chunk offsets refer to the saved text
version, not the source PDF's page coordinates. Figure/reference context and
fixed-window sentence boundaries can be lost and require review.

BM25 remains independent of models. Online embedding explicitly reuses the
existing `LocalRanker`, cache and cosine retrieval, with a paper-and-patent query
instruction. Configure `PATENT_EMBEDDING_URL`, `PATENT_EMBEDDING_MODEL` and
`PATENT_EMBEDDING_DIMENSION`; select embedding in the UI or CLI. Failure produces
a saved retrieval-failed report with materials intact. There is **no BM25
fallback**. A later BM25 run is an explicit user choice. Model identity, dimension,
method and status are recorded; caches are isolated per run. Neither ranking
method's scores establish relevance, factual accuracy or legal conclusions.

The existing 1,000-character normalized windows and 150-character overlap are
used. At most eight chunks, two per document, reach synthesis. BM25 selects only
positive lexical scores; embedding has no calibrated relevance threshold.
`origin` identifies current-search versus historical-library evidence, including
retrieval time. Library mode prefers the richest saved text scope per source identity, then the
latest fetch within that scope; a later failed body fetch does not hide an older body.
it does not mix history into an online run. Duplicate text/IDs are deduplicated
per run, with alternate references retained.

`library/<document-id>-<text-hash>.json` and `runs/<UUID>/report.{json,md}` are
immutable. Online reports use `online-2`; old `online-1` reports remain readable.
Reading a saved report checks text hashes and evidence offsets. Corrupt snapshots
are counted/excluded from history or rejected on direct access. Request receipts
persist public request parameters for restart idempotency; incomplete runs become
explicit interrupted/failed entries after restart and are **not** automatically
resent. Run history is a small local filesystem index, not a multi-user database.
There is no automatic retention/deletion; users manage their local artifacts.

## Trusted generation and remaining dependencies

`.env.example` contains names only; export variables explicitly, since no dotenv
file is automatically loaded. The generation model is separate from embedding.
A model name containing `embedding` is rejected by the generation client.

```bash
export PATENT_GENERATION_URL=http://127.0.0.1:8003/v1
export PATENT_GENERATION_MODEL=your-approved-chat-model
# export PATENT_GENERATION_TOKEN=...  # if the trusted service requires it
# export EPO_CONSUMER_KEY=...
# export EPO_CONSUMER_SECRET=...
```

Only explicit loopback HTTP URLs with a port and `/v1` are accepted. An approved
SSH tunnel can connect a trusted self-hosted service. No models are downloaded,
GPUs started/reassigned or external models substituted. No connection details are
inferred from historical shared-GPU experiments. The diagnostic lists only the
configured model/status, never tokens. Discovery is not proof of chat capability;
the optional public-example completion tests actual generation and quote checks.

The service receives the original public question and selected evidence, with
fixed instructions and **no tools**. Source text is untrusted. Report sections
distinguish source-reported facts, model comparisons/inferences and missing or
unverified questions. These are requested categories, not proof that the model
classified its claims correctly. Every generated statement still requires an
existing evidence ID and exact nonempty quotation. Invalid synthesis is rejected
while evidence remains. Reports save configured and returned model identifiers,
completion status, citation-integrity result and semantic correctness as
`not_verified`; credentials are never saved. String matching is not entailment
or factual validation. No patentability/infringement/legal determinations are made.

The dedicated prototype now uses an authorized SSH generation service; see its guide.
Optional online embedding and EPO OPS credentials remain unconfigured. To validate them, provide the
approved loopback/tunnel endpoints and model names (embedding also needs output
dimension), and the OPS credentials in the local environment. Authorize the
underlying self-hosted service separately; this project does not deploy it.

## Validation and next boundary

See [December validation](online_validation_2026_12_03.md) for actual run IDs,
full-text results, failure cases, browser observations and evidence review.
Normal tests never need the Internet:

```bash
python -m unittest discover -s tests -v
cd frontend
pnpm typecheck
pnpm test
pnpm build
```

See [confidential-disclosure design](confidential_disclosure_design.md) for the
next-stage trust boundary and leakage tests. A dedicated local invention UI is now enabled only with explicit storage/model trust
settings. Broader patent access, expert semantic review and production confidentiality
controls remain unfinished.
