# Two-stage public patent candidate research

## Current default and schema 3

Public/fictional query → title+abstract patent candidates → body passage ranking
→ traceable candidate excerpts → Markdown/JSON → human judgment.
`--verification-mode off` is the default and never constructs or calls a verifier.
BM25 is fully offline; embedding retains loopback-only access, instructed queries,
content-hash caching and exact cosine. No external search or generation occurs.

Stage one defaults to 20 candidates. Stage two ranks abstract/claims/description
chunks only within those patents; title-only chunks are excluded. Passage ranks
are global before selection, with one passage per patent and Top-5 by default.
Off selects by ranking and cap without heuristic filtering; it returns
`no_candidate_passages` if there are no rankable body passages. Every result is
`verification_status: not_verified`, `verification_method: none`.

Schema 3 includes query, report_status, retrieval_method, verification_mode,
patent_candidates, candidate_passages, candidate_diagnostics, configuration,
limitations and deterministic run_metadata (source hashes and offset conventions).
All original source fields and two-stage ranks/scores are retained. `evidence`
and `status` remain deprecated compatibility aliases, not verification claims.
Scores are ranking values, never legal/technical relevance probabilities.
Matched query terms are sorted lowercase ASCII token intersections only.
Embedding without lexical overlap says
`semantic retrieval candidate; no strong lexical overlap`.

`--verification-mode lexical` explicitly enables the unchanged experimental
heuristic below. Each direct/partial/rejected result has
`experimental_heuristic: true`; no professional verification is claimed.
Rejected passages stay in JSON diagnostics, outside the Markdown main list.
No accepted results yields `insufficient_evidence` in this mode only.

See [final project report](final_project.md) for the full submission narrative.
Run `python scripts/run_demo_cases.py` for three offline public examples with
unique output names, or supply `--output-prefix artifacts/my_final_demo`.
[Tracked public examples](../examples/final_mvp/README.md) contain the three
Markdown reports and hash manifest; `artifacts/` contains only local reproducible
outputs. The battery rank-4 marine-maintenance passage matches only `management`
and is explicitly documented as a retrieval false positive. Dataset identifiers
are repository-relative to keep personal checkout paths out of public reports.

## Verifier contract and current limits

`verification.py` defines an `EvidenceVerifier` protocol with
`verify(query, raw_excerpt) -> Verification`; it receives neither labels nor
scores. `LexicalVerifier` implements version `lexical-facets-v1`:

1. English ASCII tokens, an explicit stop-word list and a small versioned alias
   table produce informative terms. No benchmark labels or learned parameters
   are consulted. For example, cooling/heat/temperature share a thermal term.
2. Split at the first during/for/using/within/inside/across/between clause into
   mechanism and purpose/context terms. Without a usable clause, the first
   informative term is the context anchor and the rest are mechanism terms.
3. Mechanism match requires at least half the mechanism terms and at least two
   distinct matches (one when the mechanism facet has only one term). Context
   match requires at least half its terms. Acceptance needs both facets and at
   least two distinct informative matches overall.
4. Matching every requested informative term yields `direct`; a passing but
   incomplete match yields `partial`. Otherwise the result is `rejected` with a
   reason. Single-term queries abstain. Any no/not/without/never/excluding token
   in query or excerpt conservatively requests manual review.

Every result includes `mechanism_match`, `purpose_or_context_match`,
`rejection_reason`, `verification_method`, matched/missing terms, facet terms and
facet strategy. `direct` means full **lexical** coverage, not semantic entailment.
The fallback facet split can be wrong, aliases can overmatch, negation handling
is deliberately crude, and word co-occurrence does not prove a relation. Long
claims, dependent claims, paraphrases, formulas and multilingual text are not
reliably verified. Rule filtering can eliminate valid passages and still accept
irrelevant ones; the measured external result below makes this explicit.

In explicit lexical mode, `battery thermal management during charging` returns zero
accepted evidence and `insufficient_evidence`. Its thermal passages lack explicit
charging context, and the cathode charging passage lacks a thermal mechanism.
The unrelated MOBILE COMMUNICATIONS RESOURCE MANAGEMENT SYSTEM title is never
evidence. This abstention does not mean relevant prior art does not exist.

## Normalization, offsets and cache

