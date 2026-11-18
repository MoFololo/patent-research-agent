# Frozen PatentMatch small passage subset

This is a real external test subset: **12 claims from distinct applications and
24 labeled claim–passage pairs**, selected without consulting any retrieval or
verification result. It is not synthetic data and not a new human review.

Source: [HPI PatentMatch](https://hpi.de/en/database-group/projects/data-integration-projects/web-science/paar-patent-analysis-and-retrieval/patentmatch/),
public [HiDrive distribution](https://my.hidrive.com/share/rwfam92omy),
`patentmatch_test_ultrabalanced.zip` / `patentmatch_test_ultrabalanced.tsv`.
Dataset attribution: Julian Risch, Nicolas Alder, Christoph Hewel and Ralf Krestel,
*PatentMatch: A Dataset for Matching Patent Claims & Prior Art* (2021).
The [authors' paper](https://hpi.de/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2021_risch_patentmatch.pdf)
releases the dataset under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
This subset retains exact exported fields; changes are selection, packaging,
content hashes, derived links and evaluation IDs. No legal judgments are added.

## Frozen source and selection

- Source-code documentation revision: `99d626a4aa7ef8ed1476dc5c0ee087ed1857bafc`.
- ZIP SHA-256: `267e85f2ebd306c3a52d0d2eb9640777a3855dd7e78b75978d0dda0109ab440a`.
- TSV SHA-256: `9ea9d6397fe7a6bad5ca76dce3d92fb47583a3c97e3c6b363439426e9db73165`.
- Subset SHA-256: `086f2ed400d87cb8e19ff06626494d953dbc3137415c5a68a216e2c4b4a6b684`.

Group by exact application ID and claim text; require exactly one label-1 and
one label-0 record with distinct passage text. Sort groups by SHA-256 of canonical
JSON `[application_id, claim_text]`, select the first 12 distinct applications.
The raw distribution contains 5,068 rows / 2,534 paired claims. The large archive
and complete TSV are not stored in this data directory. `metadata.json` records
all source, license and selection information.

`pairs.jsonl` retains original records and their canonical hashes, one-based TSV
**record** numbers (excluding the header), raw claim/passage text, and stable
query/passage IDs. Record numbers are CSV records, not physical text lines.
The original `claim_id` includes label-specific identifiers, so grouping uses
application ID plus claim text instead. Export label `1` is X positive and `0`
is A background negative. These are frozen dataset labels, not direct/partial/
rejected verifier statuses. Source offsets refer to exported `text_b` only;
no original patent paragraph numbers or full-document offsets are invented.
The export was already text-processed upstream. Cited patent links use the
provided identifiers without inventing publication kind codes.

## Reproduction

```bash
conda activate patent-agent-client
python scripts/import_patentmatch_subset.py --download \
  --archive artifacts/patentmatch_test_ultrabalanced.zip \
  --output-dir artifacts/patentmatch_reimport
```

For an existing ZIP, omit `--download`. The importer checks both pinned hashes
and refuses an existing output directory. It never silently replaces this freeze.
This is the only new command that downloads external data; evaluation is local.

## Evaluation limits and result

Every claim searches all **24** unique passages, avoiding a trivial two-candidate
Recall@5. Only its two original passages are judged; cross-query passages are
unjudged and treated as zero. Complete title/abstract is unavailable in the
export, so this validates passage retrieval separately, not patent-stage recall.
The small hash-selected sample is not representative and must not be used to
tune rules or model parameters.

BM25 before filtering: passage Recall@5 **0.9167**, nDCG@5 **0.7207**, MRR
**0.6599**. After the current lexical filter: **0 / 0 / 0**. Across 288 pairs:
**0 direct / 1 partial / 287 rejected**; the single accepted pair has negative
gold. This is a diagnostic failure of verification quality, not a relevance claim.
Live instructed embedding evaluation awaits restoration of the local GPU endpoint.
See [the evaluation protocol](../../docs/public_research.md) for commands and scope.
