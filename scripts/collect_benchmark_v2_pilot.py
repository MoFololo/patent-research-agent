from __future__ import annotations

import argparse
import hashlib
import json
import tarfile
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parents[1]
HUPD_COMMIT = "f570a84b03663180b6034c1f7f4c15864f94385e"


@dataclass(frozen=True)
class QuerySpec:
    query_id: str
    query: str
    selection_terms: tuple[str, ...]


@dataclass(frozen=True)
class DomainSpec:
    name: str
    cpc_prefixes: tuple[str, ...]
    queries: tuple[QuerySpec, QuerySpec]


DOMAIN_SPECS = (
    DomainSpec(
        name="distributed_security",
        cpc_prefixes=("H04L9",),
        queries=(
            QuerySpec(
                "p01",
                "secure authentication and encrypted communication between network devices",
                ("authentic", "encrypt", "credential", "secure", "key", "device"),
            ),
            QuerySpec(
                "p02",
                "detecting malicious network activity and protecting transmitted data",
                ("malicious", "attack", "network", "detect", "protect", "data"),
            ),
        ),
    ),
    DomainSpec(
        name="machine_learning_vision",
        cpc_prefixes=("G06N", "G06T"),
        queries=(
            QuerySpec(
                "p03",
                "detecting and tracking objects across video image frames",
                ("object", "detect", "track", "video", "frame", "image"),
            ),
            QuerySpec(
                "p04",
                "classifying image content using a trained machine learning model",
                ("classif", "learn", "model", "neural", "image", "feature"),
            ),
        ),
    ),
    DomainSpec(
        name="wireless_networks",
        cpc_prefixes=("H04W", "H04B"),
        queries=(
            QuerySpec(
                "p05",
                "beamforming and antenna control for wireless signal transmission",
                ("beam", "antenna", "wireless", "signal", "transmit", "channel"),
            ),
            QuerySpec(
                "p06",
                "cellular handover and radio resource allocation for mobile devices",
                ("handover", "cell", "radio", "resource", "mobile", "base station"),
            ),
        ),
    ),
    DomainSpec(
        name="medical_devices",
        cpc_prefixes=("A61B",),
        queries=(
            QuerySpec(
                "p07",
                "endoscopic imaging and instrument control inside a body lumen",
                ("endoscop", "lumen", "insert", "image", "instrument", "body"),
            ),
            QuerySpec(
                "p08",
                "noninvasive physiological monitoring using wearable body sensors",
                ("wear", "sensor", "monitor", "physiolog", "heart", "body"),
            ),
        ),
    ),
    DomainSpec(
        name="energy_storage",
        cpc_prefixes=("H01M",),
        queries=(
            QuerySpec(
                "p09",
                "battery thermal management and temperature control during charging",
                ("battery", "thermal", "temperature", "heat", "cool", "charg"),
            ),
            QuerySpec(
                "p10",
                "electrode and electrolyte structures for rechargeable battery cells",
                ("electrode", "electrolyte", "recharge", "cell", "anode", "cathode"),
            ),
        ),
    ),
    DomainSpec(
        name="robotics_control",
        cpc_prefixes=("B25J", "G05B"),
        queries=(
            QuerySpec(
                "p11",
                "robotic gripping and object manipulation using force feedback",
                ("robot", "grip", "object", "manipulat", "force", "feedback"),
            ),
            QuerySpec(
                "p12",
                "industrial machine motion planning and automated process control",
                ("machine", "motion", "plan", "industrial", "automatic", "control"),
            ),
        ),
    ),
)


def _normalize(value: str) -> str:
    return " ".join(value.split())


def _publication_id(record: dict[str, Any]) -> str:
    publication = record["publication_number"].split("-", 1)[0]
    if not publication.startswith("US"):
        raise ValueError(f"Unexpected publication number: {publication}")
    return publication


def _score(record: dict[str, Any], terms: tuple[str, ...]) -> int:
    text = f"{record['title']} {record['abstract']}".lower()
    return sum(min(text.count(term), 3) for term in terms)


def _matches_domain(record: dict[str, Any], domain: DomainSpec) -> bool:
    labels = [record.get("main_cpc_label", ""), *record.get("cpc_labels", [])]
    return any(
        label.startswith(prefix)
        for label in labels
        for prefix in domain.cpc_prefixes
    )


def _read_candidates(archive_path: Path) -> list[dict[str, Any]]:
    candidates = []
    with tarfile.open(archive_path, "r:gz") as archive:
        for member in archive:
            if not member.isfile() or not member.name.endswith(".json"):
                continue
            extracted = archive.extractfile(member)
            if extracted is None:
                continue
            record = json.load(extracted)
            if (
                isinstance(record.get("title"), str)
                and isinstance(record.get("abstract"), str)
                and len(record["abstract"].strip()) >= 80
                and isinstance(record.get("publication_number"), str)
            ):
                candidates.append(record)
    return candidates


