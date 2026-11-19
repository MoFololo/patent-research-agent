"""Public online research, isolated from frozen evaluation data and schema 3."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from uuid import uuid4

from patent_agent.bm25 import bm25_top_k, tokenize
from patent_agent.documents import normalize_with_spans
from patent_agent.generation import GenerationClient, GenerationError, validate_analysis
from patent_agent.online_sources import EuropePMC, SourceError
from patent_agent.output import write_reports

LIMITATIONS = [
    "Public/fictional questions only. No automatic redaction or confidential-invention approval exists.",
    "Europe PMC MED papers and PAT biological patent abstracts only; not a comprehensive global patent search.",
    "At most 5 results per source by provider relevance; all literal query terms are ANDed. No date filter or pagination.",
    "Full text means extracted open-access XML body, not the original PDF; absence of full text is recorded per document.",
    "BM25 scores rank lexical overlap; they are not confidence, factual reliability or proven technical relevance.",
    "Only the top 8 positive-score chunks (maximum 2 per document) are supplied to generation; other content remains saved.",
    "Citation checks validate IDs and exact quote substrings only, not semantic entailment, completeness or factual accuracy.",
    "Generated observations require human review. No patentability, validity, infringement or other legal determination is made.",
]


def pack_documents(documents):
    unique, seen, duplicates = [], {}, []
    for document in documents:
        row = document.record()
        # Keep paper and patent identities separate, even for identical text.
        keys = [(row["kind"], row["document_id"]), (row["kind"], row["content_hash"])]
        existing = next((seen[k] for k in keys if k in seen), None)
        if existing is not None:
            duplicates.append({"source": row["source"], "source_id": row["source_id"],
                               "source_url": row["source_url"], "duplicate_of": existing})
            continue
        unique.append(row)
        for key in keys:
            seen[key] = row["document_id"]
    return unique, duplicates


def select_evidence(query, documents):
    chunks = []
    for doc in documents:
        if doc["content_scope"] == "metadata":
            continue  # A title is not substantive evidence.
        text, spans = normalize_with_spans(doc["text"])
        for start in range(0, len(text), 850):
            end = min(start + 1000, len(text))
            a, b = spans[start][0], spans[end - 1][1]
            if tokenize(text[start:end]):
                chunks.append({"document_id": doc["document_id"], "source_start": a, "source_end": b,
                               "excerpt": doc["text"][a:b], "content_hash": doc["content_hash"],
                               "content_scope": doc["content_scope"], "source_url": doc["source_url"]})
            if end == len(text):
                break
    if not chunks:
        return [], 0
    ranked = bm25_top_k(query, [c["excerpt"] for c in chunks], [str(i) for i in range(len(chunks))], top_k=len(chunks))
    evidence, counts = [], {}
    for result in ranked:
        chunk = chunks[int(result.patent_id)]
        key = chunk["document_id"]
        if result.score <= 0 or counts.get(key, 0) >= 2:
            continue
        counts[key] = counts.get(key, 0) + 1
        evidence.append({**chunk, "citation_id": f"E{len(evidence) + 1}", "score": result.score})
        if len(evidence) == 8:
            break
    return evidence, len(chunks)


def literal(value):
    # External/model text is data, never executable Markdown or remote images.
    value = str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for char in '\\`*_{}[]()#+.!|':
        value = value.replace(char, '\\' + char)
    return value


def render_online(report):
    lines = ["# Public research report", "", "## Research question", literal(report["query"]),
             "", "## Search scope", "Europe PMC MED papers and EPO/PAT biological patent abstracts; 5 results per source."]
    for source in report["searches"]:
        lines.append(f"- {source['source']}: {source['status']}; returned {source.get('returned', 0)}; "
                     f"total hits {source.get('total_hits', 'unknown')}; {source.get('error') or 'no search error'}")
    lines += ["", "## Related papers and patents"]
    for doc in report["documents"]:
        lines += [f"- {literal(doc['title'])} — {doc['kind']}, {doc['content_scope']}",
                  f"  Source: {doc['source_url']}; ID: {literal(doc['source_id'])}",
                  f"  Creators: {literal(doc['creators'] or 'not supplied')}; date: {literal(doc['date'] or 'not supplied')}",
                  f"  Retrieved: {doc['fetched_at']}; SHA-256: {doc['content_hash']}",
                  "  " + literal(" ".join(doc["notes"]))]
    lines += ["", "## Evidence-based findings", literal(report["generation"]["status"]), literal(report["generation"]["message"])]
    for key, heading in (("findings", "Findings"), ("differences", "Differences and gaps"), ("limitations", "Analysis limitations")):
        lines += ["", "### " + heading]
        if not report["analysis"]:
            lines.append("No synthesized analysis generated.")
        else:
            for claim in report["analysis"][key]:
                lines.append("- " + literal(claim["text"]))
                for citation in claim["citations"]:
                    lines.append(f"  [{citation['id']}] “{literal(citation['quote'])}”")
    lines += ["", "## References and saved evidence"]
    for e in report["evidence"]:
        lines += [f"### {e['citation_id']} · {e['content_scope']}",
                  f"{e['source_url']} · saved text offsets [{e['source_start']}, {e['source_end']})",
                  f"Document: {e['document_id']} · SHA-256: {e['content_hash']}", literal(e["excerpt"])]
    lines += ["", "## Limitations"] + ["- " + x for x in report["limitations"]]
    return "\n\n".join(lines) + "\n"


def run_online(*, query, public_query, root=None, sources=None, generator=None, progress=lambda stage: None):
    if public_query is not True or not isinstance(query, str) or not 1 <= len(query.strip()) <= 4000:
        raise ValueError("Explicit public-content acknowledgement and a 1–4000 character question required")
    root = root or Path.cwd() / "artifacts" / "online"
    # Only a dedicated artifacts subtree may hold newly collected material.
    if not root.resolve().is_relative_to((Path.cwd() / "artifacts").resolve()):
        raise ValueError("Online storage must be within artifacts/")
    sources = sources if sources is not None else [EuropePMC("paper"), EuropePMC("patent")]
    searches, pending, documents = [], [], []
    progress("search")
    for source in sources:
        try:
            found, search = source.search(query, limit=5)
            pending.extend((source, d) for d in found)
            searches.append(search)
        except SourceError as exc:
            searches.append({"source": source.name, "kind": source.kind, "status": "failed", "error": str(exc), "returned": 0})
    progress("fetch")
    for source, document in pending:
        try:
            documents.append(source.fetch(document))
        except SourceError as exc:
            document.notes.append(str(exc))
            documents.append(document)
    records, duplicates = pack_documents(documents)
    # Immutable content-addressed library snapshots; a run also stores all records.
    for row in records:
        filename = root / "library" / (row["document_id"] + "-" + row["content_hash"] + ".json")
        if not filename.exists():
            write_reports([(filename, json.dumps(row, ensure_ascii=False, indent=2))], root=root)
    progress("retrieval")
    evidence, chunk_count = select_evidence(query, records)
    progress("generation")
    analysis = None
    generation = {"status": "not_generated", "message": "No positive-score evidence available; synthesis skipped."}
    if evidence:
        try:
            client = generator if generator is not None else GenerationClient.configured()
            analysis = validate_analysis(client.generate(query, evidence), evidence)
            generation = {"status": "generated_citations_checked", "message": "Citation IDs and quotes checked; semantic correctness unverified."}
        except GenerationError as exc:
            generation["message"] = str(exc)
    report = {"schema_version": "online-1", "run_id": str(uuid4()), "query": query.strip(),
              "public_query_confirmed": True, "searches": searches, "documents": records,
              "duplicates": duplicates, "chunk_count": chunk_count, "evidence": evidence,
              "generation": generation, "analysis": analysis, "limitations": LIMITATIONS}
    progress("report")
    markdown = render_online(report)
    run_dir = root / "runs" / report["run_id"]
    write_reports([(run_dir / "report.json", json.dumps(report, ensure_ascii=False, indent=2)),
                   (run_dir / "report.md", markdown)], root=root)
    return report
