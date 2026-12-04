# Local prototype reliability and evidence organization

This increment adds task controls and usability improvements to the existing
approved-search prototype. It does not add sources, models, embeddings, GPU
allocations or evaluation datasets. Synthetic tests exercise contracts, not
semantic correctness. Human annotation or report review is not an acceptance
prerequisite for this increment.

## Startup and runtime status

Keep the authorized SSH loopback tunnel on port 8003 running and use
`bash scripts/start_local_prototype.sh` from the repository root. The launcher
checks the project Python interpreter (3.11+) and installed web dependencies,
frontend build, configured model discovery through the tunnel and port 8000.
If the existing app identifies itself and is ready, it is reused; no second
worker is started, even if its model service needs repair. The UI shows the
running app's actual model availability and an explicit configuration/tunnel
recovery action. A port occupied by an unrecognized or unready service fails
closed; inspect it instead of killing an arbitrary process.

`/models` discovery is availability evidence, not proof of a successful chat.
Only actual generation validates the generation path. A stopped app can still
start for saved reports/offline use when model configuration or the tunnel is
unavailable; console and UI display the blocker instead of hiding old reports. Configuration errors name
required variables without returning tokens. The launcher does not start SSH,
change GPU allocations, download weights or grant filesystem permissions.

The authorized service remains Qwen/Qwen3-4B-Instruct-2507 on GPU 5. Its 7.6 GB
cache remains in `/dev/shm/patent-generation-models`. The large persistent mount
`/mnt/biometrics` has space but denies this account access. Root has insufficient
space. A persistent migration therefore remains externally blocked; see
[the existing recovery procedure](local_prototype.md). No ACL or unrelated GPU
process is changed.

## Task states, cancellation and recovery

These recovery/report controls target the online and private invention flows;
the existing offline public tab retains its temporary report behavior. Run one
API worker. Each new job has a private-mode-aware journal with UTC
creation/update times, phase, state, current request category and request counts.
The phases are search, fetch, retrieval, generation and report publication.
A ten-minute cooperative deadline includes queue time. Provider socket timeout
is 20 seconds; each model completion has a 60-second socket timeout. These are
socket inactivity timeouts, not guaranteed wall-clock termination of a remote
server's work. Deadline/cancellation checks occur between stages and requests.

**Cancel task** sends a server request. It first shows `cancelling`; the worker
blocks all subsequent requests/stages and finally records `cancelled`. Already
issued HTTP/model requests may still run until the client returns or times out,
and a remote model server may finish work after the local client disconnects.
The UI explicitly distinguishes this from completed cancellation. A published
immutable report is a commit point; late cancellation does not erase it.

Checkpoints preserve successful search results, fetched documents and selected
evidence. Source failures are retained per paper/patent query; successful results
are not discarded. Refreshing uses the same opaque run URL. After a process crash,
unfinished journals become `interrupted`; no external requests are automatically
resent. Normal API shutdown requests cooperative cancellation. Private history
lists private runs, times, states and regenerated versions separately from public
history. Public history and caches never enumerate private materials.

**Regenerate from saved evidence (no search)** creates a fresh run linked to the
selected parent. It checks saved document hashes and exact excerpt offsets, then
calls only the configured generation model. It does not call source adapters,
search the library, rerank against new material or alter a disclosure plan. If
interrupted before retrieval, saved substantive documents can first be ranked
locally with the same BM25/feature settings; no network search is involved.
The original report, including a generation failure, remains unchanged. A failed
or cancelled task can regenerate if ranked evidence or substantive BM25 source
documents were checkpointed. Without saved substantive material, prepare a new
draft and approve a new search. Missing embedding evidence does not trigger an
automatic BM25 fallback. Automatic search
resume is deliberately not offered.

Submission UUIDs are idempotent for matching private approvals and regeneration
requests, including after restart. Conflicting payloads/parents are rejected.
Only one regeneration of a parent may be active at a time, including when clients
use different UUIDs. The UI retains a submission UUID across a network error;
opening task status/history is safer than submitting a new task.

External HTTP automatic retry limit remains **zero**. HTTP 429, disconnects and
timeouts are reported without a retry storm. The existing one-request-per-second
process throttle is retained and cancellation-aware. Reissuing a search requires
a new explicitly reviewed approval, so neither queries nor recipients can be
silently widened. During a private run the persisted approved envelope is checked
before every further request/stage. Model-only regeneration needs no new search
approval because it sends no request to external research providers.

## Evidence and reports

Online material is split at sentence/paragraph boundaries using original text
offsets. Oversized sentences split at whitespace; an individual token longer than
1,000 characters is necessarily cut to respect the hard window limit. Whitespace
between merged sentences remains part of the exact saved excerpt. Frozen offline
corpora, examples and evaluation code paths are unchanged.

Every model-proposed technical feature receives its own retrieval query using
local BM25. Selected passages are merged by document/offset identity, capped at
eight total and two per document. Relevant positively scoring paper/patent
candidates are offered context space. Feature queries exclude common function
words and require at least two distinct remaining overlapping tokens (one for a
one-token feature). Only the best candidate per feature plus source diversity
is retained; the context is not padded to eight. Zero-score or weak-overlap
results never fill a source quota. This is lexical candidate coverage, not proven relevance. Features with no
selected passage explicitly show insufficient retrieved material.

The report starts with technical features, related candidate evidence, model
coverage/comparison and material limits. Source facts, comparisons/inferences and
material gaps remain separate sections. Every observation is scoped to obtained
abstracts/excerpts. Citation links focus and scroll to the saved original passage,
source link, original offsets and abstract/body scope without losing the private
run URL. Downloadable Markdown uses the same internal citation targets.

Citation IDs, exact quotations, document hashes, offsets and feature coverage
structure are checked automatically. These checks do not establish entailment,
novelty, absence from prior art, legal validity or model semantic correctness.
The small model may omit relevant material or give weak comparisons. No manual
rewrite is substituted for model output.

## Storage boundaries and limits

New journals and checkpoints use atomic replacement within the existing artifacts
root; checkpoint/journal directories use 0700 and files 0600. Private original
input, features, evidence, model output and retries remain under
`artifacts/private`. Existing immutable reports are never overwritten. Live
request counters record categories/counts, not URLs, credentials or prompt text.
The app runs without access logs. This is local-account access control, not
production authentication or encryption.

There is no distributed worker recovery, automatic remote inference cancellation,
full source-search resume, automatic deletion/retention service or semantic quality
certification. Legacy runs without journals still reopen as reports; their former
in-flight states cannot be reconstructed retroactively.
