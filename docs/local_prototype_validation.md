# Local prototype validation — December 3, 2026

This is the minimum functional prototype, with explicit source/model quality
limits. It is not a comprehensive prior-art search or legal assessment.

## Real end-to-end run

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

## Regression and deployment checks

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
