# Benchmark v2 Protocol

## Status and separation from v1

Benchmark v2 is currently at the design-and-tooling stage. The existing
30-patent, 10-query, 108-judgment benchmark remains an immutable regression
set. It must not be enlarged, relabeled, or used to tune v2.

The first pilot corpus is frozen under `data/public_patents_v2/pilot`: 60
patents, 12 pre-ranking queries, and six domains. It validates the mechanics,
not model quality. Its keyword-assisted corpus selection deliberately favors
small relevant clusters and therefore cannot support general performance
claims. Its primary pool and 27.1% partial blind audit are complete; see
`docs/benchmark_v2_pilot.md`. The audit's weighted kappa of 0.6484 is below the
project's 0.70 expansion gate, so the formal corpus expansion is deferred.

The completed v2 target is 150–300 public patents and 25–40 queries across
4–6 technical domains. A practical initial allocation is 30 patents and 5–7
queries in each of six domains:

1. distributed systems and cryptography;
2. machine learning and computer vision;
3. wireless communications and networking;
4. medical devices and diagnostics;
5. energy storage and power electronics;
6. manufacturing, robotics, and control.

Domain names may change during collection, but each query and patent must have
one normalized domain and the final count must remain within the stated range.

## Public sources and representation

Prefer an auditable export from either the
[USPTO PatentsView downloads](https://www.uspto.gov/ip-policy/economic-research/patentsview)
or the
[Google Patents Public Datasets](https://github.com/google/patents-public-data).
Record the export date, query or CPC selection rule, source version, license,
and stable public patent URL. API keys, account tokens, and raw bulk downloads
must not be committed.

Only English title and abstract are used for retrieval and judgment. Claims,
descriptions, assignee names, inventor names, and citation counts are excluded
to keep the representation comparable and reduce review bias.

## Query and corpus construction

- Define queries before examining system rankings.
- Include both terminology-heavy and intent-heavy queries in every domain.
- Prevent near-duplicate family members from dominating the corpus.
- Include lexical hard negatives: the same terms but a different mechanism,
  purpose, operating context, or claimed outcome.
- Do not copy or modify any v1 query or judgment.

Each query receives highly relevant, partially relevant, and not relevant
judgments. At least one adjudicated not-relevant item per query must be marked
as a hard negative.

## Pooling and blind review

Generate complete ranking reports for BM25, plain embedding, and instructed
embedding. Pool the union of each system's Top-10:

```bash
conda run -n patent-agent-client python scripts/evaluate_bm25.py \
  --data-dir data/public_patents_v2 --output artifacts/v2_bm25.json
conda run -n patent-agent-client python scripts/evaluate_retrieval.py \
  --data-dir data/public_patents_v2 --query-mode plain --rank-only \
  --output artifacts/v2_embedding_plain.json
conda run -n patent-agent-client python scripts/evaluate_retrieval.py \
  --data-dir data/public_patents_v2 --query-mode instruction --rank-only \
  --output artifacts/v2_embedding_instructed.json
conda run -n patent-agent-client python scripts/build_benchmark_v2_pool.py \
  --report bm25=artifacts/v2_bm25.json \
  --report embedding_plain=artifacts/v2_embedding_plain.json \
  --report embedding_instructed=artifacts/v2_embedding_instructed.json
```

The review file contains the query, title, abstract, and an opaque candidate
ID. It omits patent IDs, source systems, ranks, and scores. The separate key
contains those fields for later adjudication. Both files live in ignored
`artifacts/`; do not log their text.

Reviewers assign:

- `highly_relevant`: directly addresses the query's mechanism and purpose;
- `partially_relevant`: addresses a material sub-intent or adjacent mechanism;
- `not_relevant`: does not materially answer the query;
- `hard_negative=true`: not relevant despite strong terminology overlap.

If two annotators are available, they review independently. Resolve conflicts
into records with `annotator_id="adjudicated"`; retain the original pseudonymous
ratings so agreement can be measured.

Deblind one or more completed reviewer files into a normalized judgment file:

```bash
conda run -n patent-agent-client \
  python scripts/deblind_benchmark_v2_review.py \
  --review artifacts/reviewer_a.jsonl \
  --review artifacts/reviewer_b.jsonl
```

The command fails if a grade, rationale, hard-negative decision, annotator ID,
or key mapping is missing. Adjudication is a separate human step; append the
resulting `annotator_id="adjudicated"` records before validation.

## Validation and analysis

After adjudication:

```bash
conda run -n patent-agent-client \
  python scripts/validate_benchmark_v2.py
conda run -n patent-agent-client python scripts/analyze_benchmark_v2.py \
  --ranking bm25=artifacts/v2_bm25.json \
  --ranking embedding_plain=artifacts/v2_embedding_plain.json \
  --ranking embedding_instructed=artifacts/v2_embedding_instructed.json
```

The analysis report includes percentile bootstrap 95% confidence intervals,
paired delta intervals, per-query win/loss/tie counts, per-domain metrics,
failure-type counts from `queries.jsonl`, and linearly weighted Cohen's kappa
plus exact agreement for every annotator pair.

The bootstrap resamples queries, not individual judgments. This preserves the
query as the evaluation unit and directly tests whether a difference such as
0.6984 versus 0.6238 is stable across search intents.

Recommended failure types are `exact_term_miss`, `semantic_drift`,
`hard_negative_promoted`, `broad_query`, `representation_mismatch`, and
`top_k_capacity`. Add a type only after reviewing the query-level rankings.
