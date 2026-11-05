# Public Patent Retrieval Baseline

**Run date:** November 5, 2026
**Embedding model:** `Qwen/Qwen3-Embedding-4B`
**Corpus:** 30 public patent titles and abstracts
**Queries:** 10 public queries
**Embedding ranking:** exact cosine similarity with NumPy
**Lexical baseline:** Okapi BM25 (`k1=1.5`, `b=0.75`)
**Fusion:** Reciprocal Rank Fusion with fixed rank constant 60

## Scope and Judgments

The evaluation pool contains 108 manually reviewed query-patent pairs: 37
highly relevant, 31 partially relevant, and 40 not relevant. Review used only
public titles and abstracts. The judgments measure retrieval relevance; they
are not legal conclusions about prior art, anticipation, obviousness,
infringement, validity, or claim scope.

This is a 30-document, 10-query seed benchmark in a narrow distributed-ledger
and security domain. Its results cannot be treated as estimates of performance
on a real patent collection.

## Metrics

The five primary metrics measure different properties:

- Recall@5 measures relevant-document coverage in the first five results.
- Recall@10 measures wider relevant-document coverage in the first ten.
- nDCG@5 measures graded relevance and ordering quality near the top.
- nDCG@10 measures graded relevance and ordering over the wider result set.
- MRR measures the rank of the first relevant result.

Recall and MRR treat grades 1 and 2 as relevant. nDCG uses grade 2 for highly
relevant, 1 for partially relevant, and 0 for not relevant, with gain
`2^grade - 1`. These metrics cannot replace one another. Capacity-Normalized
Recall may be useful diagnostically but is not a primary selection metric.

## Five-System Comparison

All embedding systems use `title + "\n\n" + abstract`. The instructed query is:

```text
Instruct: Retrieve patents relevant to this patent search query.
Query: <query>
```

| System | Recall@5 | Recall@10 | nDCG@5 | nDCG@10 | MRR |
| --- | ---: | ---: | ---: | ---: | ---: |
| BM25 | 0.5205 | 0.7824 | 0.7622 | 0.7977 | 0.9000 |
| Plain embedding | 0.6238 | 0.7929 | 0.8766 | 0.8852 | 1.0000 |
| **Instructed embedding** | **0.6984** | **0.9014** | **0.9734** | **0.9513** | **1.0000** |
| BM25 + plain embedding RRF | 0.6256 | 0.8058 | 0.8798 | 0.8854 | 0.9500 |
| BM25 + instructed embedding RRF | 0.6298 | 0.8843 | 0.8834 | 0.9089 | 0.9500 |

Instructed embedding satisfies the working expectations of Recall@5 at least
0.65, nDCG@5 at least 0.85, MRR at least 0.95, and a Recall@5 advantage over
BM25 of at least 0.05. It has the best Recall@5 and nDCG@5, so the rule allowing
at most a 0.01 nDCG@5 gap from the best system is also satisfied.

Top-5 emphasizes front-page quality and limited result capacity. Top-10 shows
whether relevant patents were missed entirely or merely placed slightly lower.
For example, instructed embedding rises from Recall@5 0.6984 to Recall@10
0.9014.

## Instructed Embedding and Latency

The instruction improves every aggregate retrieval metric without reducing
nDCG or MRR:

| Metric | Plain | Instructed | Change |
| --- | ---: | ---: | ---: |
| Recall@5 | 0.6238 | 0.6984 | +0.0746 |
| Recall@10 | 0.7929 | 0.9014 | +0.1085 |
| nDCG@5 | 0.8766 | 0.9734 | +0.0968 |
| nDCG@10 | 0.8852 | 0.9513 | +0.0661 |
| MRR | 1.0000 | 1.0000 | 0.0000 |

The query strings were not manually rewritten after seeing results.

| Measurement | Plain | Instructed |
| --- | ---: | ---: |
| Document embedding total | 0.5077 s | 0.3145 s |
| Document embedding per document | 0.0169 s | 0.0105 s |
| Query embedding total | 0.0891 s | 0.1727 s |
| Query embedding per query | 0.0089 s | 0.0173 s |
| Total embedding | 0.5968 s | 0.4872 s |

These are separate wall-clock runs through the SSH tunnel. The document text is
identical, so the document-time difference reflects normal runtime variation,
not an algorithmic benefit from query instruction.

