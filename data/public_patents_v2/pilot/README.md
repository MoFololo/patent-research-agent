# Benchmark v2 Pilot

This directory freezes the pre-ranking pilot corpus and queries:

- 60 public U.S. patent applications;
- 12 queries written before inspecting any retrieval rankings;
- six domains, with 10 patents and two queries per domain;
- title and abstract as the only retrieval representation.

The records come from the January 2016 sample of the
[Harvard USPTO Dataset](https://huggingface.co/datasets/HUPD/hupd) at commit
`f570a84b03663180b6034c1f7f4c15864f94385e`. HUPD is distributed under
CC-BY-SA-4.0. `metadata.json` pins the downloaded archive by SHA-256.

Selection used predeclared CPC prefixes and two predeclared term sets per
domain. The term sets intentionally create small topical clusters suitable for
testing the review workflow. This introduces selection bias, so the pilot must
not be reported as a representative model-quality estimate.

Exact duplicate titles are excluded. Only title, abstract, CPC codes, public
identifiers, and provenance are retained; claims, descriptions, people, and
examiner data from the source archive are discarded.

Validate the frozen corpus:

```bash
conda run -n patent-agent-client \
  python scripts/validate_benchmark_v2_pilot.py
```

The three-system pool contains 177 primary judgments: 31 highly relevant, 37
partially relevant, and 109 not relevant, including one hard negative per
query. A second blinded AI pass reviewed 48 pairs (27.1%). Exact grade
agreement was 75.0% and linearly weighted Cohen's kappa was 0.6484. The audit
is diagnostic because neither reviewer is an independent domain expert. The
primary judgments, audit judgments, and conflict adjudications are retained
separately. Results and limits are documented in
`docs/benchmark_v2_pilot.md`.
