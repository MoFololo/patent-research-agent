# Local prototype validation — December 3, 2026

This is the minimum functional prototype, with explicit source/model quality
limits. It is not a comprehensive prior-art search or legal assessment.

## Reliability increment: automated checks and real browser execution

This increment is accepted on automated structural/privacy/lifecycle checks and
observed real execution. It does not depend on manual labels, manual report
review or a newly created evaluation dataset. Model meaning remains unverified.
Earlier manual reviews below are historical, not an acceptance gate for this work.

### Automated regression

- Backend: **130 tests passed**. Fixed synthetic examples cover sentence/paragraph
  offsets, long sentences, meaningful feature-token overlap, no context padding,
  deduplication, per-document limits and source-kind coverage.
- Lifecycle tests cover an in-flight cancellation that blocks later sources and
  generation, stale persisted approval during execution, duplicate submissions,
  model failure, immutable parent-linked regeneration with outbound HTTP forbidden,
  process restart and recovery from a fetch-stage checkpoint using local BM25.
- Provider tests simulate HTTP 429, disconnection and timeout. The configured
  automatic external retry bound is zero; each failure makes one request only.
  No retry silently changes queries, recipients or filters. Existing disclosure
  capture tests still cover no approval/no egress, changed queries/recipients,
  canaries in requests/logs and private/public storage isolation.
- Frontend: **19 tests passed**. New tests verify server cancellation and
  evidence-only version generation, plus citation focus/scroll without losing
  the private run hash. TypeScript checking and production build passed.
- Shell syntax and Git diff whitespace checks passed. No frozen evaluation data,
  existing report or unrelated `output/` file was changed.

### Real services and browser flow

The existing authorized Qwen/Qwen3-4B-Instruct-2507 service was reused on GPU 5.
The old local tunnel/app had exited; the same SSH loopback tunnel was restored
without starting another model or GPU job. Read-only inspection still found
`/mnt/biometrics` inaccessible to this account, about 998 GB free there, only
2.4 GB on root, and the existing 7.6 GB cache in RAM. Persistent storage remains
an external permission blocker. No permissions or unrelated processes changed.

The live browser flow used the in-app browser because Chrome extension control
was unavailable. A new fictional insulin-patch input was prepared by the real
model. Edited queries `insulin delivery` and `insulin pump` were reviewed against
Europe PMC papers/patents. Before approval, execution was disabled; editing an
already approved query discarded the prior approval. Only re-review and fresh
approval started the external search. Refreshing during search restored the
correct live phase and current external-request indicator.

Final new-search run: **`122bd846-ea92-400c-971b-f6d314f0a94c`**.
All four real searches succeeded: six papers, five distinct patents, two XML
bodies/nine abstracts retained. The final per-feature BM25 policy selected only
two passages: a paper's LGS/PLGS excerpt and a patent's clock-adjustment abstract.
The cooling-sleeve feature has no lexical candidate; no clinical paragraph was
added to fill a quota. Real synthesis and all three feature assessments completed.
Its journal records six external requests and two model completion requests.

The application was restarted, the report reopened, and its feature headings and
original evidence were displayed. Clicking E2 focused `evidence-e2` and retained
the original private run URL. From this report the browser requested a new model
version using saved evidence only. The resulting version is
**`240c6727-f6d6-431b-a779-b1992fd865fd`**, parent-linked to the final new-search run.
Its journal records **zero external requests and two real model completions**.
Generation and quote checks succeeded. Both versions remain in private history;
the regenerated Markdown was actually downloaded to
`~/Downloads/research-240c6727-f6d6-431b-a779-b1992fd865fd.md`.

An earlier real generation-only trial,
`61abd310-dcfe-4322-b94b-b7cb276b4573`, was cancelled while a model call was in
flight. The UI showed `cancelling` with the in-flight warning, then durable
`cancelled`; the state and evidence-only checkpoint reopened after restart.
No report was published for that cancelled attempt. It is retained as cancellation
evidence, not a completed generation run. Its parent trial
`6c100ecc-e0b2-4564-9516-301e3cece86e` was preserved. That first trial exposed
weak generic-word candidate matches; final selection filters those matches and
does not pad the context.

A later tunnel disconnection was detected by preflight. The improved launcher
still opened the saved-report/offline UI with model-blocked guidance. The same
tunnel was restored; model generation then succeeded without redoing the search.
Running the launcher against the healthy existing app returned successfully and
reused it instead of attempting to bind another worker.

