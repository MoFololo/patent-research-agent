from __future__ import annotations

import argparse
import json
import re
import subprocess
import urllib.parse
from datetime import date
from pathlib import Path
from typing import Any


DATASET_ID = "ExponentialScience/DLT-Patents"
DATASET_URL = f"https://huggingface.co/datasets/{DATASET_ID}"
ROWS_API = "https://datasets-server.huggingface.co/rows"

# These labels were manually curated from titles and abstracts in rows 0-99 of
# the public DLT-Patents dataset. Row indexes are pinned for reproducibility.
BENCHMARK_QUERIES: list[dict[str, Any]] = [
    {
        "query_id": "q01",
        "query": (
            "anti-counterfeit product authentication using physical security "
            "markings"
        ),
        "relevant_row_indices": [0, 1, 56],
    },
    {
        "query_id": "q02",
        "query": "scalable cryptocurrency payment and digital coin transactions",
        "relevant_row_indices": [14, 25, 78],
    },
    {
        "query_id": "q03",
        "query": "decentralized identity verification and user profile ownership",
        "relevant_row_indices": [26, 34, 37],
    },
    {
        "query_id": "q04",
        "query": "smart contract execution on a decentralized blockchain network",
        "relevant_row_indices": [23, 40, 67],
    },
    {
        "query_id": "q05",
        "query": "tamper-evident integrity verification for distributed stored data",
        "relevant_row_indices": [20, 76, 77],
    },
    {
        "query_id": "q06",
        "query": "secure enrollment and identity provisioning for connected devices",
        "relevant_row_indices": [63, 70, 83],
    },
    {
        "query_id": "q07",
        "query": "interoperability between blockchains and distributed ledgers",
        "relevant_row_indices": [68, 94, 95],
    },
    {
        "query_id": "q08",
        "query": "secure storage and exchange of digital cryptographic assets",
        "relevant_row_indices": [16, 58, 82],
    },
    {
        "query_id": "q09",
        "query": "privacy-preserving and anonymized distributed data processing",
        "relevant_row_indices": [59, 66, 88],
    },
    {
        "query_id": "q10",
        "query": "blockchain-based compliance records and immutable audit trails",
        "relevant_row_indices": [50, 93, 98],
    },
]

EXPECTED_PATENT_ID_BY_ROW_INDEX = {
    0: "US10002277B1",
    1: "US10002362B1",
    14: "US10055715B1",
    16: "US10068228B1",
    20: "US10084600B1",
    23: "US10095888B1",
    25: "US10102265B1",
    26: "US10102526B1",
    34: "US10129269B1",
    37: "US10135835B1",
    40: "US10146792B1",
    50: "US10193884B1",
    56: "US10210522B1",
    58: "US10217037B1",
    59: "US10225289B1",
    63: "US10243748B1",
    66: "US10250390B1",
    67: "US10250394B1",
    68: "US10250395B1",
    70: "US10251053B1",
    76: "US10261711B1",
    77: "US10261846B1",
    78: "US10262321B1",
    82: "US10269009B1",
    83: "US10270770B1",
    88: "US10289816B1",
    93: "US10296764B1",
    94: "US10298395B1",
    95: "US10298585B1",
    98: "US10304062B1",
}


def _selected_row_indices() -> list[int]:
    indexes = {
        row_index
        for query in BENCHMARK_QUERIES
        for row_index in query["relevant_row_indices"]
    }
    return sorted(indexes)


def _parse_source_rows(payload: dict[str, Any]) -> list[dict[str, Any]]:
    rows = payload.get("rows")
    if not isinstance(rows, list) or len(rows) != 100:
        raise RuntimeError("Public dataset response has an unexpected row window")
    return rows