`documents.py` accepts public/fictional `metadata.json` plus `patents.jsonl`.
Patents require unique IDs and HTTP(S) source URLs; title, abstract, claims and
description are strings or null. Missing fields emit no chunks. Whitespace,
control characters and BOM collapse to spaces; technical symbols, punctuation
and case are retained. There is no NFKC or guessed repair of missing characters.

Defaults are 1,000 normalized Unicode code points and 150 overlap, confined to
one section. Windows may split words/sentences. IDs remain SHA-256 of the
normalization version, patent ID, section, raw span and excerpt, independent of
corpus ordering. Source spans are zero-based, end-exclusive into the original
section string. Markdown fences preserve raw excerpts literally.

The embedding cache stores vectors keyed by SHA-256 of exact input, together
with model, dimension, endpoint, encoding and generation configuration. The new
`two-stage-v1` configuration records patent/passage representations, query
instruction, normalization and chunk settings. Incompatible old single-stage
caches fail rather than silently reusing vectors. Default new cache:
`artifacts/two_stage_embeddings.json`. PatentMatch evaluation has a separate
cache/config because its inputs are exported whole passages. Repeated runs reuse
patent, query and passage vectors; only new inputs are computed. Finite dimensions
and nonzero vectors are validated; writes replace atomically. Single writer only,
no eviction, and changed weights under the same model name are undetectable.

CLI output/cache paths must be distinct files within ignored `artifacts/`.
Reports never overwrite existing files. Library callers manage their own paths.
Dataset metadata must explicitly declare boolean `contains_confidential_data:
false`; supported classification fields must say public/fictional/synthetic.
This is a declaration boundary, not semantic confidentiality detection. Queries
must also be public/fictional. No input text or vectors are added to debug logs.

## Commands

Use the existing Conda environment (system Python lacks NumPy):

```bash
conda activate patent-agent-client
python scripts/run_public_research.py \
  --query "battery thermal management during charging" \
  --data-dir data/public_patents_v2/pilot \
  --retriever bm25 --verification-mode off --candidate-k 20 --top-k 5 \
  --json-output artifacts/demo_battery.json \
  --markdown-output artifacts/demo_battery.md
```

Choose fresh output filenames if these already exist. The video query
`detecting and tracking objects across video image frames` returns 5 unverified
candidates by default (historically 4 in lexical mode). Embedding mode adds `--retriever embedding --cache
artifacts/two_stage_embeddings.json` and requires the trusted local service/tunnel.
The offline path makes no network requests.

```bash
# Offline evaluation plus read-only reuse of the existing instructed baseline:
python scripts/evaluate_two_stage.py --retriever bm25 \
  --instructed-rankings artifacts/v2_pilot_embedding_instructed.json \
  --output artifacts/two_stage_evaluation_recheck.json

# Live/cached instructed embedding evaluation, when the GPU endpoint is restored:
python scripts/evaluate_two_stage.py --retriever embedding \
  --output artifacts/two_stage_embedding_evaluation.json

python -m unittest discover -s tests -v
```

The historical evaluator explicitly opts into lexical mode and uses unchanged `reviewer-ai-pilot` primary judgments, grade > 0 as
relevant, unjudged as 0, and nDCG gains `2^grade - 1`. MRR uses the full patent
ranking, not the Top-20 truncation. Audits/adjudications remain separate, untouched
records; no new automatic rule statuses are written as benchmark labels.
Pilot labels are patent-level, so no passage metrics are invented for the pilot.
Legacy instructed ranking reuse validates query text, complete patent ID sets,
representation and instruction configuration, and records the input hash. The
legacy file lacks an original corpus-content hash, so that association cannot be
fully reverified. Reuse provides patent metrics only, never passage embeddings.

## Frozen PatentMatch external evaluation