def _select_domain(
    candidates: list[dict[str, Any]], domain: DomainSpec, count: int
) -> list[dict[str, Any]]:
    eligible = [record for record in candidates if _matches_domain(record, domain)]
    selected: dict[str, dict[str, Any]] = {}
    selected_titles: set[str] = set()
    per_query_target = count // len(domain.queries)
    for query in domain.queries:
        ranked = sorted(
            eligible,
            key=lambda record: (
                -_score(record, query.selection_terms),
                _publication_id(record),
            ),
        )
        for record in ranked:
            patent_id = _publication_id(record)
            normalized_title = _normalize(record["title"]).casefold()
            if patent_id in selected or normalized_title in selected_titles:
                continue
            selected[patent_id] = record
            selected_titles.add(normalized_title)
            if len(selected) % per_query_target == 0:
                break
    if len(selected) < count:
        for record in sorted(eligible, key=_publication_id):
            normalized_title = _normalize(record["title"]).casefold()
            if normalized_title in selected_titles:
                continue
            selected.setdefault(_publication_id(record), record)
            selected_titles.add(normalized_title)
            if len(selected) == count:
                break
    if len(selected) != count:
        raise ValueError(
            f"Only found {len(selected)} candidates for {domain.name}; need {count}"
        )
    return list(selected.values())


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def collect(*, archive_path: Path, output_dir: Path, per_domain: int = 10) -> None:
    candidates = _read_candidates(archive_path)
    patents = []
    queries = []
    domain_counts = Counter[str]()
    seen_patents: set[str] = set()
    for domain in DOMAIN_SPECS:
        for record in _select_domain(candidates, domain, per_domain):
            patent_id = _publication_id(record)
            if patent_id in seen_patents:
                raise ValueError(f"Patent selected for multiple domains: {patent_id}")
            seen_patents.add(patent_id)
            domain_counts[domain.name] += 1
            patents.append(
                {
                    "abstract": _normalize(record["abstract"]),
                    "application_number": record["application_number"],
                    "cpc_codes": record.get("cpc_labels", []),
                    "domain": domain.name,
                    "patent_id": patent_id,
                    "source_dataset": "HUPD/hupd",
                    "source_url": f"https://patents.google.com/patent/{patent_id}/en",
                    "title": _normalize(record["title"]),
                }
            )
        queries.extend(
            {
                "domain": domain.name,
                "failure_types": [],
                "query": query.query,
                "query_id": query.query_id,
            }
            for query in domain.queries
        )

    patents.sort(key=lambda item: (item["domain"], item["patent_id"]))
    queries.sort(key=lambda item: item["query_id"])
    metadata = {
        "benchmark_status": "pilot_corpus_and_queries_frozen",
        "contains_confidential_data": False,
        "dataset_name": "public-multidomain-patent-retrieval-v2-pilot",
        "document_representation": "title + abstract",
        "domain_counts": dict(sorted(domain_counts.items())),
        "patent_count": len(patents),
        "query_count": len(queries),
        "retrieved_at": "2026-11-05",
        "schema_version": "2.0-pilot",
        "selection_method": "Predeclared CPC prefixes and query-term scoring",
        "source_archive": archive_path.name,
        "source_archive_sha256": _sha256(archive_path),
        "source_commit": HUPD_COMMIT,
        "source_dataset": "HUPD/hupd",
        "source_license": "CC-BY-SA-4.0",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    for filename, records in (("patents.jsonl", patents), ("queries.jsonl", queries)):
        (output_dir / filename).write_text(
            "".join(json.dumps(record, sort_keys=True) + "\n" for record in records),
            encoding="utf-8",
        )
    (output_dir / "metadata.json").write_text(
        json.dumps(metadata, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print("BENCHMARK V2 PILOT COLLECTION COMPLETE")
    print(f"patent_count={len(patents)}")
    print(f"query_count={len(queries)}")
    for domain_name, count in sorted(domain_counts.items()):
        print(f"domain_{domain_name}={count}")
    print(f"output_dir={output_dir}")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Build the fixed 60-patent benchmark v2 pilot from HUPD."
    )
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "public_patents_v2" / "pilot",
    )
    parser.add_argument("--per-domain", type=int, default=10)
    args = parser.parse_args()
    collect(
        archive_path=args.archive,
        output_dir=args.output_dir,
        per_domain=args.per_domain,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
