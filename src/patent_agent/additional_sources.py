"""Official Crossref metadata and credential-gated EPO OPS adapters."""
import base64
from datetime import datetime, timezone
import json
import os
import re
from urllib.parse import quote, urlencode
import xml.etree.ElementTree as ET

from patent_agent.online_sources import PublicDocument, PublicTransport, SourceError, plain


def now():
    return datetime.now(timezone.utc).isoformat()


def xml(data):
    if b'<!ENTITY' in data:
        raise SourceError('XML entity declarations rejected')
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        raise SourceError('Invalid source XML') from None


def texts(root, tag):
    return [' '.join(e.itertext()).strip() for e in root.findall('.//{*}' + tag)]


class Crossref:
    name, kind = 'Crossref', 'paper'

    def __init__(self, transport=None):
        self.transport = transport or PublicTransport()

    def search(self, query, limit=5, *, page=1, cursor='*', date_from='', date_to='', open_access_only=False):
        params = {'query.bibliographic': query, 'rows': limit, 'offset': (page - 1) * limit}
        filters = ['type:journal-article']
        if date_from:
            filters.append('from-pub-date:' + date_from)
        if date_to:
            filters.append('until-pub-date:' + date_to)
        if filters:
            params['filter'] = ','.join(filters)
        encoded = urlencode(params)
        try:
            payload = json.loads(self.transport.get('https://api.crossref.org/works?' + encoded))['message']
            documents = []
            for row in payload['items']:
                identifier = row['DOI']
                title = plain(' '.join(row.get('title', [])))
                abstract = plain(row.get('abstract'))
                date = '-'.join(str(n).zfill(2) for n in row.get('published', {}).get('date-parts', [[]])[0])
                authors = '; '.join(' '.join(a.get(k, '') for k in ('given', 'family')) for a in row.get('author', []))
                documents.append(PublicDocument('paper', self.name, identifier, title, authors, date,
                    'https://doi.org/' + quote(identifier, safe='/'), now(), abstract or title,
                    'abstract' if abstract else 'metadata', ['Crossref journal-article metadata/abstract only.'],
                    doi=identifier, page_url='https://doi.org/' + quote(identifier, safe='/'),
                    pdf_urls=[u['URL'] for u in row.get('link') or [] if u.get('content-type') == 'application/pdf']))
            return documents, {'source': self.name, 'kind': self.kind, 'query_sent': encoded,
                'total_hits': payload['total-results'], 'returned': len(documents), 'status': 'ok', 'error': None,
                'next_cursor': str(page + 1) if len(documents) == limit else None,
                'notes': ['Open-access-only applies to Europe PMC papers, not Crossref metadata.'] if open_access_only else []}
        except (ValueError, KeyError, TypeError, AttributeError):
            raise SourceError('Crossref returned invalid metadata') from None

    def fetch(self, document):
        return document


class EPO:
    name, kind = 'EPO OPS', 'patent'
    base = 'https://ops.epo.org/3.2/'

    def __init__(self, transport=None):
        self.transport = transport or PublicTransport()
        self.token = None

    def request(self, path):
        if self.token is None:
            key, secret = os.getenv('EPO_CONSUMER_KEY'), os.getenv('EPO_CONSUMER_SECRET')
            if not key or not secret:
                raise SourceError('Not configured: EPO_CONSUMER_KEY and EPO_CONSUMER_SECRET required for authorized OPS access')
            auth = base64.b64encode((key + ':' + secret).encode()).decode()
            try:
                response = self.transport.request(self.base + 'auth/accesstoken', data=b'grant_type=client_credentials',
                    headers={'Authorization': 'Basic ' + auth, 'Content-Type': 'application/x-www-form-urlencoded'})
                self.token = json.loads(response)['access_token']
                if not isinstance(self.token, str) or not self.token:
                    raise ValueError()
            except (ValueError, KeyError, TypeError):
                raise SourceError('Invalid OPS authentication response') from None
        return self.transport.request(self.base + 'rest-services/' + path,
            headers={'Authorization': 'Bearer ' + self.token, 'Accept': 'application/xml'})

    def search(self, query, limit=5, *, page=1, cursor='*', date_from='', date_to='', open_access_only=False):
        terms = re.findall(r'[^\W_]+', query, re.UNICODE)
        expression = ' AND '.join('ta="' + t + '"' for t in terms)
        if date_from:
            expression += ' AND pd>=' + date_from.replace('-', '')
        if date_to:
            expression += ' AND pd<=' + date_to.replace('-', '')
        encoded = urlencode({'q': expression, 'Range': f'{(page-1)*limit+1}-{page*limit}'})
        root = xml(self.request('published-data/search/biblio?' + encoded))
        search = root.find('.//{*}biblio-search')
        if search is None:
            raise SourceError('OPS response missing search metadata')
        documents = []
        for row in root.findall('.//{*}exchange-document'):
            country, number, kind = row.get('country', ''), row.get('doc-number', ''), row.get('kind', '')
            identifier = f'{country}.{number}.{kind}'
            if not re.fullmatch(r'[A-Z]{2}\.[A-Za-z0-9]+\.[A-Z0-9]+', identifier):
                raise SourceError('Invalid OPS publication identifier')
            title = ' / '.join(texts(row, 'invention-title'))
            abstract = '\n'.join(texts(row, 'abstract'))
            dates = texts(row.find('.//{*}publication-reference'), 'date') if row.find('.//{*}publication-reference') is not None else []
            documents.append(PublicDocument('patent', self.name, identifier, title,
                '; '.join(texts(row, 'applicant-name')), dates[0] if dates else '',
                'https://worldwide.espacenet.com/publicationDetails/biblio?CC=' + country + '&NR=' + number + '&KC=' + kind,
                now(), abstract or title, 'abstract' if abstract else 'metadata', ['Claims/description not obtained.']))
        try:
            hits = int(search.get('total-result-count', '0'))
        except ValueError:
            raise SourceError('Invalid OPS hit count') from None
        return documents, {'source': self.name, 'kind': self.kind, 'query_sent': encoded,
            'total_hits': hits, 'returned': len(documents), 'status': 'ok', 'error': None,
            'next_cursor': str(page + 1) if page * limit < hits else None}

    def fetch(self, document):
        sections, notes = [], []
        for section in ('claims', 'description'):
            path = 'published-data/publication/docdb/' + document.source_id + '/' + section
            try:
                root = xml(self.request(path))
                values = texts(root, section)
                if not values:
                    raise SourceError('Requested patent section unavailable')
                sections.append(section.upper() + '\n' + '\n'.join(values))
            except SourceError as exc:
                notes.append(section + ': ' + str(exc))
        if sections:
            document.text = '\n\n'.join(sections)
            document.content_scope = 'patent_sections'
            document.fulltext_url = self.base + 'rest-services/published-data/publication/docdb/' + document.source_id
            document.notes = ['Extracted claims and/or description only, not a complete patent document.'] + notes
        else:
            document.notes.extend(notes)
        return document
