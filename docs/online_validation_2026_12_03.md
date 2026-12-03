# Public workflow validation — December 3, 2026

This record separates implemented behavior from live service validation. No
confidential input was used. No model was downloaded, GPU job started, credentials
printed or external generative model called. The existing untracked `output/`
and frozen data/examples were not modified.

## Real runs and stored evidence

All paths below are relative to the repository's `artifacts/online/runs/`; each
folder contains immutable `report.json` and `report.md`. These are local outputs,
not committed fixtures. The November run remains unchanged and is still readable.

| Run UUID | Actual purpose/outcome |
| --- | --- |
| `86ddaa78-6506-4a7c-a2d6-4778ef849341` | Biomedical `insulin delivery`, through 2025-12-31, Europe PMC OA filter. Three MED results and three Crossref records; one MED XML body obtained. PAT timed out; OPS credentials absent. |
| `ec8bec40-4958-4a39-b0a7-51007e485cc6` | Repeated biomedical case with JSON round-trip restore assertion passing. Six documents, six excerpts; this time all MED body fetches timed out and abstracts were retained. |
| `0ee304a0-357c-42b0-8787-c5985dcb10a8` | Non-biomedical `battery thermal management`, same date/OA settings. Three MED and three Crossref records; two actual XML bodies, six selected excerpts. PAT timed out; OPS unconfigured. Restore/hash/span checks passed. |
| `0ecf8a0c-b7fc-4679-9647-2eb113fd41fd` | Crossref journal-article filter validation after excluding non-article results. Three real battery paper records, metadata only; zero evidence, honestly reported. |
| `14d691f3-b1af-4360-8707-5bf9fe24a37c` | Real Chrome submission to Crossref, two results, one abstract excerpt; report display/download/refresh verified. This earlier run exposed a standard and a supplementary record; the adapter was then tightened to journal articles. Old output was preserved. |
| `e657d5d6-68fc-42ac-96aa-a9a9fce0d1e3` | Actual CLI library search, 25 stored source identities, eight excerpts, no search requests. |
| `f409c3ce-55c2-4c65-b31f-59c345578dca` | Final real library check: Europe PMC only, through 2025-12-31; retained the earlier 9,884-character biomedical body despite a later abstract-only fetch. Restore/hash/span checks passed, no search calls. |
| `57c34de5-0de9-4afd-b3b0-221710561088` | Actual browser library submission and JSON download after server restart, historical origin labels shown. This run predates the final richest-snapshot selection fix; it remains an honest saved observation. |

Actual obtained XML bodies:

- MED `42221402`, PMC `PMC13221933`, *Use of Automated Insulin Delivery Systems in
  the Immediate Postpartum Period*: **9,884 extracted characters**.
- MED `41345419`, PMC `PMC12678816`, *Graphene battery as a viable alternative in
  electric vehicles for enhanced charging efficiency and thermal management*:
  **65,423 extracted characters**.
- MED `41309692`, PMC `PMC12660874`, *Hybrid fuzzy-MPC based multi-objective control
  strategy for fast charging of electric vehicles with advanced battery thermal
  management and renewable grid support*: **83,628 extracted characters**.

These are legally accessible provider OA XML bodies, not complete original PDFs.
Saved reports contain source URLs, retrieval times, text hashes and exact spans.
Some fetches timed out; this is evidence of actual partial success, not universal
source availability. The initial biomedical script stopped at a tuple/list
configuration round-trip assertion after saving its report; serialization was
fixed, and the stored report subsequently passed integrity loading. Later case
runs passed restore assertions. No existing output was overwritten.

The refined Crossref call returned real journal articles including
`10.1016/j.enconman.2015.06.056`, `10.1016/j.applthermaleng.2022.119566` and
`10.1016/j.enconman.2018.12.051`. Their returned metadata had no usable abstract,
so titles did not become evidence. This validates broad metadata search, not
publisher full-text access or relevance of every returned result.

## Source-support inspection, not just quote matching

The assistant manually inspected selected saved excerpts and surrounding scope;
this is **not independent human/expert review**. No live synthesized report exists,
so model-generated core conclusions cannot honestly be certified or audited yet.
The checks below identify what a future synthesis may and may not infer.