### Reproducible saved-report checks

From the repository root, no network is needed for:

```bash
.venv/bin/python scripts/validate_saved_prototype.py \
  --run-id 122bd846-ea92-400c-971b-f6d314f0a94c
.venv/bin/python scripts/validate_saved_prototype.py \
  --run-id 240c6727-f6d6-431b-a779-b1992fd865fd
```

Both passed document hashes, exact source offsets, citation IDs/quote substrings,
feature coverage structure and generated-report presence checks. This command
validates saved structure only; fixture files cannot attest live execution or
semantic correctness. Real execution evidence is recorded separately above.

Private, ignored outputs:

```text
artifacts/private/runs/122bd846-ea92-400c-971b-f6d314f0a94c/report.{json,md}
artifacts/private/runs/240c6727-f6d6-431b-a779-b1992fd865fd/report.{json,md}
artifacts/private/tasks/<run-id>.json
artifacts/private/checkpoints/<run-id>.json
artifacts/private/validations/reliability-240c6727-f6d6-431b-a779-b1992fd865fd.json
```

No manual correction or review overlay was added to these new model reports.
Cancellation does not retract an already issued request, and client timeouts do
not guarantee remote inference termination. Search resume is not automatic;
retrying external search requires a new approved draft. The original offline
public tab retains its temporary report behavior. The workflow remains a small,
single-worker local prototype, with lexical candidate selection and modest model
quality rather than automatic semantic or legal validation.

## Closeout: fresh UI acceptance and restart recovery

Final UI run: `c08c6978-b211-4605-929b-e5993ed5e0bb` (December 3, 2026).
A fresh original invention was entered in the existing browser UI; this was not
an API-created report merely reopened in the browser. The same fixed fictional
insulin patch and the two reviewed queries from the setup guide were used.

- Real Qwen3-4B preparation returned three technical features and proposed queries.
  Queries were edited to `insulin delivery` / `insulin pump`. The reviewed plan
  visibly listed the Europe PMC endpoint, both source selections, one page,
  three results per query/source and BM25.
- Before approval the run button was disabled. Checking approval and then editing
  queries removed the review and approval controls. Re-review produced an unchecked
  approval and disabled run button. Only a fresh explicit approval started search.
  Backend regression separately captures zero outbound HTTP without approval and
  rejects stale reviews, replaced recipients/settings, and duplicate reservations.
- All four real searches succeeded: six papers, five distinct patents after
  deduplication. Two paper XML bodies and nine abstracts were retained. Patent
  claims/description were not obtained. Eight BM25 excerpts reached the model.
- Real synthesis plus a separate real per-feature model assessment completed;
  configured and reported Qwen3-4B IDs matched. All quotes match saved evidence.
  F1 is conservatively insufficient for the complete sensor/threshold mechanism,
  while acknowledging that LGS/PLGS is mentioned; F2 has related clock-adjustment
  evidence; F3 has insufficient cooling-sleeve evidence.
- The app was stopped and restarted with the launcher, then the original private
  run URL was reloaded. Evidence and the full report reopened. Both Markdown and
  JSON were actually downloaded and their local paths confirmed. Each generated
  observation explicitly displays its obtained-abstract/excerpt scope.

Outputs (private, ignored, not committed):

```text
artifacts/private/runs/c08c6978-b211-4605-929b-e5993ed5e0bb/report.json
artifacts/private/runs/c08c6978-b211-4605-929b-e5993ed5e0bb/report.md
artifacts/private/runs/c08c6978-b211-4605-929b-e5993ed5e0bb/review.md
```

Downloads are `~/Downloads/research-c08c6978-b211-4605-929b-e5993ed5e0bb.{md,json}`.
Reopen at `http://127.0.0.1:8000/#private:c08c6978-b211-4605-929b-e5993ed5e0bb`.

### Main conclusion spot-check

The main source fact and shared time-zone adjustment comparison refer to E1,
US2012078221. Its saved abstract explicitly mentions an external clock, a
user-supplied adjustment and adjustment of delivery times. The short allowed
quotation is truncated; the complete saved E1 excerpt supports those details.
F2 also quotes the relevant complete substring. This is technical overlap within
an obtained abstract, not a complete feature match or claim-scope determination.

