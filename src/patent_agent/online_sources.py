"""Bounded official Europe PMC adapters for MED papers and EPO/PAT abstracts."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
import re
import threading
import time
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, ProxyHandler, build_opener
import xml.etree.ElementTree as ET

from patent_agent.embedding_client import _RejectRedirects
from patent_agent.task_control import operation, current, check

BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest"


class SourceError(RuntimeError):
    pass


class TextParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def plain(value):
    parser = TextParser()
    parser.feed(value or "")
    return " ".join(parser.parts).strip()


@dataclass
class PublicDocument:
    kind: str
    source: str
    source_id: str
    title: str
    creators: str
    date: str
    source_url: str
    fetched_at: str
    text: str
    content_scope: str
    notes: list[str] = field(default_factory=list)
    fulltext_id: str = ""
    fulltext_url: str = ""
    doi: str = ""
    page_url: str = ""  # landing page that may be fetched for an original
    pdf_urls: list[str] = field(default_factory=list)
    pages: list[dict] = field(default_factory=list)
    original: dict | None = None
    found_by: list[dict] = field(default_factory=list)

    def record(self):
        row = asdict(self)
        row["content_hash"] = hashlib.sha256(self.text.encode()).hexdigest()
        row["document_id"] = hashlib.sha256(f"{self.source}:{self.source_id}".encode()).hexdigest()
        return row


class PublicTransport:
    """One request/second per process; no redirects, proxies, retries or crawling."""
    _lock = threading.Lock()
    _last = 0.0

    def __init__(self):
        self.opener = build_opener(ProxyHandler({}), _RejectRedirects())

    def get(self, url):
        return self.request(url)

    def request(self, url, *, data=None, headers=None):
        allowed = (BASE + "/", "https://api.crossref.org/works?", "https://ops.epo.org/3.2/", "https://api.openalex.org/works/")
        if not any(url.startswith(prefix) for prefix in allowed):
            raise SourceError("Unsupported source URL")
        with self._lock:
            delay = max(0, 1 - (time.monotonic() - PublicTransport._last))
            current().wait(delay) if current() else time.sleep(delay)
            PublicTransport._last = time.monotonic()
        try:
            with operation("external request (20s socket timeout)"):
                with self.opener.open(Request(url, data=data, headers={"User-Agent": "PatentResearch/0.3", **(headers or {})}), timeout=20) as response:
                    data = response.read(8_000_001)
            if len(data) > 8_000_000:
                raise SourceError("Response exceeds 8 MB; content was not imported")
            return data
        except HTTPError as exc:
            raise SourceError(f"Source returned HTTP {exc.code}; no automatic retry") from None
        except (TimeoutError, URLError):
            raise SourceError("Source timeout or connection unavailable") from None


class EuropePMC:
    def __init__(self, kind, transport=None):
        if kind not in ("paper", "patent"):
            raise ValueError("Unsupported document kind")
        self.kind = kind
        self.source = "MED" if kind == "paper" else "PAT"
        self.name = f"Europe PMC {self.source}"
        self.transport = transport or PublicTransport()

    def search(self, query, limit=5, *, page=1, cursor="*", date_from="", date_to="", open_access_only=False):
        if not 1 <= limit <= 10:
            raise ValueError("Source limit must be 1–10")
        # Literal tokens prevent query syntax from overriding the source boundary.
        terms = re.findall(r"[^\W_]+", query, re.UNICODE)
        if not terms:
            raise SourceError("No searchable query terms")
        expression = " AND ".join('"' + t + '"' for t in terms)
        expression = f"({expression}) AND SRC:{self.source}"
        if date_from or date_to:
            expression += f" AND FIRST_PDATE:[{date_from or '1000-01-01'} TO {date_to or '9999-12-31'}]"
        if open_access_only and self.kind == 'paper':
            expression += " AND OPEN_ACCESS:Y"
        params = urlencode({"query": expression, "format": "json", "resultType": "core",
                            "pageSize": limit, "cursorMark": cursor})
        try:
            payload = json.loads(self.transport.get(BASE + "/search?" + params))
            if "errMsg" in payload or "error" in payload:
                raise ValueError()
            rows = payload["resultList"]["result"]
            if not isinstance(rows, list):
                raise ValueError()
            documents = []
            for row in rows[:limit]:
                if row["source"] != self.source or not isinstance(row["id"], str):
                    raise ValueError()
                abstract = plain(row.get("abstractText"))
                title = plain(row.get("title"))
                documents.append(PublicDocument(
                    self.kind, self.name, row["id"], title, row.get("authorString", ""),
                    row.get("firstPublicationDate", row.get("pubYear", "")),
                    f"https://europepmc.org/abstract/{self.source}/{quote(row['id'], safe='')}",
                    datetime.now(timezone.utc).isoformat(), abstract or title,
                    "abstract" if abstract else "metadata",
                    ["Full text not obtained; title only." if not abstract else "Abstract only; full text not obtained."],
                    row.get("pmcid", "") if row.get("isOpenAccess") == "Y" and self.kind == "paper" else "",
                    doi=row.get("doi") or "",
                    pdf_urls=[u["url"] for u in (row.get("fullTextUrlList") or {}).get("fullTextUrl", [])
                              if u.get("documentStyle") == "pdf" and u.get("availabilityCode") in ("OA", "F")]))
            return documents, {"source": self.name, "kind": self.kind, "query_sent": params,
                               "total_hits": int(payload["hitCount"]), "returned": len(documents),
                               "limit": limit, "status": "ok", "error": None,
                               "next_cursor": payload.get("nextCursorMark") if len(rows) == limit else None}
        except (ValueError, KeyError, TypeError, AttributeError):
            raise SourceError("Source returned invalid search data") from None

    def fetch(self, document):
        if not document.fulltext_id:
            return document
        if not re.fullmatch(r"PMC\d+", document.fulltext_id):
            document.notes.append("Invalid full-text identifier; abstract retained.")
            return document
        url = BASE + "/" + document.fulltext_id + "/fullTextXML"
        try:
            raw = self.transport.get(url)
            if b"<!ENTITY" in raw:
                raise SourceError("XML entities are unsupported; abstract retained")
            root = ET.fromstring(raw)
            body = root.find(".//body")
            text = "" if body is None else " ".join(body.itertext()).strip()
            if not text:
                raise SourceError("No article body in accessible XML; abstract retained")
            document.text = text
            document.content_scope = "body_text"
            document.fulltext_url = url
            document.notes = ["Complete XML body text extracted; figures, tables layout, references and supplements are not reconstructed."]
        except SourceError as exc:
            document.notes.append(str(exc))
        except ET.ParseError:
            document.notes.append("Invalid full-text XML; abstract retained.")
        return document
