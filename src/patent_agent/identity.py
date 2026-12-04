"""Cross-channel identity for the same publication or the same saved file."""
import hashlib
import re
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

SCOPE_RANK = {'metadata': 0, 'web_page': 1, 'abstract': 2, 'patent_sections': 3, 'body_text': 3, 'full_text': 3, 'pdf_text': 4}


def clean_url(url):
    """Public http(s) URL without fragment or tracking parameters, else ''."""
    try:
        parts = urlsplit(str(url or ''))
        if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.password:
            return ''
        query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not k.startswith('utm_')])
        return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, query, ''))
    except ValueError:
        return ''


def patent_number(value):
    match = re.search(r'(?<![A-Za-z])([A-Z]{2})[.\-]?(\d{5,13})[.\-]?([A-Z]\d?)?(?![A-Za-z0-9])', value)
    if not match:
        return ''
    country, number = match[1], match[2]
    if country == 'US' and len(number) >= 10 and number[:2] in ('19', '20'):
        number = number[:4] + str(int(number[4:]))  # sources differ in zero padding
    return country + number


def url_keys(url):
    parts, keys = urlsplit(url), set()
    host, path = (parts.hostname or ''), unquote(parts.path)
    doi = re.search(r'10\.\d{4,9}/[^\s?#]+', path)
    if doi:
        keys.add('doi:' + re.sub(r'(/(pdf|epdf|full|abstract|html)|\.pdf)$', '', doi[0].rstrip('/').lower()))
    if 'patent' in host or 'espacenet' in host:
        match = re.search(r'CC=([A-Z]{2}).*?NR=(\w+)', parts.query)
        number = patent_number(match[1] + match[2] if match else path)
        if number:
            keys.add('patent:' + number)
    pmc = re.search(r'PMC\d+', path)
    if pmc:
        keys.add('pmc:' + pmc[0])
    pmid = re.search(r'/(\d{5,9})/?$', path) if host.startswith('pubmed.') else None
    if pmid:
        keys.add('pmid:' + pmid[1])
    return keys


def identity_kind(url):
    keys = url_keys(url)
    if any(k.startswith('patent:') for k in keys):
        return 'patent'
    return 'paper' if keys else 'web'


def identity_keys(document):
    keys = {'url:' + re.sub(r'^https?://(www\.)?', '', clean_url(u)).rstrip('/') for u in (document.source_url, document.page_url) if u}
    for url in (document.source_url, document.page_url, *document.pdf_urls):
        keys |= url_keys(url)
    if document.doi:
        keys.add('doi:' + document.doi.lower())
    if document.fulltext_id:
        keys.add('pmc:' + document.fulltext_id)
    if document.source == 'Europe PMC MED':
        keys.add('pmid:' + document.source_id)
    if document.kind == 'patent' and document.source != 'OpenAI Web Search' and patent_number(document.source_id):
        keys.add('patent:' + patent_number(document.source_id))
    if document.original:
        keys.add('file:' + document.original['sha256'])
    if document.content_scope != 'metadata' and len(document.text) > 200:
        keys.add('text:' + hashlib.sha256(document.text.encode()).hexdigest())
    return keys


def merge_documents(documents):
    """Keep the richest copy of each publication and every channel that found it."""
    groups = []
    for document in documents:
        group = {'keys': identity_keys(document), 'docs': [document]}
        hits = [g for g in groups if g['keys'] & group['keys']]
        if not hits:
            groups.append(group)
            continue
        hits[0]['docs'] += [d for g in hits[1:] for d in g['docs']] + [document]
        hits[0]['keys'] = set().union(group['keys'], *(g['keys'] for g in hits))
        groups = [g for g in groups if not any(g is h for h in hits[1:])]
    merged = []
    for group in groups:
        docs = group['docs']
        best = max(docs, key=lambda d: (bool(d.original), SCOPE_RANK.get(d.content_scope, 0), d.kind != 'web'))
        found = []
        for d in docs:
            for row in d.found_by:
                if row not in found:
                    found.append(row)
        best.found_by = found
        best.pdf_urls = list(dict.fromkeys(u for d in docs for u in d.pdf_urls))
        best.page_url = best.page_url or next((d.page_url for d in docs if d.page_url), '')
        best.doi = best.doi or next((d.doi for d in docs if d.doi), '')
        best.kind = next((d.kind for d in [best, *docs] if d.kind != 'web'), 'web')
        merged.append(best)
    return merged
