"""Bounded retrieval of publicly accessible originals found by approved searches.

Every hop must be HTTPS on port 443 to a public IPv4 address, and the connection is
pinned to the address that was checked. No cookies, proxies, logins or retries; a
page that refuses automated access is recorded as a failure, never worked around.
"""
from dataclasses import dataclass
from html.parser import HTMLParser
import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import time
from urllib.parse import urljoin, urlsplit, urlunsplit
from uuid import uuid4

from patent_agent.additional_sources import now
from patent_agent.online_sources import SourceError
from patent_agent.task_control import check, operation

MAX_PDF, MAX_HTML, MAX_PAGES = 30_000_000, 5_000_000, 120
PDF_TYPES = ('', 'application/pdf', 'application/x-pdf', 'application/octet-stream', 'binary/octet-stream')


@dataclass
class Fetched:
    url: str
    kind: str  # 'pdf' or 'html'
    data: bytes
    charset: str = 'utf-8'


class _PinnedConnection(http.client.HTTPSConnection):
    def __init__(self, host, address):
        super().__init__(host, 443, timeout=20, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        raw = socket.create_connection((self.address, 443), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def public_target(url):
    """Validate one hop. Returns (normalized https URL, host, checked address)."""
    try:
        parts = urlsplit(url)
        port = parts.port
        host = (parts.hostname or '').encode('idna').decode()
    except (ValueError, UnicodeError):
        raise SourceError('Invalid document URL') from None
    if parts.scheme not in ('http', 'https') or not host or parts.username or parts.password or port not in (None, 443):
        raise SourceError('Document URL rejected: public HTTPS on the standard port required')
    try:
        addresses = {row[4][0] for row in socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)}
    except OSError:
        raise SourceError('Document host could not be resolved') from None
    if not addresses or any(not ipaddress.ip_address(a).is_global or ipaddress.ip_address(a).is_multicast for a in addresses):
        raise SourceError('Document URL rejected: host is not a public address')
    target = urlunsplit(('https', host, parts.path or '/', parts.query, ''))
    return target, host, sorted(addresses)[0]


class PublicFetcher:
    def open(self, host, address, path):
        connection = _PinnedConnection(host, address)
        connection.request('GET', path, headers={'User-Agent': 'PatentResearch/0.4', 'Accept': 'application/pdf,text/html;q=0.9',
                                                 'Accept-Encoding': 'identity'})
        return connection, connection.getresponse()

    def get(self, url):
        deadline = time.monotonic() + 60
        for _ in range(6):
            url, host, address = public_target(url)
            parts = urlsplit(url)
            connection = None
            try:
                with operation('external document fetch (20s socket timeout)'):
                    connection, response = self.open(host, address, parts.path.replace(' ', '%20') + ('?' + parts.query if parts.query else ''))
                    if response.status in (301, 302, 303, 307, 308):
                        url = urljoin(url, response.getheader('Location') or '')
                        continue
                    if response.status != 200:
                        raise SourceError(f'Document host returned HTTP {response.status}')
                    return self.read(url, response, deadline)
            except (OSError, http.client.HTTPException, ValueError):
                raise SourceError('Document download timed out or failed') from None
            finally:
                if connection:
                    connection.close()
        raise SourceError('Too many redirects')

    @staticmethod
    def read(url, response, deadline):
        header = response.getheader('Content-Type') or ''
        media = header.split(';')[0].strip().lower()
        charset = re.search(r'charset="?([\w-]+)', header)
        if media not in PDF_TYPES + ('text/html', 'application/xhtml+xml', 'text/plain'):
            raise SourceError('Unsupported document type')
        maximum = MAX_PDF if media in PDF_TYPES else MAX_HTML
        data = bytearray()
        while chunk := response.read(65536):
            data += chunk
            check()
            if len(data) > maximum:
                raise SourceError('Document exceeds the download size limit')
            if time.monotonic() > deadline:
                raise SourceError('Document download exceeded 60 seconds')
        is_pdf = b'%PDF-' in data[:1024]
        if is_pdf != (media in PDF_TYPES):
            raise SourceError('Downloaded content does not match its declared type')
        return Fetched(url, 'pdf' if is_pdf else 'html', bytes(data), charset[1] if charset else 'utf-8')


# Parsed out of process: malformed PDFs can exhaust CPU or memory.
_EXTRACT = '''
import io, json, sys
from pypdf import PdfReader
reader = PdfReader(io.BytesIO(sys.stdin.buffer.read()))
if reader.is_encrypted and not reader.decrypt(""):
    raise SystemExit(3)
total, pages = len(reader.pages), []
for page in reader.pages[:int(sys.argv[1])]:
    try:
        pages.append(page.extract_text() or "")
    except Exception:
        pages.append("")
json.dump({"total": total, "pages": pages}, sys.stdout)
'''


def read_pdf(data, pages=MAX_PAGES):
    """(text, page spans, total pages). Raises if the file cannot be opened."""
    try:
        result = subprocess.run([sys.executable, '-I', '-c', _EXTRACT, str(pages)], input=data,
                                capture_output=True, timeout=90, check=True)
        value = json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        if pages:
            return read_pdf(data, 0)  # readable original, but too slow to extract text
        raise SourceError('Downloaded PDF could not be opened; not saved') from None
    except (subprocess.SubprocessError, OSError, ValueError):
        raise SourceError('Downloaded PDF could not be opened; not saved') from None
    if not value['total']:
        raise SourceError('Downloaded PDF has no pages; not saved')
    text, spans = '', []
    for number, raw in enumerate(value['pages'], 1):
        raw = raw.encode('utf-8', 'ignore').decode()
        page = '\n'.join(' '.join(p.split()) for p in re.split(r'\n\s*\n', raw) if p.strip())
        if not page:
            continue
        text += '\n\n' if text else ''
        spans.append({'page': number, 'start': len(text), 'end': len(text) + len(page)})
        text += page
    return text, spans, value['total']


class PageParser(HTMLParser):
    SKIP = {'script', 'style', 'noscript', 'nav', 'header', 'footer', 'form', 'svg', 'template', 'aside'}
    BLOCK = {'p', 'div', 'li', 'br', 'tr', 'section', 'article', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'td', 'dd', 'dt'}

    def __init__(self):
        super().__init__()
        self.parts, self.title, self.meta, self.skip, self.in_title = [], '', {}, [], False
        self.main, self.sections = [], []  # marked patent abstract/description/claims, without citation tables

    def handle_starttag(self, tag, attrs):
        row = dict(attrs)
        if tag == 'meta' and row.get('name') and row.get('content'):
            self.meta.setdefault(row['name'].lower(), row['content'].strip())
        if tag in self.SKIP:
            self.skip.append(tag)
        self.in_title = tag == 'title'
        if tag == 'section':
            self.sections.append(row.get('itemprop') in ('abstract', 'description', 'claims'))
        if tag in self.BLOCK:
            self.add('\n\n')

    def add(self, text):
        self.parts.append(text)
        if any(self.sections):
            self.main.append(text)

    def handle_endtag(self, tag):
        if tag in self.skip:
            while self.skip.pop() != tag:
                pass
        if tag == 'title':
            self.in_title = False
        if tag in self.BLOCK:
            self.add('\n\n')
        if tag == 'section' and self.sections:
            self.sections.pop()

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        elif not self.skip:
            self.add(data)

    def text(self):
        blocks = (' '.join(b.split()) for b in re.split(r'\n\n+', ''.join(self.main or self.parts)))
        return '\n'.join(b for b in blocks if b)  # single breaks let short blocks form one passage


def save_original(root, data):
    digest = hashlib.sha256(data).hexdigest()
    directory = root / 'files'
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(directory, 0o700)
    target = directory / (digest + '.pdf')
    if not target.exists() or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
        temp = directory / (str(uuid4()) + '.tmp')
        try:
            with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as stream:
                stream.write(data)
            os.replace(temp, target)
        finally:
            temp.unlink(missing_ok=True)
    return digest


def acquire(document, root, fetcher, fallbacks=False, lookup=None):
    """Attach a saved original and/or fuller text. Failures only add notes."""
    def use_pdf(fetched):
        text, pages, total = read_pdf(fetched.data)
        digest = save_original(root, fetched.data)
        document.original = {'sha256': digest, 'media_type': 'application/pdf', 'size': len(fetched.data),
                             'page_count': total, 'source_url': fetched.url, 'fetched_at': now(), 'title': document.title}
        if len(text) >= 200:
            document.text, document.pages, document.content_scope = text, pages, 'pdf_text'
            document.notes = ['Original PDF saved; text extracted by page without figures or table layout.']
            if total > MAX_PAGES:
                document.notes.append(f'Text extracted from the first {MAX_PAGES} of {total} pages.')
        else:
            document.notes.append('Original PDF saved, but it has no usable text layer; earlier text scope retained.')

    def attempt(url):
        try:
            fetched = fetcher.get(url)
            if fetched.kind == 'pdf':
                use_pdf(fetched)
            return fetched
        except SourceError as exc:
            document.notes.append('Original not obtained: ' + str(exc))

    def read_page(url, upgrade_abstract=False):
        fetched = attempt(url)
        if document.original or fetched is None or fetched.kind != 'html':
            return
        page = PageParser()
        try:
            page.feed(fetched.data.decode(fetched.charset, 'replace'))
        except LookupError:
            page.feed(fetched.data.decode('utf-8', 'replace'))
        document.doi = document.doi or page.meta.get('citation_doi', '').removeprefix('https://doi.org/')
        if page.title.strip() and document.title == document.source_url:
            document.title = ' '.join(page.title.split())[:500]
        link = page.meta.get('citation_pdf_url')
        if link:
            attempt(urljoin(fetched.url, link))
        text = page.text()
        if len(text) >= 400 and (document.content_scope == 'metadata' or upgrade_abstract and
                                 document.content_scope == 'abstract' and len(text) > 2 * len(document.text or '')):
            document.text, document.content_scope = text, 'web_page'
            document.notes.append('Text comes from the web page' + ('.' if document.original else '; no original file saved.'))

    tried = set()
    for url in document.pdf_urls[:2]:
        tried.add(url)
        attempt(url)
        if document.original:
            return document
    if document.page_url and document.page_url not in tried:
        tried.add(document.page_url)
        read_page(document.page_url)
    if document.original or not fallbacks:
        return document
    # The returned host refused or had no file: look the same public identifier up elsewhere.
    number = patent_number(document)
    if number:
        url = f'https://patents.google.com/patent/{number}/en'
        if url not in tried:
            tried.add(url)
            document.notes.append(f'Trying Google Patents for {number}.')
            read_page(url, upgrade_abstract=True)
    if document.content_scope in ('abstract', 'metadata', 'web_page') and document.doi and not document.original:
        from patent_agent.online_sources import PublicTransport
        for url in openalex_pdf_urls(document.doi, lookup or PublicTransport())[:2]:
            if url not in tried:
                tried.add(url)
                attempt(url)
                if document.original:
                    document.notes.append('Original found through OpenAlex open-access locations.')
                    break
    return document


PATENT_NUMBER = re.compile(r'^(US|EP|WO|CN|JP|KR|DE|GB|FR|CA|AU|TW|RU|ES|IT|NL|SE|CH|AT|BR|IN|MX)\d{4,}([A-Z]\d?)?$')
FALLBACK_HOSTS = {'google_patents': 'https://patents.google.com/ (patent number of a returned result only)',
                  'openalex': 'https://api.openalex.org/works/ (DOI of a returned result only)'}


def patent_number(document):
    """Publication number of a patent result, when one of its identifiers has the usual form."""
    for value in (document.source_id, getattr(document, 'publication_number', '')):
        value = re.sub(r'[\s,/-]', '', str(value or '')).upper()
        if document.kind == 'patent' and PATENT_NUMBER.match(value):
            return value
    return ''


def google_patent_ids(number):
    """At most two spellings Google Patents may use: as given, then the usual full form
    (US 2011/015142 -> US20110015142A1; kind code A1 or B1 added when missing)."""
    match = re.match(r'^([A-Z]{2})(\d+)([A-Z]\d?)?$', number)
    country, digits, kind = match.groups()
    if country == 'US' and len(digits) == 10 and digits[:2] in ('19', '20'):
        digits = digits[:4] + '0' + digits[4:]  # Europe PMC drops the leading zero of the serial
    if not kind:
        kind = 'B1' if country == 'KR' else 'A1'
    elif len(kind) == 1 and country in ('KR', 'US', 'CN', 'JP'):
        kind += '1' if not (country == 'CN' and kind in 'AUY') else ''
    full = country + digits + kind
    return [number] if full == number else [number, full]


def openalex_pdf_urls(doi, lookup):
    """Open-access PDF links that OpenAlex lists for a DOI. Only the DOI is sent."""
    from urllib.parse import quote
    try:
        payload = json.loads(lookup.get('https://api.openalex.org/works/doi:' + quote(doi.strip(), safe='/') +
                                        '?select=locations,best_oa_location'))
    except (SourceError, ValueError):
        return []
    urls = []
    for location in [payload.get('best_oa_location') or {}] + list(payload.get('locations') or []):
        url = (location or {}).get('pdf_url')
        if isinstance(url, str) and url.startswith(('https://', 'http://')) and url not in urls:
            urls.append(url)
    return urls