The model's limitations still use broad phrases such as "scope of the cited
source". The displayed per-observation scope explicitly restricts these to the
obtained abstract; they must never be read as absence from the full patent.
F1 is conservative and does not fully use related LGS evidence in paper E2.
The report underuses papers and is not a comprehensive synthesis. The cooling
sleeve is an evidence gap, not a novel feature established by this search.
These are visible model quality limits. `semantic_correctness` remains
`not_verified`; no human text replaces the model analysis.

Earlier closeout run `173c35db-c75a-46e1-8d5a-f4f1caded409` passed mechanical
source/model/quote checks but failed manual semantic review: a comparison cited
paper E6 while describing patent E1. It is **not** the accepted semantic demo.
Its original output is retained with a separate `review.md`. The prompt was
simplified to source facts, bounded shared technical elements and source gaps.
The first UI trial `14250219-f070-4ff4-918f-1e2b1d18a47d` also remains preserved.

### Fixed executable real acceptance

The final `scripts/run_local_prototype.py --approve-demo-disclosure` run is
`2203189c-66d9-4242-91be-3ac726e8fb7b`. It used the final committed generation
code and real network sources: six papers, five patents, one XML body and ten
abstracts. All four source searches succeeded. Six captured external requests
matched the approved queries/providers; no original invention or canary was sent.
Preparation, synthesis and per-feature assessment all used the real Qwen3-4B.
The acceptance script exited successfully and requires complete real generation,
paper and patent results, and per-feature coverage. The earlier failed semantic
trial is not substituted for this final run.

The final report's E1 time-zone fact and shared comparison match the saved patent
abstract; E3's LGS/PLGS fact exactly matches the paper quotation. Missing-mechanism
statements remain limited to the obtained abstract by each observation's displayed
scope. F1 is still conservative, F2 has related clock evidence and F3 is a gap.
This does not establish completeness or automatic semantic correctness. Report
hashes, evidence offsets, synthesis quotes and per-feature quotes were independently
rechecked for both final UI and fixed-script runs.

```text
artifacts/private/acceptance.json
artifacts/private/runs/2203189c-66d9-4242-91be-3ac726e8fb7b/report.json
artifacts/private/runs/2203189c-66d9-4242-91be-3ac726e8fb7b/report.md
artifacts/private/runs/2203189c-66d9-4242-91be-3ac726e8fb7b/review.md
```

### Startup and deployment check

The new read-only preflight passed with the existing tunnel and exact model;
missing configuration produces actionable blocked messages and exit 2. It
checks model discovery, not successful chat generation. The launcher was used
for actual restarts. Backend: **122 tests passed**. Frontend: **17 tests passed**;
TypeScript check and production build passed. Shell syntax and diff checks passed.

Interactive authorized SSH inspection confirmed generation on GPU 5 (about
16.2 GB used) and the existing 7.6 GB RAM cache. The service log had no fixed demo
canary. `/mnt/biometrics` has about 998 GB free, but the account's ACL denies
traversal/write access. The root disk has about 2.4 GB free. No migration was
performed, no ACL was changed, and no unrelated GPU process was stopped.
An administrator must provide an accessible account-writable persistent directory
with at least 9 GB free. The exact model recovery procedure remains in the startup
guide. No password or private model material is tracked. `output/` and frozen
corpora/evaluation data were not changed.

## Earlier accepted run (before closeout)


Run ID: `7e8effa3-591b-42bc-9894-f6611070b9ab`.
The fixed fictional demo includes glucose-triggered pump suspension, user-confirmed
clock/time-zone adjustment of basal schedules and a reservoir cooling sleeve.
The user approved Mac storage and use of available GPUs on the supplied server.
The real model prepared three technical features and candidate queries; the
reviewed outbound queries were edited to `insulin delivery` and `insulin pump`.
Only Europe PMC paper/patent endpoints and bounded public document fetching were
approved, one page and three results per query/source, no date filter, BM25.

- Local generation: official `Qwen/Qwen3-4B-Instruct-2507`, vLLM 0.32.0, RTX 4090
  GPU 5, 65% allocation (16,144 MiB observed); Mac uses an SSH loopback tunnel.
  Configured and returned model IDs match.
- Search: six real papers, three real patents. Europe PMC MED succeeded for both
  reviewed queries. PAT timed out for the first query and succeeded for the
  second. No automatic retry, widening or fabricated result was used.
