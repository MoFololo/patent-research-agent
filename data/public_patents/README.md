# Public Patent Retrieval Seed Set

This directory contains a small, public-data benchmark for developing and
checking patent retrieval. It contains 30 United States patent records and 10
manually written search queries. Each query has three relevance labels.

Only patent identifiers, titles, abstracts, provenance, and relevance labels
are stored. No claims, full descriptions, private invention disclosures, or
other confidential material are included.

## Files

- `patents.jsonl`: one patent per line, with `patent_id`, `title`, `abstract`,
  `source_url`, `source_dataset`, and `source_row_index`.
- `queries.jsonl`: one query per line, with `query_id`, `query`, and
  `relevant_patent_ids`.
- `graded_judgments.jsonl`: first-round pooled title-and-abstract relevance
  judgments for embedding, BM25, and the original labels.
- `graded_judgments_variants.jsonl`: additional judgments introduced by the
  query and document representation experiment.
- `metadata.json`: dataset-level provenance, counts, and safety metadata.

## Provenance

The records were selected from rows 0-99 of the public
[`ExponentialScience/DLT-Patents`](https://huggingface.co/datasets/ExponentialScience/DLT-Patents)
dataset. Source row indexes are pinned so the collection can be reproduced.
Each record also includes a stable Google Patents page for inspection of the
underlying public patent publication.

Rebuild from the Hugging Face rows API:

```bash
conda run -n patent-agent-client \
  python scripts/collect_public_patents.py
```

To rebuild from a previously saved rows API response:

```bash
conda run -n patent-agent-client \
  python scripts/collect_public_patents.py \
  --source-json /path/to/rows-response.json
```

## Labeling Scope

Labels were manually curated using only titles and abstracts. The completed
pool contains 108 query-patent judgments: 37 highly relevant, 31 partially
relevant, and 40 not relevant. A label is for retrieval evaluation only. It is
not a legal conclusion about anticipation, obviousness, infringement,
validity, claim scope, or prior-art status.

## Limitations

- This is a small seed set, not a representative sample of all patent domains.
- All records concern distributed-ledger or adjacent security technologies.
- Selection from one 100-row source window introduces sampling bias.
- Unlabeled patents must not automatically be treated as legally irrelevant.
- The labels should be reviewed before this benchmark is used for important
  model-selection decisions.
