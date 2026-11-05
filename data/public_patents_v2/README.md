# Public Multidomain Patent Retrieval Benchmark v2

This directory reserves the tracked, reviewed benchmark v2 dataset. It is not
populated yet. `metadata.json` records the frozen design targets; scripts fail
closed until the real corpus, queries, and adjudicated judgments are present.

The completed directory will contain:

- `patents.jsonl`: 150–300 public patents with identifier, title, abstract,
  source URL, source dataset, CPC codes, and one normalized domain.
- `queries.jsonl`: 25–40 public queries with query ID, domain, query text, and
  any post-review failure-type labels.
- `judgments.jsonl`: one query-patent-annotator judgment per line with grade,
  rationale, and a `hard_negative` boolean.

No v1 files are inputs to this directory. The two v1 judgment files are pinned
by SHA-256 in the test suite so their existing 108 pairs cannot change
silently.

Use only title and abstract as document text. Do not store claims, descriptions,
embedding vectors, confidential disclosures, or reviewer identities beyond a
pseudonymous annotator ID.

See `docs/benchmark_v2.md` for collection, pooling, blind review, adjudication,
validation, and statistical analysis instructions.
