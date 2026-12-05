"""Public online research, isolated from frozen evaluation data and schema 3."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
import os
import threading
import time
from uuid import uuid4

from patent_agent.bm25 import bm25_top_k, tokenize
from patent_agent.documents import normalize_with_spans
from patent_agent.generation import GenerationClient, GenerationError, CitationError, validate_analysis
from patent_agent.online_sources import EuropePMC, SourceError
from patent_agent.output import write_reports
from patent_agent.additional_sources import Crossref, EPO
from patent_agent.online_options import OnlineOptions
from patent_agent.online_store import library
from patent_agent.staged_retrieval import LocalRanker
from patent_agent.embedding_client import EmbeddingClient, EmbeddingClientError
from patent_agent.errors import CacheError
from patent_agent.evidence import source_windows, feature_tokens
from patent_agent.task_control import parallel, checkpoint, check
from patent_agent.identity import merge_documents
from patent_agent.originals import PublicFetcher, acquire
from patent_agent.web_search import OpenAIWebSearch

FETCH_WORKERS = 4  # parallel document downloads

LIMITATIONS = [
    "Public/fictional questions only. No automatic redaction or confidential-invention approval exists.",
    "Search is bounded to the configured sources/queries/pages, not a comprehensive global patent search.",
    "Actual queries, date filters, page numbers and failures are recorded; no filters are automatically relaxed.",
    "body_text means extracted XML body; patent_sections means claims/description. Neither is a complete original document.",
    "BM25 scores rank lexical overlap; they are not confidence, factual reliability or proven technical relevance.",
    "At most 8 chunks, maximum 2 per document, reach generation; BM25 requires positive overlap, embedding uses cosine ranking without a relevance threshold.",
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


MAX_WINDOWS = 150  # per document, embedding feature ranking only


def select_evidence(query, documents, *, retriever="bm25", client=None, cache_path=None, features=None):
    chunks = []
    for doc in documents:
        if doc["content_scope"] == "metadata":
            continue  # A title is not substantive evidence.
        windows = source_windows(doc['text'])
        if features and retriever == 'embedding' and len(windows) > MAX_WINDOWS:
            note = f'Only the first {MAX_WINDOWS} of {len(windows)} passages were ranked.'
            if note not in doc['notes']:
                doc['notes'].append(note)
            windows = windows[:MAX_WINDOWS]
        # Bare titles and captions match a feature's wording without describing anything.
        minimum = 80 if features and retriever == 'embedding' and len(doc['text']) > 400 else 1
        for a, b in windows:
            if b - a >= minimum and tokenize(doc['text'][a:b]):
                chunks.append({"document_id": doc["document_id"], "source_start": a, "source_end": b,
                               "excerpt": doc["text"][a:b], "content_hash": doc["content_hash"],
                               "content_scope": doc["content_scope"], "source_url": doc["source_url"],
                               "kind": doc['kind'],
                               "origin": doc.get("origin", "current_search"), "fetched_at": doc["fetched_at"],
                               **({"title": doc["title"],
                                   "page": next((p["page"] for p in doc["pages"] if a < p["end"]), None),
                                   "file_sha256": (doc.get("original") or {}).get("sha256")} if doc.get("pages") else {})})
    if not chunks:
        return [], 0
    ranker = LocalRanker(retriever, client=client, cache_path=cache_path,
                         generation={"pipeline": "online-public-v2", "query_instruction": "Instruct: Retrieve relevant public paper and patent evidence.\nQuery: "})
    # Embeddings compare the full feature wording; only BM25 needs bare keywords.
    targets = ([' '.join(sorted(feature_tokens(f))) for f in features] if retriever == 'bm25' else list(features)) if features else [query]
    rankings = ranker.rank_many(targets, [c['excerpt'] for c in chunks], [str(i) for i in range(len(chunks))])
    evidence, counts, selected = [], {}, {}
    def add(result, feature):
        index = int(result.patent_id)
        chunk = chunks[index]
        if retriever == 'bm25' and result.score <= 0:
            return False
        if features and retriever == 'bm25':
            wanted = feature_tokens(features[feature])
            overlap = wanted & feature_tokens(chunk['excerpt'])
            if len(overlap) < min(2, len(wanted)) or not wanted:
                return False
        if index in selected:
            if features and feature not in selected[index]['feature_indices']:
                selected[index]['feature_indices'].append(feature)
            return True
        key = chunk['document_id']
        if counts.get(key, 0) >= 2 or len(evidence) >= 8:
            return False
        counts[key] = counts.get(key, 0) + 1
        row = {**chunk, 'citation_id': f'E{len(evidence) + 1}', 'score': result.score,
               'retrieval_method': retriever, 'feature_indices': [feature] if features else []}
        selected[index] = row
        evidence.append(row)
        return True
    # First offer every feature its best available passage, then add source-kind
    # diversity only among positively scoring candidates; never pad with zero scores.
    for feature, ranked in enumerate(rankings):
        for result in ranked:
            if add(result, feature):
                break
    kinds = {row['kind'] for row in evidence}
    for kind in ('paper', 'patent', 'web'):
        if kind not in kinds:
            candidates = [(r, f) for f, ranked in enumerate(rankings) for r in ranked if chunks[int(r.patent_id)]['kind'] == kind]
            for result, feature in sorted(candidates, key=lambda pair: -pair[0].score):
                if add(result, feature):
                    break
    # Feature runs keep only their best candidates plus genuinely scoring source
    # diversity. Do not fill eight context slots merely because words overlap.
    if not features:
        for result in rankings[0]:
            add(result, 0)
    elif retriever == 'embedding':
        # One more distinct passage per feature, within the same total/per-document caps.
        for feature, ranked in enumerate(rankings):
            for result in ranked:
                if int(result.patent_id) not in selected and add(result, feature):
                    break
    return evidence, len(chunks)


def retrieve(query, records, *, retriever, cache_path, features=None, client=None):
    """Rank saved records. Embedding failure is reported, never replaced by BM25."""
    retrieval = {"method": retriever, "status": "ok", "error": None}
    evidence, chunk_count = [], 0
    try:
        if retriever == "embedding":
            if client is None:
                url, model = os.getenv("PATENT_EMBEDDING_URL"), os.getenv("PATENT_EMBEDDING_MODEL")
                if not url or not model:
                    raise EmbeddingClientError("Explicit PATENT_EMBEDDING_URL and PATENT_EMBEDDING_MODEL required")
                client = EmbeddingClient(base_url=url, model=model,
                    expected_dimension=int(os.getenv("PATENT_EMBEDDING_DIMENSION", "2560")))
            retrieval.update(model=client.model, dimension=client.expected_dimension)
        evidence, chunk_count = select_evidence(query, records, retriever=retriever, client=client,
                                                cache_path=cache_path, features=features)
    except (EmbeddingClientError, CacheError, ValueError):
        retrieval.update(status="failed", error="Embedding retrieval unavailable or invalid configuration; no BM25 fallback. Select BM25 explicitly to retry.")
    return evidence, chunk_count, retrieval


def literal(value):
    # External/model text is data, never executable Markdown or remote images.
    value = str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for char in '\\`*_{}[]()#+.!|':
        value = value.replace(char, '\\' + char)
    return value


SUPPORT_LABEL = {'supported': 'supported by the quote', 'partly_supported': 'partly supported by the quote',
                 'not_supported': 'NOT supported by the quote'}


def render_online(report):
    """Readable report first (summary, invention, findings with citations, evidence), raw
    search and approval records last."""
    private = report.get('private_context')
    support = (private or {}).get('support_check') or {}
    verdicts = {(r['section'], r['index'], r['citation']): r for r in support.get('items', [])}

    def cite(section, index, citation):
        line = f"  [{citation['id']}](#evidence-{citation['id'].lower()}) “{literal(citation['quote'])}”"
        row = verdicts.get((section, index, citation['id']))
        if row:
            line += f" — support check: {SUPPORT_LABEL[row['verdict']]}; {literal(row['reason'])}"
        return line

    docs = report["documents"]
    ok = [s for s in report["searches"] if s.get("status") == "ok"]
    lines = ["# Local invention comparison report" if private else "# Public research report", "", "## Summary"]
    lines.append(f"- Searches: {len(ok)} of {len(report['searches'])} succeeded across "
                 f"{len({s['source'] for s in report['searches']})} sources.")
    lines.append(f"- Materials: {len(docs)} documents, {sum(1 for d in docs if d.get('original'))} original PDFs saved; "
                 f"{len(report['evidence'])} evidence passages selected "
                 f"({report.get('retrieval', {}).get('method', 'bm25')}).")
    generation = report["generation"]
    lines.append("- Report text: " + ("written by the local model; every quote matches the saved text."
                                      if generation["status"] == "generated_citations_checked" else
                                      "not generated (" + literal(generation["message"]) + "); evidence only."))
    if support.get('status') == 'checked':
        c = support['counts']
        lines.append(f"- Support check (second model reading of each citation): {c['supported']} supported, "
                     f"{c['partly_supported']} partly supported, {c['not_supported']} not supported. "
                     "This is itself a model judgment; read the quotes.")
    elif support:
        lines.append("- Support check: not available (" + literal(support.get('message', support.get('status', ''))) + ").")
    lines.append("- None of this is a legal opinion on novelty, validity or infringement.")
    if private:
        lines += ["", "## Original invention (private)", literal(private['invention']),
                  "", "## Invention technical features (local model proposal)"]
        lines += ['- ' + literal(x) for x in private['features']]
        if private.get('questions'):
            lines += ['', '## Research questions (local model proposal)'] + ['- ' + literal(x) for x in private['questions']]
        lines += ['', '## Feature evidence coverage (local model; meaning unverified)',
                  'Comparisons are limited to obtained excerpts. Patent abstracts do not establish the contents of full claims or descriptions. Not retrieved does not mean absent from prior art.']
        coverage = {row['feature_index']: row for row in private.get('feature_coverage', [])}
        for index, feature in enumerate(private['features']):
            row = coverage.get(index)
            candidates = [e for e in report['evidence'] if index in e.get('feature_indices', [])]
            lines.append(f"### F{index + 1}: {literal(feature)}")
            lines.append('Candidate evidence (' + ('semantic similarity' if report.get('retrieval', {}).get('method') == 'embedding' else 'BM25 overlap') + ', not verified): ' + (', '.join(
                f"[{e['citation_id']}](#evidence-{e['citation_id'].lower()})" for e in candidates) or 'insufficient retrieved material'))
            if row:
                lines.append('Model comparison: ' + row['status'] + ': ' + literal(row['text']))
                if row.get('comparison'):
                    lines.append('Similarities and differences: ' + literal(row['comparison']))
                if row.get('gaps'):
                    lines.append('Still without evidence: ' + literal(row['gaps']))
                for citation in row['citations']:
                    lines.append(cite('feature_coverage', index, citation).strip())
            else:
                lines.append('insufficient_evidence: No validated model coverage assessment available.')
    lines += ["", "## Evidence-based findings", literal(generation["message"])]
    for key, heading in (("findings", "Source-reported facts (not independently verified)"), ("differences", "Model comparisons and inferences"), ("limitations", "Missing material and unverified questions")):
        lines += ["", "### " + heading]
        if not report["analysis"]:
            lines.append("No synthesized analysis generated.")
        else:
            cited = {e['citation_id']: e for e in report['evidence']}
            for index, claim in enumerate(report["analysis"][key]):
                scopes = {cited[c['id']]['content_scope'] for c in claim['citations']}
                scope = ('obtained abstract(s)' if scopes == {'abstract'} else
                         'obtained excerpts (' + ', '.join(sorted(scopes)) + ')')
                lines.append("- " + literal(claim["text"]))
                for citation in claim["citations"]:
                    lines.append(cite(key, index, citation))
                lines.append('  Scope: ' + scope + '; full source content and absence of unmentioned features are not established.')
    lines += ["", "## References and saved evidence"]
    for e in report["evidence"]:
        saved = ''
        if e.get('file_sha256'):
            page = e.get('page')
            saved = (f" · [Saved original file{f', page {page}' if page else ''}](/api/research/{report['run_id']}"
                     f"/files/{e['file_sha256']}?inline=1{f'#page={page}' if page else ''})")
        lines += [f"### Evidence {e['citation_id']} · {e['content_scope']}",
                  f"[Original source]({e['source_url']}){saved} · saved text offsets [{e['source_start']}, {e['source_end']})",
                  f"Document: {e['document_id']} · SHA-256: {e['content_hash']}", literal(e["excerpt"])]
    lines += ["", "## Retrieved or scanned papers and patents (unverified candidates)"]
    for doc in docs:
        lines += [f"- {literal(doc['title'])} — {doc['kind']}, {doc['content_scope']}",
                  f"  Source: {doc['source_url']}; ID: {literal(doc['source_id'])}",
                  f"  Creators: {literal(doc['creators'] or 'not supplied')}; date: {literal(doc['date'] or 'not supplied')}",
                  f"  Retrieved: {doc['fetched_at']}; origin: {doc.get('origin', 'current_search')}; SHA-256: {doc['content_hash']}",
                  "  " + literal(" ".join(doc["notes"]))]
        if doc.get('found_by'):
            lines.append('  Found by: ' + ', '.join(literal(x) for x in dict.fromkeys(f['source'] for f in doc['found_by'])))
        if doc.get('original'):
            o = doc['original']
            lines.append(f"  Original file saved: SHA-256 {o['sha256']}; {o['size']} bytes; {o['media_type']}; obtained {o['fetched_at']}; from {literal(o['source_url'])}")
    lines += ["", "## Search record"]
    for source in report["searches"]:
        lines.append(f"- {source['source']}: {source['status']}; query {literal(source.get('search_text', ''))}; returned {source.get('returned', 0)}; "
                     f"total hits {source.get('total_hits', 'unknown')}; {source.get('error') or 'no search error'}")
    for plan in report.get("query_plan", []):
        lines.append(f"{plan['query_id']}: {literal(plan['search_text'])} ({plan['method']})")
    lines += ["", "## Limitations"] + ["- " + x for x in report["limitations"]]
    lines += ["", "## Appendix: exact records", "### Research question", literal(report["query"]),
              "### Search scope", literal(json.dumps(report.get("configuration", {"legacy": "Europe PMC; 5 results/source"})))]
    for search in report["searches"]:
        lines.append(literal(json.dumps(search, ensure_ascii=False)))
    lines += ["### Generation and retrieval validation", literal(json.dumps(generation)), literal(json.dumps(report.get("retrieval", {})))]
    if support:
        lines += ["### Support check", literal(json.dumps(support, ensure_ascii=False))]
    if private:
        lines += ['### Disclosure approval', literal(json.dumps(private['approval'], ensure_ascii=False))]
    return "\n\n".join(lines) + "\n"


def run_online(*, query, public_query, root=None, sources=None, generator=None, progress=lambda stage: None,
               options=None, run_id=None, embedding_client=None, local_retrieval_query=None, private_context=None):
    if public_query is not True or not isinstance(query, str) or not 1 <= len(query.strip()) <= 4000:
        raise ValueError("Explicit public-content acknowledgement and a 1–4000 character question required")
    root = root or Path.cwd() / "artifacts" / "online"
    if not root.resolve().is_relative_to((Path.cwd() / "artifacts").resolve()):
        raise ValueError("Online storage must be within artifacts/")
    options = options or OnlineOptions()
    plan = options.plan(query)
    from uuid import UUID
    run_id = str(UUID(run_id)) if run_id else str(uuid4())
    factories = {"europe_pmc": lambda: EuropePMC("paper"), "europe_pat": lambda: EuropePMC("patent"),
                 "crossref": Crossref, "epo": EPO,
                 "openai_web": lambda: OpenAIWebSearch(options.web_model)}
    sources = sources if sources is not None else [factories[key]() for key in options.sources]
    searches, pending, documents = [], [], []
    def save_checkpoint(records=None, evidence=None, chunk_count=0, retrieval=None):
        known = records if records is not None else pack_documents(documents + [d for _, d in pending])[0]
        checkpoint({'schema_version': 'online-2', 'run_id': run_id, 'query': query,
                    'created_at': datetime.now(timezone.utc).isoformat(), 'configuration': options.record(),
                    'query_plan': plan, 'searches': searches, 'documents': known, 'duplicates': [],
                    'evidence': evidence or [], 'chunk_count': chunk_count, 'retrieval': retrieval or {},
                    'generation': {'status': 'not_generated', 'message': 'Saved stage checkpoint; model analysis not completed.',
                                   'semantic_correctness': 'not_verified'},
                    'analysis': None, 'limitations': LIMITATIONS,
                    **({'private_context': private_context} if private_context is not None else {})})
    save_checkpoint()
    progress("search")
    lock = threading.RLock()
    if options.mode == "online":
        # Channels run at the same time; each one sends its queries in turn. Results are
        # recorded in plan order (query, then source) whatever order they finish in.
        slots = {}

        def search_channel(source_index):
            source = sources[source_index]
            for item_index, item in enumerate(plan):
                cursor = "*"
                for page in range(1, options.pages + 1):
                    context = {"query_id": item["query_id"], "search_text": item["search_text"], "page": page,
                               "date_from": options.date_from, "date_to": options.date_to,
                               "page_size": options.page_size, "open_access_only_epmc": options.open_access_only}
                    check()
                    key = (item_index, source_index, page)
                    try:
                        found, search = source.search(item["search_text"], limit=options.page_size, page=page,
                            cursor=cursor, date_from=options.date_from, date_to=options.date_to,
                            open_access_only=options.open_access_only)
                        for d in found:
                            d.found_by = [{"source": d.source, "source_id": d.source_id, "source_url": d.source_url,
                                           "query_id": item["query_id"]}]
                        record = ({**search, **context, "result_ids": [d.source_id for d in found]}, [(source, d) for d in found])
                        cursor = search.get("next_cursor")
                    except SourceError as exc:
                        record = ({"source": source.name, "kind": source.kind, "status": "failed",
                                   "error": str(exc), "returned": 0, **context}, [])
                        cursor = None
                    with lock:
                        slots[key] = record
                        searches[:] = [slots[k][0] for k in sorted(slots)]
                        pending[:] = [pair for k in sorted(slots) for pair in slots[k][1]]
                        save_checkpoint()
                    if not cursor:
                        break

        parallel(search_channel, range(len(sources)), workers=len(sources))
    progress("fetch")
    fetched = set()
    fetcher = None
    if options.fetch_originals:
        owner = {id(d): source for source, d in pending}
        pending = [(owner[id(d)], d) for d in merge_documents([d for _, d in pending])]
        fetcher = PublicFetcher()
        fetch_deadline = time.monotonic() + 600
    work = []
    for source, document in pending:
        identity = (document.source, document.source_id)
        if identity not in fetched:
            fetched.add(identity)
            work.append((source, document))

    def fetch_one(pair):
        source, document = pair
        check()
        try:
            document = source.fetch(document)
        except SourceError as exc:
            document.notes.append(str(exc))
        if options.fetch_originals:
            if time.monotonic() < fetch_deadline:
                acquire(document, root, fetcher, fallbacks=options.fallback_lookups)
            else:
                document.notes.append('Original not attempted: download time budget used.')
        return document

    done = {}

    def fetched_one(index, document):
        with lock:
            done[index] = document
            documents[:] = [done[i] for i in sorted(done)]
            save_checkpoint()
    # A few downloads at once; each host still sees one request per document.
    documents[:] = parallel(fetch_one, work, workers=FETCH_WORKERS if options.fetch_originals else 1, on_done=fetched_one)
    if options.fetch_originals:
        documents = merge_documents(documents)  # the same file or text found under different identifiers
    records, duplicates = pack_documents(documents)
    for row in records:
        filename = root / "library" / (row["document_id"] + "-" + row["content_hash"] + ".json")
        if not filename.exists():
            write_reports([(filename, json.dumps(row, ensure_ascii=False, indent=2))], root=root)
        row["origin"] = "current_search"
    unreadable = 0
    library_excluded = 0
    if options.mode == "library":
        records, unreadable = library(root)
        selected_names = {factories[key]().name for key in options.sources}
        retained = []
        for row in records:
            day = row.get("date", "")
            if len(day) == 8 and day.isdigit():
                day = day[:4] + "-" + day[4:6] + "-" + day[6:]
            excluded = row["source"] not in selected_names
            if options.date_from or options.date_to:
                try:
                    from datetime import date
                    date.fromisoformat(day)
                    excluded |= bool(options.date_from and day < options.date_from or options.date_to and day > options.date_to)
                except (ValueError, TypeError):
                    excluded = True
            if options.open_access_only and row["source"] == "Europe PMC MED" and not row.get("fulltext_id"):
                excluded = True
            if excluded:
                library_excluded += 1
            else:
                retained.append(row)
        records = retained
        for row in records:
            row["origin"] = "historical_library"
    progress("retrieval")
    evidence, chunk_count, retrieval = retrieve(
        local_retrieval_query or query, records, retriever=options.retriever, client=embedding_client,
        cache_path=root / "cache" / (run_id + ".json"), features=(private_context or {}).get("features"))
    retrieval.update(unreadable_library_records=unreadable, library_filter_excluded=library_excluded)
    save_checkpoint(records, evidence, chunk_count, retrieval)
    progress("generation")
    analysis = None
    generation = {"status": "not_generated", "message": "No selected evidence available; synthesis skipped.",
                  "configured_model": os.getenv("PATENT_GENERATION_MODEL"), "citation_integrity": "not_checked",
                  "semantic_correctness": "not_verified"}
    if retrieval["status"] == "failed":
        generation["message"] = "Evidence filtering failed; analysis skipped. Saved files remain available."
    if evidence:
        client = None
        try:
            client = generator if generator is not None else GenerationClient.configured()
            analysis = validate_analysis(client.generate(query, evidence), evidence)
            metadata = getattr(client, "last_metadata", {})
            if not isinstance(metadata, dict):
                metadata = {}
            generation.update(metadata, status="generated_citations_checked", citation_integrity="passed",
                              message="Citation IDs and quotes checked; semantic correctness unverified.")
        except GenerationError as exc:
            metadata = getattr(client, "last_metadata", {})
            if isinstance(metadata, dict):
                generation.update(metadata)
            generation["message"] = str(exc)
            if isinstance(exc, CitationError):
                generation["citation_integrity"] = "failed"
    report = {"schema_version": "online-2", "run_id": run_id, "query": query.strip(),
              "created_at": datetime.now(timezone.utc).isoformat(), "configuration": options.record(),
              "query_plan": plan, "retrieval": retrieval,
              "public_query_confirmed": True, "searches": searches, "documents": records,
              "duplicates": duplicates, "chunk_count": chunk_count, "evidence": evidence,
              "generation": generation, "analysis": analysis, "limitations": LIMITATIONS}
    if private_context is not None:
        report['private_context'] = private_context
        report['limitations'] = [x for x in LIMITATIONS if not x.startswith('Public/fictional')] + [
            'Private local workflow: queries were explicitly approved; this does not certify anonymization.']
    progress("report")
    markdown = render_online(report)
    run_dir = root / "runs" / report["run_id"]
    write_reports([(run_dir / "report.json", json.dumps(report, ensure_ascii=False, indent=2)),
                   (run_dir / "report.md", markdown)], root=root)
    return report


def regenerate_report(saved, *, root, run_id, generator=None, progress=lambda stage: None, private_context=None, embedding_client=None):
    """Only saved, hash-checked evidence; no source adapter or library search."""
    import copy
    from patent_agent.online_store import validate_documents
    report = copy.deepcopy(saved)
    if private_context is not None:
        report['private_context'] = private_context
    validate_documents(report['documents'])
    docs = {d['document_id']: d for d in report['documents']}
    for e in report['evidence']:
        if docs[e['document_id']]['text'][e['source_start']:e['source_end']] != e['excerpt']:
            raise ValueError('Saved evidence mismatch')
    report.update(run_id=run_id, parent_run_id=saved['run_id'], created_at=datetime.now(timezone.utc).isoformat(), analysis=None)
    report['generation'] = {'status': 'not_generated', 'message': 'Generation not completed.', 'semantic_correctness': 'not_verified'}
    if not report['evidence']:
        progress('retrieval')
        context = report.get('private_context') or {}
        report['evidence'], report['chunk_count'], report['retrieval'] = retrieve(
            context.get('invention') or report['query'], report['documents'],
            retriever=report['configuration'].get('retriever', 'bm25'), features=context.get('features'),
            cache_path=root / 'cache' / (run_id + '.json'), client=embedding_client)
        report['retrieval']['origin'] = 'saved_stage_documents'
    checkpoint(report)
    progress('generation')
    if not report['evidence'] and report['retrieval'].get('status') != 'failed':
        raise GenerationError('No ranked evidence available. Retain this checkpoint; a new search requires review and approval.')
    try:
        if not report['evidence']:
            raise GenerationError('Evidence filtering failed; analysis skipped. Saved files remain available.')
        client = generator or GenerationClient.configured()
        report['analysis'] = validate_analysis(client.generate(report['query'], report['evidence']), report['evidence'])
        report['generation'].update(getattr(client, 'last_metadata', {}), status='generated_citations_checked',
                                    citation_integrity='passed', message='Quotes checked; semantic correctness unverified.')
    except GenerationError as exc:
        report['generation']['message'] = str(exc)
    progress('report')
    write_reports([(root / 'runs' / run_id / 'report.json', json.dumps(report, ensure_ascii=False, indent=2)),
                   (root / 'runs' / run_id / 'report.md', render_online(report))], root=root)
    return report
