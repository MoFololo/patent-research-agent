"""Conservative section normalization with exact source-span provenance."""
from __future__ import annotations

import hashlib
import json
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from patent_agent.errors import DatasetError

SECTIONS = ("title", "abstract", "claims", "description")
NORMALIZATION_VERSION = "whitespace-v1"


@dataclass(frozen=True)
class PatentDocument:
    patent_id: str
    title: str
    source_url: str
    sections: dict[str, str]


@dataclass(frozen=True)
class ChunkConfig:
    max_length: int = 1000
    overlap: int = 150

    def __post_init__(self):
        if self.max_length <= 0 or not 0 <= self.overlap < self.max_length:
            raise ValueError("Require max_length > 0 and 0 <= overlap < max_length")


@dataclass(frozen=True)
class PatentChunk:
    patent_id: str
    title: str
    source_url: str
    section: str
    chunk_id: str
    text: str
    raw_text: str
    source_start: int
    source_end: int


def normalize_with_spans(raw: str) -> tuple[str, list[tuple[int, int]]]:
    # No case folding, NFKC, punctuation substitutions or technical-symbol loss.
    chars: list[str] = []
    spans: list[tuple[int, int]] = []
    for i, char in enumerate(raw):
        char = " " if char.isspace() or unicodedata.category(char) == "Cc" or char == "\ufeff" else char
        if char == " " and (not chars or chars[-1] == " "):
            if chars:
                spans[-1] = (spans[-1][0], i + 1)
            continue
        chars.append(char)
        spans.append((i, i + 1))
    if chars and chars[-1] == " ":
        chars.pop()
        spans.pop()
    return "".join(chars), spans


def load_public_documents(data_dir: Path) -> list[PatentDocument]:
    try:
        return _load_public_documents(data_dir)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise DatasetError(str(exc)) from exc


def _load_public_documents(data_dir: Path) -> list[PatentDocument]:
    metadata = json.loads((data_dir / "metadata.json").read_text(encoding="utf-8"))
    if metadata.get("contains_confidential_data") is not False:
        raise ValueError("Dataset must explicitly declare contains_confidential_data=false")
    for key in ("classification", "data_classification", "data_type", "visibility"):
        if key in metadata and metadata[key] not in ("public", "fictional", "synthetic"):
            raise ValueError("Dataset classification must be public or fictional")
    documents = []
    seen = set()
    for line in (data_dir / "patents.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        patent_id, url = row.get("patent_id"), row.get("source_url")
        if not isinstance(patent_id, str) or not patent_id.strip() or patent_id in seen:
            raise ValueError("Patent IDs must be nonempty and unique")
        if not isinstance(url, str) or any(c.isspace() for c in url):
            raise ValueError("source_url must be an HTTP(S) URL")
        parsed = urlsplit(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("source_url must be an HTTP(S) URL without credentials")
        sections = {}
        for section in SECTIONS:
            raw = row.get(section)
            if raw is None:
                raw = ""
            if not isinstance(raw, str):
                raise ValueError("Section fields must be strings or null")
            sections[section] = raw
        documents.append(PatentDocument(patent_id, sections["title"], url, sections))
        seen.add(patent_id)
    if not documents:
        raise ValueError("Dataset has no documents")
    return documents


def chunk_documents(documents: list[PatentDocument], config: ChunkConfig) -> list[PatentChunk]:
    chunks = []
    for doc in documents:
        for section in SECTIONS:
            raw = doc.sections.get(section, "")
            text, spans = normalize_with_spans(raw)
            start = 0
            while start < len(text):
                end = min(start + config.max_length, len(text))
                source_start, source_end = spans[start][0], spans[end - 1][1]
                excerpt = raw[source_start:source_end]
                identity = [NORMALIZATION_VERSION, doc.patent_id, section, source_start, source_end, excerpt]
                chunk_id = hashlib.sha256(json.dumps(identity, ensure_ascii=False).encode()).hexdigest()
                chunks.append(PatentChunk(doc.patent_id, doc.title, doc.source_url, section,
                                          chunk_id, text[start:end], excerpt, source_start, source_end))
                if end == len(text):
                    break
                start = end - config.overlap
    return chunks