The official [HPI dataset page](https://hpi.de/en/database-group/projects/data-integration-projects/web-science/paar-patent-analysis-and-retrieval/patentmatch/)
links the public HiDrive distribution. The [authors' paper](https://hpi.de/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2021_risch_patentmatch.pdf)
states the dataset is CC-BY-4.0. Attribution, license, pinned source-code commit,
archive/member/subset SHA-256 hashes and selection rule are recorded in
[`data/patentmatch_small/metadata.json`](../data/patentmatch_small/metadata.json).
This is actual downloaded PatentMatch data, not a synthetic substitute.

Only 12 claims from distinct applications and 24 labeled pairs are retained
(about 74 KB JSONL, including provenance). Claims are selected in ascending hash
order of application ID plus exact claim text, with exactly one positive and one
negative distinct passage; no retrieval or verifier result influences selection.
Original exported rows, record numbers and row hashes are retained. Export label
1 maps to X positive and 0 to A background negative; neither is a rule status.
The source TSV already contains upstream text processing. Offsets here are into
its `text_b` field, **not** reconstructed offsets into the original patent.
Public patent links use the provided cited-document ID, without invented kind
codes. Complete source title/abstract is unavailable in this export, so this is
a passage-retrieval diagnostic, not an end-to-end patent-stage benchmark.

All 24 unique passages form one corpus for each of the 12 claims. Ranking just
the two labeled alternatives would make Recall@5 trivial and is not done.
Cross-query passages are unjudged and treated as zero, so these are small,
conditional diagnostic metrics, not comprehensive prior-art recall.

Reproduce into a new directory; raw archives remain ignored and uncommitted:

```bash
# The only command that optionally downloads external data:
python scripts/import_patentmatch_subset.py --download \
  --archive artifacts/patentmatch_test_ultrabalanced.zip \
  --output-dir artifacts/patentmatch_reimport

# Or import an already downloaded archive without network:
python scripts/import_patentmatch_subset.py \
  --archive artifacts/patentmatch_test_ultrabalanced.zip \
  --output-dir artifacts/patentmatch_reimport
```

The importer uses anonymous access to that exact public share, caps archive size,
checks pinned ZIP/TSV hashes, refuses existing output directories and never logs
access tokens. Download failure blocks import; fixtures only test the importer
and are never reported as external evaluation results.

## Acceptance results — November 16, 2026

Full suite: **65 tests passed**. Tests cover title exclusion, candidate isolation,
rejected non-padding, fewer-than-K/empty output, both-stage ranks/provenance,
instructed cache reuse/mismatch, verifier independence from scores, import
fixtures/hashes/overwrite refusal, frozen external data and metric calculations.
New offline tests prohibit HTTP. No live cloud/GPU calls are part of the tests.

| Evaluation | Recall@5 | nDCG@5 | MRR |
| --- | ---: | ---: | ---: |
| Pilot patents, instructed embedding (existing frozen ranks) | 0.8150 | 0.8927 | 1.0000 |
| Pilot patents, BM25 (new offline run) | 0.6463 | 0.6715 | 0.7986 |
| PatentMatch passages, BM25 before verification | 0.9167 | 0.7207 | 0.6599 |
| PatentMatch passages, BM25 after verification | 0.0000 | 0.0000 | 0.0000 |

Pilot verification over 270 ranked candidate passages across 12 queries:
**0 direct / 14 partial / 256 rejected**. PatentMatch over 288 query–passage
pairs: **0 direct / 1 partial / 287 rejected**; within raw Top-5 only:
**0 / 1 / 59**. The single accepted external pair has negative gold; all positive
pairs were rejected. These results demonstrate plumbing and abstention, not
validation quality. Do not tune on this frozen test slice.

The local embedding endpoint `127.0.0.1:8002` was unavailable even outside the
network sandbox. New two-stage and PatentMatch embedding results remain blocked
until service/tunnel restoration. The primary patent baseline above is explicitly
reused historical ranking data. PatentMatch download/import itself is complete.

Outputs are `artifacts/two_stage_evaluation.json`, the empty battery report, and
`artifacts/two_stage_video_research.{json,md}` (4 candidates). Existing benchmark
metrics and reviews were not regenerated or overwritten. Current acceptance: 86 tests pass;
three offline demos each return 20 patent candidates and 5 unverified passages.
Next: complete the final demonstration and project report. More verification,
professional annotation and live embedding evaluation remain future work.


## Installed CLI and output transaction

See [installation and error codes](../README.md#install-and-run-the-offline-mvp).
`patent-research research` / `patent-research demo` share implementation with the
legacy scripts. Defaults are relative to the working directory; reports/cache
stay inside its `artifacts/`. The wheel does not bundle data. Explicit `--data-dir`
is required when the default public corpus is absent.

Report pairs and demo batches are fully rendered before any write, then published
from complete temporary files without overwrite. Handled failures roll back only
owned reports; caches survive. This is not a crash-atomic multi-file transaction.
Markdown rendering lives in `reporting.py`, re-exported by `research.py`.
BM25 keeps first-occurrence token order and existing document-order tie breaks.