def _load_source_rows(source_json: Path) -> list[dict[str, Any]]:
    payload = json.loads(source_json.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError("Public dataset response must be a JSON object")
    return _parse_source_rows(payload)


def _fetch_source_rows(*, timeout_seconds: float) -> list[dict[str, Any]]:
    params = urllib.parse.urlencode(
        {
            "dataset": DATASET_ID,
            "config": "default",
            "split": "train",
            "offset": 0,
            "length": 100,
        }
    )
    result = subprocess.run(
        [
            "curl",
            "-L",
            "--fail",
            "--silent",
            "--show-error",
            "--retry",
            "3",
            "--retry-delay",
            "2",
            "--max-time",
            str(timeout_seconds),
            f"{ROWS_API}?{params}",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"Failed to fetch public dataset rows: curl exit {result.returncode}"
        )
    payload = json.loads(result.stdout)
    if not isinstance(payload, dict):
        raise RuntimeError("Public dataset API returned invalid JSON")
    return _parse_source_rows(payload)


def _extract_abstract(full_text: str, *, patent_id: str) -> str:
    match = re.search(
        r"### Abstract\s+(.*?)(?=\n\n(?:Inventors:|Assignee:|### |## )|\Z)",
        full_text,
        flags=re.DOTALL,
    )
    if match is None:
        raise RuntimeError(f"Could not extract abstract for {patent_id}")
    abstract = " ".join(match.group(1).split())
    if len(abstract) < 80:
        raise RuntimeError(f"Extracted abstract is unexpectedly short for {patent_id}")
    return abstract


def _normalize_patent_id(document_id: str) -> str:
    patent_id = re.sub(r"[^A-Za-z0-9]", "", document_id)
    if not patent_id.startswith("US"):
        raise RuntimeError(f"Unexpected document ID: {document_id}")
    return patent_id


def _build_patent_record(source_row: dict[str, Any]) -> dict[str, Any]:
    row_index = source_row.get("row_idx")
    row = source_row.get("row")
    if not isinstance(row_index, int) or not isinstance(row, dict):
        raise RuntimeError("Malformed source dataset row")

    document_id = row.get("Document ID")
    title = row.get("Title")
    full_text = row.get("text")
    if not all(isinstance(value, str) for value in (document_id, title, full_text)):
        raise RuntimeError(f"Missing patent fields in source row {row_index}")

    patent_id = _normalize_patent_id(document_id)
    return {
        "abstract": _extract_abstract(full_text, patent_id=patent_id),
        "patent_id": patent_id,
        "source_dataset": DATASET_ID,
        "source_row_index": row_index,
        "source_url": f"https://patents.google.com/patent/{patent_id}/en",
        "title": " ".join(title.split()),
    }


def _write_jsonl(path: Path, records: list[dict[str, Any]]) -> None:
    content = "".join(
        json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"
        for record in records
    )
    path.write_text(content, encoding="utf-8")


def collect(
    *,
    output_dir: Path,
    timeout_seconds: float,
    source_json: Path | None = None,
) -> None:
    selected_indexes = _selected_row_indices()
    if len(selected_indexes) != 30:
        raise RuntimeError(
            f"Expected 30 unique selected patents, found {len(selected_indexes)}"
        )

    source_rows = (
        _load_source_rows(source_json)
        if source_json is not None
        else _fetch_source_rows(timeout_seconds=timeout_seconds)
    )
    rows_by_index = {row["row_idx"]: row for row in source_rows}
    missing_indexes = set(selected_indexes) - rows_by_index.keys()
    if missing_indexes:
        raise RuntimeError(f"Missing pinned source rows: {sorted(missing_indexes)}")

    patents = [
        _build_patent_record(rows_by_index[row_index])
        for row_index in selected_indexes
    ]
    actual_patent_id_by_row_index = {
        patent["source_row_index"]: patent["patent_id"] for patent in patents
    }
    if actual_patent_id_by_row_index != EXPECTED_PATENT_ID_BY_ROW_INDEX:
        raise RuntimeError(
            "Pinned source rows have changed; review the source dataset and labels"
        )
    queries = []
    for query in BENCHMARK_QUERIES:
        queries.append(
            {
                "query": query["query"],
                "query_id": query["query_id"],
                "relevant_patent_ids": [
                    actual_patent_id_by_row_index[row_index]
                    for row_index in query["relevant_row_indices"]
                ],
            }
        )

    metadata = {
        "contains_confidential_data": False,
        "dataset_name": "public-dlt-patent-retrieval-seed-v1",
        "labeling_method": "Manual title-and-abstract relevance review",
        "patent_count": len(patents),
        "query_count": len(queries),
        "retrieved_at": date.today().isoformat(),
        "schema_version": "1.0",
        "source_dataset": DATASET_ID,
        "source_dataset_url": DATASET_URL,
        "source_window": {"offset": 0, "length": 100, "split": "train"},
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    _write_jsonl(output_dir / "patents.jsonl", patents)
    _write_jsonl(output_dir / "queries.jsonl", queries)
    (output_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build the pinned public DLT patent retrieval seed dataset."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("data/public_patents"),
    )
    parser.add_argument("--timeout-seconds", type=float, default=120.0)
    parser.add_argument(
        "--source-json",
        type=Path,
        help="Read a previously saved Hugging Face rows API response.",
    )
    args = parser.parse_args()

    collect(
        output_dir=args.output_dir,
        timeout_seconds=args.timeout_seconds,
        source_json=args.source_json,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
