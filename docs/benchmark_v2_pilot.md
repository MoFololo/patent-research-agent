# Benchmark v2 Pilot Results

**Run date:** November 5, 2026
**Corpus:** 60 public U.S. patent applications
**Queries:** 12 across six domains
**Judgments:** 177 pooled title-and-abstract pairs
**Reviewer:** one AI pilot reviewer
**Pool:** union of BM25, plain embedding, and instructed embedding Top-10

## Interpretation boundary

This pilot validates the data, ranking, blind-review, deblinding, validation,
and statistical-analysis workflow. It is not a model-selection benchmark.

The corpus was selected with predeclared CPC prefixes and query terms to create
small topical clusters. The same single AI reviewer labeled all 177 pairs, so
there is no independent agreement measurement. The confidence intervals only
measure variation over these 12 queries; they do not account for reviewer or
corpus-selection uncertainty.

## Aggregate results

The interval is a query-level percentile bootstrap 95% confidence interval
with 10,000 resamples.

| System | Recall@5 | 95% CI | nDCG@5 | 95% CI | MRR | 95% CI |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| BM25 | 0.6463 | [0.5014, 0.7810] | 0.6715 | [0.5121, 0.8227] | 0.7986 | [0.6250, 0.9583] |
| Plain embedding | 0.8058 | [0.6949, 0.9111] | 0.8764 | [0.8196, 0.9271] | 1.0000 | [1.0000, 1.0000] |
| Instructed embedding | 0.8150 | [0.7150, 0.9132] | 0.8927 | [0.8428, 0.9440] | 1.0000 | [1.0000, 1.0000] |

The pilot supports continuing with instructed embedding as the default, but it
does not show a stable instructed-over-plain advantage. Their paired nDCG@5
difference is +0.0163 with a 95% interval of [-0.0228, +0.0581]. Their paired
Recall@5 difference is +0.0093 with an interval of [0.0000, +0.0278].

BM25 trails instructed embedding on this pilot. The paired instructed-minus-
BM25 Recall@5 difference is +0.1688, corresponding to BM25 losing eight
queries and tying four. The instructed-minus-BM25 nDCG@5 difference is +0.2211;
BM25 wins three queries, loses eight, and ties one.

## Domain slices

| Domain | BM25 R@5 | Plain R@5 | Instructed R@5 | BM25 nDCG@5 | Plain nDCG@5 | Instructed nDCG@5 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Distributed security | 0.3611 | 0.5556 | 0.6111 | 0.2931 | 0.9286 | 0.9275 |
| Machine learning and vision | 0.5333 | 0.6333 | 0.6333 | 0.5361 | 0.7243 | 0.7775 |
| Wireless networks | 0.7500 | 0.8333 | 0.8333 | 0.9732 | 0.8888 | 0.9150 |
| Medical devices | 0.8333 | 1.0000 | 1.0000 | 0.6662 | 0.9658 | 0.9053 |
| Energy storage | 0.7750 | 1.0000 | 1.0000 | 0.7973 | 0.8383 | 0.8307 |
| Robotics and control | 0.6250 | 0.8125 | 0.8125 | 0.7633 | 0.9125 | 1.0000 |

Each slice contains only two queries. The values are diagnostics, not domain
performance estimates.

## Judgments and observed failure types

The pool contains 31 highly relevant, 37 partially relevant, and 109 not
relevant judgments. Twelve not-relevant pairs are explicitly marked as hard
negatives, one per query.

Post-review query tags occur as follows:

- broad query: 3;
- semantic drift: 2;
- hard negative promoted: 2;
- Top-5 capacity: 2;
- exact-term advantage: 1;
- exact-term miss: 1;
- representation mismatch: 1;
- ranking error: 1.

## Gate before the formal benchmark

The pipeline is operational. Before scaling to the formal 150–300 patent
benchmark, obtain a second independent reviewer for at least 20–30% of this
pool, calculate weighted Cohen's kappa, and resolve guideline disagreements.
Do not tune RRF or embedding instructions on these 12 pilot queries.

## Reproduce the statistical report

The ranking and analysis reports remain under ignored `artifacts/`; they do not
contain vectors. After restoring the authorized embedding tunnel, regenerate
the BM25, plain, and instructed ranking reports using the commands in
`docs/benchmark_v2.md`, with `data/public_patents_v2/pilot` as the data
directory. Then run:

```bash
conda run -n patent-agent-client python scripts/analyze_benchmark_v2.py \
  --data-dir data/public_patents_v2/pilot \
  --ranking bm25=artifacts/v2_pilot_bm25.json \
  --ranking embedding_plain=artifacts/v2_pilot_embedding_plain.json \
  --ranking embedding_instructed=artifacts/v2_pilot_embedding_instructed.json \
  --gold-annotator reviewer-ai-pilot \
  --bootstrap-samples 10000 \
  --output artifacts/v2_pilot_analysis.json
```
