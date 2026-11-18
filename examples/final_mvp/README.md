# Tracked final MVP examples

These three deterministic Markdown reports are the public, version-controlled
examples for the semester MVP. They were generated offline from
`data/public_patents_v2/pilot` with BM25, two-stage retrieval, five passage
candidates, and `verification-mode=off`.

| Example | Query | Important interpretation |
| --- | --- | --- |
| [Battery](battery.md) | battery thermal management during charging | Includes a rank-4 marine-maintenance false positive matching only `management`; this is a documented retrieval failure, not evidence of relevance. |
| [Video](video.md) | detecting and tracking objects across video image frames | Demonstrates object/video candidates and exact source spans. |
| [Security](security.md) | secure authentication and encrypted communication between network devices | Demonstrates security candidates and exact source spans. |

Every passage is marked `not_verified`. Scores only order candidates. These
reports do not establish prior art, novelty, validity, infringement, or
patentability. The complete JSON diagnostics remain reproducible local artifacts
and are intentionally not committed because they are substantially larger.

Regenerate local JSON and Markdown reports with:

```bash
conda activate patent-agent-client
python scripts/run_demo_cases.py --output-prefix artifacts/my_final_demo
```

`tests/test_final_mvp.py` regenerates the reports in memory and requires the
tracked Markdown to match exactly, so changes to ranking or report formatting
cannot silently leave stale examples. Dataset identifiers are repository-relative,
so reports do not expose personal checkout paths. `manifest.json` pins report and
source hashes and records the battery false positive separately from generated
candidate text; no expert validation is implied.
