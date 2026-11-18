"""Pinned, bounded PatentMatch import. Retrieval labels are never rewritten."""
from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

ARCHIVE_SHA256 = "267e85f2ebd306c3a52d0d2eb9640777a3855dd7e78b75978d0dda0109ab440a"
MEMBER = "patentmatch_test_ultrabalanced.tsv"
MEMBER_SHA256 = "9ea9d6397fe7a6bad5ca76dce3d92fb47583a3c97e3c6b363439426e9db73165"
SHARE_URL = "https://my.hidrive.com/share/rwfam92omy"
SOURCE_PAGE = "https://hpi.de/en/database-group/projects/data-integration-projects/web-science/paar-patent-analysis-and-retrieval/patentmatch/"
SOURCE_COMMIT = "99d626a4aa7ef8ed1476dc5c0ee087ed1857bafc"
SELECTION = "sha256(application_id, exact claim text) ascending; one claim per application; exactly one label-1 and one label-0 distinct passage; first N; no ranking/verification consulted"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def select_pairs(tsv: bytes, count: int = 12) -> list[dict]:
    """Pure selection function, also exercised with fictional TSV fixtures."""
    if not 1 <= count <= 50:
        raise ValueError("Subset query count must be between 1 and 50")
    reader = csv.DictReader(io.StringIO(tsv.decode("utf-8")), delimiter="\t")
    required = {"claim_id", "patent_application_id", "cited_document_id", "text", "text_b", "label"}
    if not required <= set(reader.fieldnames or []):
        raise ValueError("Unsupported PatentMatch TSV schema")
    groups = defaultdict(list)
    for record_number, row in enumerate(reader, 1):
        if any(not isinstance(row[k], str) or not row[k].strip() for k in required):
            raise ValueError("Missing PatentMatch field")
        if row["label"] not in ("0", "1"):
            raise ValueError("Unsupported PatentMatch label")
        key = digest(canonical([row["patent_application_id"], row["text"]]))
        groups[key].append((record_number, row))
    pairs, seen_applications = [], set()
    for key in sorted(groups):
        group = groups[key]
        if len(group) != 2 or {r["label"] for _, r in group} != {"0", "1"}:
            continue
        if len({r["text_b"] for _, r in group}) != 2:
            continue
        application = group[0][1]["patent_application_id"]
        if application in seen_applications:
            continue
        seen_applications.add(application)
        for number, row in sorted(group, key=lambda entry: (entry[1]["label"], entry[0])):
            passage_id = digest(canonical([row["cited_document_id"], row["text_b"]]))
            pairs.append({"query_id": key, "query": row["text"], "passage_id": passage_id,
                          "passage": row["text_b"], "patent_id": row["cited_document_id"],
                          "source_url": "https://patents.google.com/patent/" + row["cited_document_id"] + "/en",
                          "source_record_number": number, "source_record_sha256": digest(canonical(row)),
                          "original_record": row, "grade": int(row["label"]),
                          "source_start": 0, "source_end": len(row["text_b"]),
                          "offset_scope": "exported text_b field, not original patent document"})
        if len(seen_applications) == count:
            return pairs
    raise ValueError("Not enough eligible independent claim pairs")


def import_archive(archive: Path, output_dir: Path, count: int = 12) -> dict:
    if archive.stat().st_size > 30 * 1024 * 1024:
        raise ValueError("Archive exceeds import limit")
    raw = archive.read_bytes()
    if digest(raw) != ARCHIVE_SHA256:
        raise ValueError("Archive hash mismatch")
    with ZipFile(io.BytesIO(raw)) as zipped:
        info = zipped.getinfo(MEMBER)
        if info.file_size > 40 * 1024 * 1024:
            raise ValueError("TSV exceeds import limit")
        tsv = zipped.read(MEMBER)
    if digest(tsv) != MEMBER_SHA256:
        raise ValueError("TSV hash mismatch")
    pairs = select_pairs(tsv, count)
    payload = b"".join(canonical(pair) + b"\n" for pair in pairs)
    manifest = {"schema_version": 1, "dataset_name": "PatentMatch frozen small passage subset",
                "contains_confidential_data": False, "classification": "public", "status": "imported",
                "source_page": SOURCE_PAGE, "download_share": SHARE_URL,
                "archive_name": "patentmatch_test_ultrabalanced.zip", "archive_sha256": ARCHIVE_SHA256,
                "member": MEMBER, "member_sha256": MEMBER_SHA256, "source_code_commit": SOURCE_COMMIT,
                "source_version": "official ultra-balanced test distribution, pinned by archive bytes",
                "license": "CC-BY-4.0", "license_url": "https://creativecommons.org/licenses/by/4.0/",
                "license_evidence": "https://hpi.de/fileadmin/user_upload/fachgebiete/naumann/publications/PDFs/2021_risch_patentmatch.pdf",
                "attribution": "Julian Risch, Nicolas Alder, Christoph Hewel and Ralf Krestel. PatentMatch (2021).",
                "selection_rule": SELECTION, "query_count": count, "pair_count": len(pairs),
                "pairs_sha256": digest(payload), "text_changes": "none relative to exported TSV fields",
                "label_mapping": {"1": "X positive", "0": "A background negative"},
                "limitations": "Tiny selected test slice; exported text is already processed upstream; cross-query passages unjudged; not legal findings"}
    # Never overwrite a frozen subset or mix its old/new members.
    output_dir.mkdir(parents=True, exist_ok=False)
    (output_dir / "pairs.jsonl").write_bytes(payload)
    (output_dir / "metadata.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def load_subset(path: Path) -> tuple[dict, list[dict]]:
    manifest = json.loads((path / "metadata.json").read_text(encoding="utf-8"))
    if manifest.get("contains_confidential_data") is not False or manifest.get("classification") != "public":
        raise ValueError("Public metadata required")
    payload = (path / "pairs.jsonl").read_bytes()
    if digest(payload) != manifest["pairs_sha256"]:
        raise ValueError("Frozen subset hash mismatch")
    pairs = [json.loads(line) for line in payload.splitlines()]
    for pair in pairs:
        row = pair["original_record"]
        if (digest(canonical(row)) != pair["source_record_sha256"] or pair["query"] != row["text"]
            or pair["passage"] != row["text_b"] or pair["grade"] != int(row["label"])
            or pair["patent_id"] != row["cited_document_id"]
            or pair["passage_id"] != digest(canonical([row["cited_document_id"], row["text_b"]]))
            or pair["query_id"] != digest(canonical([row["patent_application_id"], row["text"]]))):
            raise ValueError("Subset provenance mismatch")
    if len(pairs) != manifest["pair_count"] or len({p["query_id"] for p in pairs}) != manifest["query_count"]:
        raise ValueError("Subset counts mismatch")
    return manifest, pairs