- Text: one paper XML body, eight abstract-only records; an attempted additional
  paper body timed out and its abstract was retained. Patent claims/full texts
  were not obtained from the historical Europe PMC PAT collection.
- Local BM25 selected eight real excerpts. The original invention was used for
  local ranking and comparison, while the source adapters received only the
  approved queries and parameters.
- Real model synthesis produced findings, similarities/differences and an evidence
  gap, with exact quote strings selected from saved evidence. Citation IDs, quote
  substrings, saved text hashes and evidence offsets passed checks.
- Captured all six external HTTP requests, including destination, headers
  and body checks. No external request occurred before approval; the original
  invention and its private canary were absent from outbound traffic. The actual
  encoded search expressions and page sizes matched the approved plan. Trusted
  SSH model traffic carries raw input as intended. The service log contained no
  demo canary. Normal tests separately capture logs and failure responses.
- Browser verification reopened the saved run by its private URL, displayed exact
  abstract/body evidence, rendered the real report, and downloaded Markdown to
  the browser's Downloads directory. Both Markdown and JSON download controls
  were present. API tests also verify reopened private evidence and downloads.

Local outputs, deliberately untracked:

```text
artifacts/private/acceptance.json
artifacts/private/runs/7e8effa3-591b-42bc-9894-f6611070b9ab/report.json
artifacts/private/runs/7e8effa3-591b-42bc-9894-f6611070b9ab/report.md
artifacts/private/runs/7e8effa3-591b-42bc-9894-f6611070b9ab/review.md
artifacts/private/runs/7e8effa3-591b-42bc-9894-f6611070b9ab/reviewed_report.md
```

`reviewed_report.md` adds a clearly separate manual review above the unchanged
model report. No model claim was silently corrected or replaced by fixture text.
The actual private draft is the durable record of original input and approval.

## Main-claim review and remaining quality limits

The shared clock-adjustment mechanism and the first factual finding correspond
to the retained US2012078221 abstract (E1) and the fictional invention's explicit
clock-adjustment feature. The second source fact extends past its short quoted
option but is present in the complete E1 excerpt.

The glucose-suspension comparison is justified only as a contrast with the saved
patent abstract. Wording such as “the source only describes” is too broad if read
as a statement about the complete patent. Full claims and description were not
obtained. Paper E3 also explicitly mentions LGS/PLGS, so glucose suspension is not
shown to be unique to this invention. The generated analysis concentrates on E1;
it does not adequately synthesize every paper or the cooling-sleeve feature.
These are recorded limits, not a claim of comprehensive semantic validation.
Automatic `semantic_correctness` remains `not_verified`.

The cached Qwen3-0.6B model was tried first as requested, but confused source facts
with invention details. Its report is not an accepted semantic demonstration.
Early 4B trials also made unsupported comparisons or modified quotations. Invalid
quotes were rejected. The final implementation constrains exact quote choices and
requests bounded observations, while still requiring manual review of meaning.
No external LLM or Mac generation model was substituted.

## Earlier regression and deployment checks

- Backend: **121 tests passed** (`python -m unittest discover -s tests`).
- Frontend: **17 tests passed** (`pnpm --dir frontend test`).
- TypeScript and production build passed (`pnpm --dir frontend build`).
- `bash -n scripts/serve_generation.sh` and `git diff --check` passed.
- Disclosure regression covers trust-disabled intake, zero pre-approval egress,
  stale/replaced reviews, changed recipients/query/limits, false/mutated approval,
  one-shot restart reservation, unexpected run fields, source failures, canaries
  in captured requests/logs, private file modes and report recovery/downloads.
- Existing offline/public functions and frozen evaluation data were preserved.
  Fixture-backed regression tests are distinct from the real acceptance run.

Deployment remains temporary: the server root disk has approximately 3 GB free,
and this account cannot write the large mounted disk. The 7.6 GB generation model
is cached in a dedicated `/dev/shm` directory with ample RAM; reboot removes it.
A writable persistent directory with at least 9 GB free is needed for durable
model storage. Startup/redownload commands are in [the setup guide](local_prototype.md).
No existing embedding service was found running during inspection, and no
embedding cache/configuration or unrelated job was stopped or replaced. EPO OPS
credentials remain optional and unconfigured; worldwide patent coverage has not
been validated. The prototype's permissions/approval checks are not production
confidentiality certification or automatic anonymization.