| Saved evidence | Supported interpretation | Unsupported inference / omission |
| --- | --- | --- |
| Biomedical `86dd…`, E1 `[0,1006)` | The paper describes limited study of immediate-postpartum strategies and a need for further investigation. | Does not establish general device effectiveness or safety across patients. |
| Biomedical `86dd…`, E5/E6 | The abstract describes a physics-based microneedle/system-model framework. | Clinical effectiveness is not established by the abstract; detailed evaluation and limitations need the missing body. |
| Biomedical `86dd…`, E3/E4 | A single clinical case is described. | Weak match for device-design research; not evidence for comparative insulin-pump efficacy. |
| Battery `0ee…`, E1 `[51381,52386)` | The text discusses lower temperatures in simulations and potential benefits. | Converting this into proven commercial-pack longevity/safety would overstate the source. |
| Battery `0ee…`, E2 `[22118,23118)` | The paper summarizes earlier thermal-management studies. | Those cited studies were not themselves fetched; treating the summary as direct validation would lose provenance. |
| Battery `0ee…`, E3/E4 | The paper describes integrating thermal dynamics into an MPC approach. | Does not by itself prove universal superiority, real-world safety or patent novelty. |
| Battery `0ee…`, E5/E6 | The abstract reports material-property measurements. | The full experimental method and uncertainty were unavailable; figures/layout are not reconstructed. |
| Library `57c…`, E8 | Exact text comes from a diabetic-ketoacidosis case report. | **Irrelevant to battery thermal management** despite lexical overlap such as “management”. Keep as a documented false positive, not validated evidence. |

Several windows start/end mid-word or mid-sentence. Exact offsets establish
traceability, not context completeness. Results expose the existing lexical
ranker's limits; no frozen evaluation labels were edited or tuned to these cases.
Current library reports list all scanned materials as well as selected evidence;
collection membership is not a relevance claim. Earlier validation outputs may
contain non-journal Crossref records, because immutable snapshots are not rewritten.
The final library selection prefers obtained bodies over later abstract-only
snapshots, retaining their original fetch time/version.

## Real browser checks

Chrome against the actual production build and FastAPI server verified:

- Public query entry, explicit recipient selection/acknowledgement and actual
  Crossref search, with a real `search` stage before completion.
- Evidence excerpts, source links/scope, provenance expansion and report rendering.
- Completed Markdown download to the browser's Downloads directory.
- Page refresh with the run UUID recovering results.
- Actual server process stop/restart, then saved history and battery body evidence
  reopening from disk rather than process memory.
- Local-library submission showing `historical_library` and retrieval times,
  followed by completed JSON download. No console errors/warnings were observed
  in the checked browser session.

A top-level navigation initially hit the existing cross-site guard. It now permits
only a GET navigation to the stateless `/` shell; cross-site API reads/POSTs remain
blocked and are regression-tested. Browser inspection also exposed stale history
status; the final UI refreshes history on completion. No claim is made about a new
mobile/responsive audit in this continuation.

## Tests, tested-only paths and blockers

Final checks: **117 Python tests**, **15 frontend tests**, TypeScript typecheck and
Vite production build passed. Tests include partial paging, filters, XML/metadata
parsing, authentication gating, failed generation and invalid citations,
embedding opt-in/failure without fallback, library reuse, body retention,
corrupt-report rejection, restart/idempotency, approval invalidation and offline
regressions. Normal tests use fixtures and require no external network.

Only fixture-validated: authenticated OPS search and claims/description parsing,
real chat-response model metadata/citation-success contracts, embedding ranking
integration and some failure paths. Fixtures are not live success claims.

Still blocked/unverified:

- **Generation:** no `PATENT_GENERATION_URL` / `PATENT_GENERATION_MODEL` in the
  environment and no local `.env` configuration. The diagnostic reports blocked.
  All real reports are `not_generated`; no live chat model or semantic model
  evaluation is claimed. Needed: approved endpoint/tunnel, generative model name
  and optional token. Embedding models cannot substitute for chat generation.
- **Online embedding:** no explicit authorized endpoint/model configuration;
  integration is fixture-tested, not live-validated in this continuation.
- **Broader patent search/sections:** no EPO consumer key/secret, so no authorized
  live OPS calls or patent claims/description were obtained. Europe PMC PAT calls
  timed out this session. Historical November patent abstracts remain accessible
  locally, but are not presented as successful fresh patent searches.
- **Confidential inventions:** intake/trust/disclosure enforcement is only a
  next-stage design. No confidential entry route or reliable redaction claim.

Reproduce with the commands in [online research](online_research.md). Network
results and access can change. These validations do not complete the original
product goal or establish patentability, infringement or factual correctness.