## RRF Method and Result

RRF fuses the full 30-document rankings, never raw cosine and BM25 scores:

```text
RRF(document) = 1 / (60 + embedding_rank) + 1 / (60 + bm25_rank)
```

The constant 60 is fixed, not tuned on these queries. Equal RRF scores use the
stable corpus order. Fusion takes less than one millisecond for all ten queries.

RRF demonstrates that BM25 and embedding retrieve complementary material, but
the fixed equal-weight fusion is not the best default here. RRF improves plain
Recall@5 only from 0.6238 to 0.6256 and lowers MRR to 0.95. Fusing BM25 with the
stronger instructed ranking reduces Recall@5, nDCG@5, and MRR relative to
instructed embedding alone.

## Focused Error Analysis

### q04 — smart contracts

Plain embedding retrieves four of six relevant patents in the first five;
BM25 retrieves five. This is an **exact-term advantage**: repeated terms such
as “smart contract,” “blockchain,” and “decentralized” make lexical matching
effective. The instructed query fixes the gap, reaching Recall@5 0.8333 and
nDCG@5 0.9808. Both RRF variants also reach Recall@5 0.8333, but their nDCG@5
is only 0.8250 because they inherit BM25's weaker ordering. This is partly an
**incomplete Top-5 capacity** issue rather than a failure to find the sixth
document; all systems reach Recall@10 1.0.

### q09 — privacy and anonymization

Embedding has a **semantic-match advantage**. It connects anonymization,
pseudonymization, confidentiality, encrypted processing, and removal of
personal information. BM25 ranks a generic distributed smart-contract patent
first because the query is **broad** and its exact terms are sparse across the
relevant abstracts. Instructed embedding reaches Recall@5 0.6667, nDCG@5
0.9521, and MRR 1.0; BM25 has 0.1667, 0.2345, and 0.5.

RRF damages q09. The BM25 false positive is also fifth in the instructed list,
so joint rank support moves it to first. RRF-instructed keeps Recall@5 0.6667
but drops nDCG@5 to 0.6283 and MRR to 0.5. This is a clear **ranking error** and
shows that unsupervised equal fusion can amplify a shared false positive.

### q10 — compliance and immutable audit trails

Plain embedding has a **representation mismatch**: broad blockchain and smart-
contract concepts outrank domain-specific compliance, audit, event integrity,
and record-trail patents. Its Recall@5 is 0.25. Instructing the query improves
Recall@5 to 0.50 and nDCG@5 from 0.5454 to 0.9307 without changing the text
manually. RRF fixes plain embedding partially (Recall@5 0.3750) and preserves
instructed Recall@5 0.50, but still orders results worse than instructed
embedding alone. The remaining gap is also an **incomplete Top-5 capacity**
issue: instructed Recall@10 is 0.625.

## Failure-Type Summary

- **exact-term advantage:** BM25 helps when query and patent terminology align,
  especially q04 and q10.
- **semantic-match advantage:** embedding dominates when relevant patents use
  varied privacy and security language, especially q09.
- **broad query:** q09 and q10 cover several technical sub-intents.
- **incomplete Top-5 capacity:** several queries have six to nine judged-
  relevant patents, so five results cannot contain all of them.
- **ranking error:** fixed RRF promotes the shared q09 false positive.
- **representation mismatch:** plain q10 embeds generic blockchain language
  more strongly than compliance and audit intent.

## Recommendation

Use instructed title-plus-abstract embedding as the default. It is the highest
or near-highest coverage system, has the best nDCG, keeps MRR at 1.0, avoids the
q04 plain-query weakness, preserves the q09 semantic advantage, and improves
q10 without adding fusion complexity.

Do not enable fixed equal-weight RRF by default. Keep it as a transparent
baseline demonstrating complementarity. Before revisiting fusion, expand the
benchmark to more patent domains and substantially more queries; this test set
is too small to tune or validate fusion weights safely.

## Reproduce

```bash
conda run -n patent-agent-client python scripts/evaluate_bm25.py
conda run -n patent-agent-client \
  python scripts/evaluate_retrieval.py --query-mode plain
conda run -n patent-agent-client \
  python scripts/evaluate_retrieval.py --query-mode instruction
conda run -n patent-agent-client python scripts/compare_retrieval.py
```

The unified machine-readable report is generated at
`artifacts/retrieval_comparison.json`.
