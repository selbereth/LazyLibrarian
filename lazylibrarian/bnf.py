# Bibliothèque nationale de France (National Library of France) metadata source
# Adapted from lazylibrarian/kb.py
# SPDX-License-Identifier: GPL-3.0-or-later

# The BnF general catalogue through the public SRU interface, records in UNIMARC (marcxchange)
# documentation: https://api.bnf.fr/fr/api-sru-catalogue-general
# example
# https://catalogue.bnf.fr/api/SRU?version=1.2&operation=searchRetrieve&recordSchema=unimarcXchange
#     &query=bib.author all "Tolkien" and bib.title all "hobbit" and bib.doctype any "a"

import contextlib
import logging
import re
import traceback
import unicodedata
from queue import Queue
from urllib.parse import urlencode

# Two different iso639 libraries, see bn.py
try:
    from iso639 import Lang
except (ImportError, ModuleNotFoundError):
    Lang = None
try:
    from iso639 import languages as iso_langs
except (ImportError, ModuleNotFoundError):
    iso_langs = None
try:
    from lxml import etree
except ImportError:
    etree = None

from rapidfuzz import fuzz
from rapidfuzz.utils import default_process

import lazylibrarian
from lazylibrarian import database
from lazylibrarian.blockhandler import BLOCKHANDLER
from lazylibrarian.bookdict import (
    add_author_books_to_db,
    add_bookdict_to_db,
    validate_bookdict,
    warn_about_bookdict,
)
from lazylibrarian.cache import fetch_url
from lazylibrarian.config2 import CONFIG
from lazylibrarian.filesystem import DIRS, syspath
from lazylibrarian.formatter import (
    get_list,
    is_valid_isbn,
    plural,
    replace_all,
    strip_quotes,
    thread_name,
    unaccented,
)
from lazylibrarian.provider_utils import get_hashed_filename, is_in_cache, read_from_cache


class BNF:
    def __init__(self):
        return

    __bnfname__ = "Bibliothèque nationale de France"
    __bnfid__ = "bnf"

    logger = logging.getLogger(__name__)
    searchinglogger = logging.getLogger('special.searching')
    active = True

    # Book ids are the BnF ark name without its 'cb' prefix, eg 'BNF42777202b' for ark:/12148/cb42777202b
    ID_PREFIX = 'BNF'
    # Publishers' collections (UNIMARC 410), not real book series. Used when a record only has
    # an unlinked series statement (225)
    cfg_unwanted_series_names = [
        r'^Folio', r'^Le Livre de poche', r'^Livre de poche', r'^Pocket', r"^J'ai lu", r'^Points\b',
        r'^Babel\b', r'^10[/-]18', r'^Biblioth[eè]que (rose|verte|rouge et or)', r'^Que sais-je',
        r'^Librio', r'^GF\b', r'^Presses pocket', r'^Le Masque', r'^Rivages', r'^Actes noirs',
        r'^Spécial suspense', r'^Grands romans', r'^Collection blanche', r'^Blanche$', r'^Du monde entier',
        r'^La Pléiade', r'^Bibliothèque de la Pléiade', r'^Littérature', r'^Romans?$', r'^Série noire',
        r'^Policier', r'^Thriller', r'^Classiques', r'^Étonnants classiques', r'^Petits classiques',
        r'^Pocket jeunesse', r'^Castor poche', r'^Folio junior', r'^Le Livre de poche jeunesse',
        r'^Grands caractères', r'^Gros caractères', r'^Feryane', r"^À vue d'oeil", r'^Corps 16',
        r'^Best-sellers?', r'^Nouveaux horizons', r'^France loisirs', r'^Le Grand livre du mois',
        r'^Collection ',
    ]
    # Imprint series run to hundreds of numbers, a book series rarely does
    cfg_max_series_index = 100
    # BnF 'bib.language' filter values (ISO 639-2/B), keyed by what IMP_PREFLANG may hold for that language
    BNF_LANGUAGES = {
        'fre': ['fr', 'fre', 'fra', 'french', 'français', 'francais'],
        'eng': ['en', 'eng', 'en-us', 'en-gb', 'english'],
        'ger': ['de', 'ger', 'deu', 'german'],
        'spa': ['es', 'spa', 'spanish'],
        'ita': ['it', 'ita', 'italian'],
        'dut': ['nl', 'nld', 'dut', 'dutch', 'flemish'],
        'bre': ['br', 'bre', 'breton'],
        'oci': ['oc', 'oci', 'occitan'],
    }
    # Roles (UNIMARC relator codes) of the writer of a book: author, scenarist (comics)
    AUTHOR_ROLES = ('070', '690', '')
    # Name fields, primary, co-author and secondary responsibility
    NAME_TAGS = ('700', '701', '702')
    # Non sorting markers BnF puts around articles, eg '\x88Les \x89Misérables'
    NON_SORTING = re.compile(r'[\x88\x89\x98\x9c]')
    # Records per page
    cfg_page_size = 100
    # Stop paging a search after this many pages
    cfg_max_pages = 10

    QUERYURL = 'https://catalogue.bnf.fr/api/SRU?%s'
    BOOKURL = 'https://catalogue.bnf.fr/ark:/12148/cb%s'
    ARK = 'ark:/12148/cb%s'
    NS = {'srw': 'http://www.loc.gov/zing/srw/',
          'mxc': 'info:lc/xmlns/marcxchange-v2'}

    @classmethod
    def ark_name(cls, bookid):
        """ The BnF ark name of a book id without its 'cb', 'BNF42777202b' -> '42777202b' """
        bookid = str(bookid or '').strip()
        if bookid.upper().startswith(cls.ID_PREFIX):
            bookid = bookid[len(cls.ID_PREFIX):]
        if bookid.lower().startswith('cb'):
            bookid = bookid[2:]
        return bookid.lower()

    def _search(self, query: str, generic_cover: str = "", start=0, limit=10) -> tuple[list, bool, int]:
        """ Return a list of meta records, whether the results came from cache,
            and the record position to fetch the next page from (0 if no more pages) """
        try:
            if not self.active:
                return [], False, 0

            val = []
            in_cache = 0
            next_start = 0

            bnfid = None
            isbn = ''
            title = ''
            author = ''

            free_text = False
            if query.startswith('bnf-id:'):
                bnfid = self.ark_name(query.replace('bnf-id:', ''))
            elif query.startswith('isbn:'):
                isbn = query.replace('isbn:', '').strip()
            elif '<ll>' in query:
                title, author = query.split('<ll>')
                # eg the api findBook sends 'title<ll>' with no author, that is free text too
                free_text = not author.strip()
            else:
                # Free text, may hold title and author words in any order
                title = query
                free_text = True

            # Query variations get increasingly fuzzy, use the first one that finds anything.
            # Free text has no single right variation, so merge the results of all of them,
            # without paging as the start position only applies to one query
            queries = self._create_query_variations(bnfid, isbn, author, title, free_text)
            # Filter on the server, BnF holds many translations that would only be dropped later
            language = '' if bnfid or isbn else self._bnf_language()
            seen = set()
            for cql in queries:
                try:
                    if language:
                        cql = f'{cql} and bib.language any "{language}"'
                    results, cached, total = self._execute_query(cql, start=1 if free_text else start or 1,
                                                                 limit=limit)
                    in_cache += cached
                    if not results:
                        continue

                    if not free_text:
                        position = (start or 1) + len(results)
                        if position <= total:
                            next_start = position

                    for record in results:
                        book_data = self._parse_record(record)
                        if not book_data or book_data['bnfid'] in seen:
                            continue
                        seen.add(book_data['bnfid'])
                        meta_record = self._create_meta_record(book_data, generic_cover)
                        if meta_record:
                            val.append(meta_record)
                    if not free_text:
                        break

                except Exception as e:
                    self.logger.warning(f"BnF search error: {e}")
                    continue

            return val, bool(in_cache), next_start

        except Exception as e:
            self.logger.error(f"BnF search failed for query '{query}': {e}")
            return [], False, 0

    @staticmethod
    def _cql_words(text):
        """ Words of a search term as a CQL string, without characters CQL would read as syntax """
        text = re.sub(r'[\"\\()=<>/*?^]', ' ', text)
        return ' '.join(text.split())

    def _create_query_variations(self, bnfid=None, isbn=None, authors=None, title=None, free_text=False):
        """Create CQL query variations with increasing fuzziness"""
        queries = []
        # Only printed text, the catalogue also holds maps, music, films and serials
        book = ' and bib.doctype any "a"'

        if bnfid:
            queries.append(f'bib.persistentid all "{self.ARK % bnfid}"')
        elif isbn:
            # BnF stores isbn-10 hyphenated, but finds an isbn-13 without hyphens, so try the isbn-13
            forms = self._isbn_forms(isbn)
            forms.sort(key=len, reverse=True)
            for isbn_form in forms:
                queries.append(f'bib.isbn all "{isbn_form}"')
        else:
            # a series suffix like 'Harry Potter et la chambre des secrets (Harry Potter, #2)' is not part of the title
            if title:
                title = re.sub(r'\s*\([^)]*\)\s*$', '', title).strip() or title
            title = self._cql_words(title or '')
            authors = self._cql_words(authors or '')
            if title and authors:
                queries.append(f'bib.author all "{authors}" and bib.title all "{title}"{book}')
                # French joiner removal for fuzzy matching
                tokens = self._strip_french_joiners(title.split())
                if tokens and tokens != title.split():
                    queries.append(f'bib.author all "{authors}" and bib.title all "{" ".join(tokens)}"{book}')
            elif title and free_text:
                # title and author words in any order, the 'anywhere' index holds both
                queries.append(f'bib.title all "{title}"{book}')
                queries.append(f'bib.anywhere all "{title}"{book}')
            elif title:
                queries.append(f'bib.title all "{title}"{book}')
            elif authors:
                queries.append(f'bib.author all "{authors}"{book}')

        return queries

    def _execute_query(self, cql, start=1, limit=10):
        """ Query the BnF SRU server, return a list of UNIMARC records,
            whether they came from cache and the number of matching records """
        if not etree:
            self.logger.error('BnF query unavailable: lxml module missing')
            return [], False, 0
        headers = {
            'Accept': 'application/xml, text/xml',
            'Accept-Language': 'en-US,en;q=0.9,fr;q=0.8',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive'
        }

        # LL stores author names decomposed, eg 'é' as 'e' plus a combining acute
        cql = unicodedata.normalize('NFC', cql)
        params = {
            'version': '1.2',
            'operation': 'searchRetrieve',
            'recordSchema': 'unimarcXchange',
            'query': cql,
            'startRecord': start or 1,
            'maximumRecords': limit,
        }
        query_url = self.QUERYURL % urlencode(params)
        self.logger.debug(f'BnF Query URL: {query_url}')
        try:
            cache_location = DIRS.get_cachedir('XMLCache')
            hashfilename, myhash = get_hashed_filename(cache_location, query_url)
            # CACHE_AGE is in days, so get it to seconds
            expire_older_than = CONFIG.get_int('CACHE_AGE') * 24 * 60 * 60
            valid_cache = is_in_cache(expire_older_than, hashfilename, myhash)
            if valid_cache:
                lazylibrarian.CACHE_HIT += 1
                self.logger.debug(f"CacheHandler: Returning CACHED response {hashfilename}")
                source, ok = read_from_cache(hashfilename)
                if not ok:
                    return [], False, 0
                xml_data = etree.XML(source)
            else:
                lazylibrarian.CACHE_MISS += 1
                if BLOCKHANDLER.is_blocked('BNF'):
                    return [], False, 0

                content, ok = fetch_url(query_url, headers=headers, raw=True)
                if not ok:
                    self.logger.error(f'BnF query error: {content}')
                    if 'status 429' in str(content) or 'status 503' in str(content):
                        BLOCKHANDLER.block_provider_backoff('BNF', str(content))
                    return [], False, 0

                xml_data = etree.XML(content)
                diagnostic = xml_data.xpath('.//srw:diagnostics//*[local-name()="message"]/text()',
                                            namespaces=self.NS)
                if diagnostic:
                    # a query the server can't run, eg a word it reads as CQL syntax, don't cache it
                    self.logger.warning(f'BnF query error: {diagnostic[0]}')
                    return [], False, 0
                self.logger.debug(f"CacheHandler: Storing xml {hashfilename}")
                with open(syspath(hashfilename), "wb") as cachefile:
                    cachefile.write(content)

            records = xml_data.xpath('.//srw:record/srw:recordData/mxc:record', namespaces=self.NS)
            total = 0
            with contextlib.suppress(IndexError, ValueError):
                total = int(xml_data.xpath('./srw:numberOfRecords/text()', namespaces=self.NS)[0])
            self.logger.info(f'BnF found {len(records)} of {total} records')
            return records, valid_cache, total
        except Exception as e:
            self.logger.error(f'BnF query error: {e}')
            self.logger.error(f'{traceback.format_exc()}')
            return [], False, 0

    def _fields(self, record, tag):
        return record.xpath(f'./mxc:datafield[@tag="{tag}"]', namespaces=self.NS)

    def _subfields(self, field, code):
        """ The texts of the subfields with this code of a datafield, without non sorting markers """
        texts = []
        for elem in field.xpath(f'./mxc:subfield[@code="{code}"]', namespaces=self.NS):
            if elem.text:
                text = ' '.join(self.NON_SORTING.sub('', elem.text).split())
                if text:
                    texts.append(text)
        return texts

    def _subfield(self, field, code):
        texts = self._subfields(field, code)
        return texts[0] if texts else ''

    def _parse_record(self, record):
        """Parse a BnF UNIMARC record into book data"""
        book = {
            'bnfid': None,
            'title': None,
            'subtitle': None,
            'authors': [],
            'series': None,
            'series_index': None,
            'pubdate': None,
            'languages': [],
            'comments': None,
            'isbn': None,
            'isbns': [],
            'edition': None,
            'pages': 0,
            'subjects': [],
            'publisher_name': None,
            'publisher_location': None,
        }

        # Only keep monographs of text. Leader position 6 is the type of record ('a' text),
        # position 7 the bibliographic level ('s' a serial, eg the record of a whole comic series)
        leader = ''.join(record.xpath('./mxc:leader/text()', namespaces=self.NS))
        if len(leader) > 7 and (leader[6] not in ('a', 'b', ' ') or leader[7] == 's'):
            return None

        book['bnfid'] = self._record_ark(record)
        if not book['bnfid']:
            return None

        for field in self._fields(record, '200'):
            book['title'] = self._strip_isbd(self._subfield(field, 'a'))
            book['subtitle'] = self._strip_isbd(self._subfield(field, 'e')) or None
            # the title of a part, eg 'Le Seigneur des anneaux. 1, La communauté de l'anneau'
            part = self._strip_isbd(self._subfield(field, 'i'))
            if part and book['title']:
                book['title'] = f"{book['title']}. {part}"
            break
        if not book['title']:
            return None

        self._extract_publisher_info(record, book)
        self._extract_authors(record, book)
        self._extract_series(record, book)

        for tag in ('073', '010'):
            for field in self._fields(record, tag):
                for isbn in self._subfields(field, 'a'):
                    isbn = re.sub(r'[^0-9X]', '', isbn.upper())
                    if len(isbn) in (10, 13) and isbn not in book['isbns']:
                        book['isbn'] = book['isbn'] or isbn
                        book['isbns'].append(isbn)

        for field in self._fields(record, '215'):
            match = re.search(r'(\d+)\s*(p\b|pages)', self._subfield(field, 'a'))
            if match:
                book['pages'] = int(match.group(1))
                break

        self._extract_languages(record, book)

        abstracts = [text for field in self._fields(record, '330') for text in self._subfields(field, 'a')]
        if abstracts:
            book['comments'] = '<br>'.join(abstracts)

        # form/genre terms first, eg 'Romans', 'Bandes dessinées', then topics
        for tag in ('608', '606'):
            for field in self._fields(record, tag):
                subject = self._strip_isbd(self._subfield(field, 'a'))
                if subject and subject not in book['subjects']:
                    book['subjects'].append(subject)

        for field in self._fields(record, '205'):
            book['edition'] = self._strip_isbd(self._subfield(field, 'a')) or None
            break

        return book

    def _record_ark(self, record):
        """ The BnF ark name without 'cb', from the record id, eg ark:/12148/cb42777202b -> 42777202b """
        texts = [record.get('id') or '']
        texts += record.xpath('./mxc:controlfield[@tag="003"]/text()', namespaces=self.NS)
        for text in texts:
            match = re.search(r'ark:/12148/cb(\d+[0-9a-z])', text, flags=re.IGNORECASE)
            if match:
                return match.group(1).lower()
        return ''

    def _record_date(self, record):
        """ Year of publication from the coded data (100, positions 9-12), else from 210/214 """
        for field in self._fields(record, '100'):
            coded = self._subfield(field, 'a')
            if len(coded) >= 13 and coded[9:13].isdigit():
                return coded[9:13]
        return None

    @staticmethod
    def _strip_isbd(text):
        """Remove trailing punctuation the catalogue keeps, eg 'Harry Potter.'"""
        if text:
            text = re.sub(r'[\s/:;,=+]+$', '', text.strip())
            # Remove a trailing full stop, but not from an abbreviation or initial like 'J.K.' or 'éd.'
            if text.endswith('.') and not re.search(r'(\b\w{1,2}|\.\w+)\.$', text):
                text = text[:-1]
        return text

    def _person_name(self, field):
        """ 'Forename Surname' from a name field, $a surname, $b forename """
        surname = self._subfield(field, 'a').strip('[]')
        forename = self._subfield(field, 'b').strip('[]')
        return self._strip_isbd(f"{forename} {surname}".strip() if forename else surname)

    def _extract_authors(self, record, book):
        """ Writers from the name fields, with their role (UNIMARC relator code) in $4.
            Illustrators, translators and preface writers are others """
        writers, others = [], []
        for tag in self.NAME_TAGS:
            for field in self._fields(record, tag):
                name = self._person_name(field)
                if not name:
                    continue
                roles = self._subfields(field, '4') or ['']
                if any(role in self.AUTHOR_ROLES for role in roles):
                    writers.append(name)
                else:
                    others.append(name)
        if not writers and not others:
            # no person, eg a corporate author (710) or only a statement of responsibility (200$f)
            for field in self._fields(record, '710'):
                name = self._strip_isbd(self._subfield(field, 'a'))
                if name:
                    others.append(name)
        book['authors'] = self._uniq(writers or others)

    def _extract_publisher_info(self, record, book):
        """ Publisher and date from 214 (production and publication, current rules) or 210 (older records).
            214 with ind2 '0' is the publication, others are the printer or distributor """
        candidates = [field for field in self._fields(record, '214') if field.get('ind2') in ('0', ' ', None)]
        candidates += self._fields(record, '210')
        for field in candidates:
            name = self._strip_isbd(self._subfield(field, 'c')).strip('[]')
            if name:
                book['publisher_name'] = name
                book['publisher_location'] = self._strip_isbd(self._subfield(field, 'a')).strip('[]') or None
                match = re.search(r'(\d{4})', self._subfield(field, 'd'))
                if match:
                    book['pubdate'] = match.group(1)
                break
        if not book['pubdate']:
            book['pubdate'] = self._record_date(record)

    def _extract_series(self, record, book):
        """ Series from 461 (the set a book is part of, eg 'Harry Potter ; 2'), else from the series
            statement 225 when it is not a publisher's collection (410), eg 'J'ai lu'.
            A numbered series is preferred to an unnumbered one """
        candidates = []
        for field in self._fields(record, '461'):
            candidates.append((self._subfield(field, 't'), self._subfield(field, 'v')))
        if not candidates:
            collections = {self._strip_isbd(self._subfield(field, 't')).lower() for field in self._fields(record, '410')}
            for field in self._fields(record, '225'):
                name = self._subfield(field, 'a')
                if self._strip_isbd(name).lower() not in collections:
                    candidates.append((name, self._subfield(field, 'v')))
        series = []
        for name, volume in candidates:
            # a name the catalogue supplied, eg '[Harry Potter]', or a parallel title, eg 'Astérix = Asterix'
            name = self._strip_isbd(name.replace('[', '').replace(']', '').split(' = ')[0])
            name = self._clean_series(name, book['publisher_name'])
            if not name:
                continue
            series_index = self._series_index(volume)
            if series_index and float(series_index) > self.cfg_max_series_index:
                continue
            series.append((name, series_index))
        if not series:
            return
        numbered = [item for item in series if item[1]]
        book['series'], book['series_index'] = (numbered or series)[0]

    @staticmethod
    def _series_index(volume):
        """ The number of a book in its series, from eg '2', 'tome 3', 'année 2', 'vol. II' or '1,5' """
        if not volume:
            return None
        match = re.search(r'(\d+([,.]\d+)?)', volume)
        if match:
            return match.group(1).replace(',', '.')
        match = re.search(r'\b([IVXL]+)\b', volume)
        if match:
            values = {'I': 1, 'V': 5, 'X': 10, 'L': 50}
            roman = match.group(1)
            total = 0
            for i, char in enumerate(roman):
                value = values[char]
                if i + 1 < len(roman) and values[roman[i + 1]] > value:
                    total -= value
                else:
                    total += value
            return str(total) if total else None
        return None

    def _extract_languages(self, record, book):
        """ Languages of the text from the ISO 639-2 coded 101$a, as English names """
        for field in self._fields(record, '101'):
            for lang_code in self._subfields(field, 'a'):
                lang_code = lang_code.lower()
                isodata = None
                with contextlib.suppress(Exception):
                    if Lang:
                        isodata = Lang(lang_code)
                    elif iso_langs:
                        isodata = iso_langs.get(part2b=lang_code)
                if isodata and isodata.name:
                    if isodata.name not in book['languages']:
                        book['languages'].append(isodata.name)
                elif lang_code not in ('und', 'zxx', 'mul', 'xxx'):
                    self.logger.warning(f"Unknown language code from BnF: {lang_code}")

    def _create_meta_record(self, book_data, generic_cover):
        """Create MetaRecord from parsed book data"""
        if not book_data.get('title') or not book_data.get('authors'):
            return None

        title = book_data['title']
        if book_data.get('subtitle'):
            title = f"{title} : {book_data['subtitle']}"

        publisher_parts = []
        if book_data.get('publisher_location'):
            publisher_parts.append(book_data['publisher_location'])
        if book_data.get('publisher_name'):
            publisher_parts.append(book_data['publisher_name'])
        publisher = " ; ".join(publisher_parts)

        identifiers = {'bnf-id': book_data['bnfid']}
        if book_data.get('isbn'):
            identifiers['isbn'] = book_data['isbn']
            identifiers['isbns'] = book_data.get('isbns', [])

        try:
            seriesindex = float(book_data['series_index']) if book_data.get('series_index') else 0
        except ValueError:
            seriesindex = 0

        return {
            "id": f"{self.ID_PREFIX}{book_data['bnfid']}",
            "title": title,
            "authors": book_data['authors'],
            "url": self.BOOKURL % book_data['bnfid'],
            "source": {
                "id": self.__bnfid__,
                "description": self.__bnfname__,
                "link": "https://www.bnf.fr/",
            },
            # BnF has no cover service for the catalogue, covers are found later using the isbn
            "cover": generic_cover,
            "description": book_data.get('comments') or '',
            "series": book_data.get('series') or '',
            "series_index": seriesindex,
            "identifiers": identifiers,
            "publisher": publisher,
            "publishedDate": book_data.get('pubdate') or '',
            "languages": book_data.get('languages', []),
            "pageCount": book_data.get('pages') or 0,
            "tags": book_data.get('subjects', []),
        }

    def _clean_series(self, series, publisher_name):
        """Clean up series"""
        if not series or not re.search(r'\w', series):
            return None

        # Skip series starting with the publisher name, an imprint series
        if publisher_name:
            if publisher_name.lower() == series.lower():
                return None
            match = re.search(r'^(\w\w\w\w+)', publisher_name)
            if match and re.search(r'^\W*' + re.escape(match.group(1)), series, flags=re.IGNORECASE):
                return None

        for pattern in self.cfg_unwanted_series_names:
            with contextlib.suppress(re.error):
                if re.search(pattern, series, flags=re.IGNORECASE):
                    return None
        return series

    @staticmethod
    def _strip_french_joiners(wordlist):
        """Remove French joiners and articles from list of words"""
        return [word for word in wordlist if word.lower() not in (
            'le', 'la', 'les', 'un', 'une', 'des', 'de', 'du', 'et', 'ou', 'en', 'au', 'aux', 'à', 'a',
            "l'", "d'")]

    @staticmethod
    def _uniq(list_with_duplicates):
        """Remove duplicates from a list while preserving order"""
        unique_list = []
        for item in list_with_duplicates:
            if item not in unique_list:
                unique_list.append(item)
        return unique_list

    def get_author_books(self, authorid=None, authorname=None, bookstatus="Skipped",
                         audiostatus="Skipped", entrystatus='Active', refresh=False, reason='bnf.get_author_books'):
        if not CONFIG['BNF_API']:
            self.logger.warning('BnF API not enabled, check config')
            return
        if not etree or (not Lang and not iso_langs):
            self.logger.warning('Required modules missing, lxml and/or iso639')
            return

        db = database.DBConnection()
        auth_id = authorid
        entryreason = reason
        auth_name = authorname
        try:
            if authorid:
                res = db.match('SELECT AuthorName from authors WHERE Authorid=?', (authorid, ))
                if res:
                    auth_name = res['AuthorName']
            else:
                auth_name, auth_id = lazylibrarian.importer.get_preferred_author(authorname)

            self.logger.debug(f'[{auth_id}:{auth_name}] Now processing books with BnF API')
            db.action("UPDATE authors SET Status='Loading' WHERE AuthorID=?", (auth_id,))

            results = self._author_results(auth_name)
            if not results:
                self.logger.warning(f"No results from BnF for {auth_name}")
                return

            # results only hold this author's books, but find_results looks up the authorid by exact name
            for item in results:
                item['authorid'] = auth_id
                item['authorname'] = auth_name

            resultqueue = Queue()
            resultqueue.put(results)
            _ = add_author_books_to_db(resultqueue, bookstatus, audiostatus, entrystatus, entryreason,
                                       auth_id, None, self.get_bookdict_for_bookid, cache_hits=0)

        except Exception:
            self.logger.error(f'Unhandled exception in bnf_get_author_books: {traceback.format_exc()}')
        finally:
            db.action("UPDATE authors SET Status=? WHERE AuthorID=?", (entrystatus, auth_id,))
            db.close()

    def _author_results(self, auth_name):
        """ Search BnF for an author, keep only books they wrote. BnF also returns books where
            they illustrated, translated or prefaced """
        resultqueue = Queue()
        self.find_results(f"<ll>{auth_name}", resultqueue)
        results = resultqueue.get()
        wanted = unaccented(auth_name)
        return [item for item in results if fuzz.token_sort_ratio(
            unaccented(item['authorname']), wanted, processor=default_process) >= 90]

    def _bnf_language(self):
        """ Return the BnF language filter for IMP_PREFLANG, or empty string if the
            preferred languages are not exactly one language BnF can filter on """
        languages = set()
        for pref in get_list(CONFIG['IMP_PREFLANG']):
            pref = pref.lower()
            if pref == 'all':
                return ''
            for language, names in self.BNF_LANGUAGES.items():
                if pref in names:
                    languages.add(language)
                    break
            else:
                return ''  # eg 'Unknown', or a language we can't name for BnF
        return languages.pop() if len(languages) == 1 else ''

    @staticmethod
    def _isbn_forms(isbn):
        """ Return the isbn and its isbn-10 or isbn-13 equivalent if there is one """
        forms = [isbn]
        if len(isbn) == 13 and isbn.startswith('978'):
            total = sum((10 - i) * int(digit) for i, digit in enumerate(isbn[3:12]))
            check = (11 - total % 11) % 11
            forms.append(isbn[3:12] + ('X' if check == 10 else str(check)))
        elif len(isbn) == 10:
            core = '978' + isbn[:9]
            total = sum(int(digit) * (3 if i % 2 else 1) for i, digit in enumerate(core))
            forms.append(core + str((10 - total % 10) % 10))
        return forms

    def get_bookdict_for_bookid(self, bookid=None):
        results, in_cache, _ = self._search(f"bnf-id:{bookid}", start=1, limit=5)
        bookdict = None
        for bk in results:
            bookdict = self._book_dict(bk)
            if bookdict and bookdict['bookid'] == bookid:
                break
        return bookdict, in_cache

    def add_bookid_to_db(self, bookid=None, bookstatus=None, audiostatus=None, reason='bnf.add_bookid_to_db'):
        # Find details on a book from provider using bookid
        # Ensure author in database, add book to database using provided or default statuses and reason
        if not CONFIG['BNF_API']:
            self.logger.warning('BnF API not enabled, check config')
            return False
        if not etree or (not Lang and not iso_langs):
            self.logger.warning('Required modules missing, lxml and/or iso639')
            return False
        if not bookstatus:
            bookstatus = CONFIG['NEWBOOK_STATUS']
        if not audiostatus:
            audiostatus = CONFIG['NEWAUDIO_STATUS']

        bookdict, _ = self.get_bookdict_for_bookid(bookid)
        if not bookdict or bookdict['bookid'] != bookid:
            self.logger.debug(f'BookID {bookid} not found at BnF')
            return False

        authorname = bookdict.get('authorname')
        if authorname:
            auth_name, auth_id = lazylibrarian.importer.get_preferred_author(authorname)
            db = database.DBConnection()
            res = db.match('SELECT authorid from authors WHERE authorname=?', (auth_name,))
            if res:
                bookdict['authorid'] = res['authorid']
            else:
                authorname, authorid, _ = lazylibrarian.importer.add_author_name_to_db(author=auth_name,
                                                                                       refresh=False,
                                                                                       addbooks=False,
                                                                                       reason=f"BnF add {bookid}:{bookdict['bookname']}",
                                                                                       title=bookdict['bookname'])
                if authorname:
                    bookdict['authorname'] = authorname
                    bookdict['authorid'] = authorid
            db.close()
        # validate bookdict, reject if unwanted or incomplete
        bookdict, rejected = validate_bookdict(bookdict)
        if rejected:
            if reason.startswith("Series:") or 'bookname' not in bookdict or 'authorname' not in bookdict:
                self.logger.error(f"Rejected {bookid}:{rejected}")
                return False
            for reject in rejected:
                if reject[0] == 'name':
                    self.logger.error(f"Rejected {bookid}:{rejected}")
                    return False
        # show any non-fatal warnings
        warn_about_bookdict(bookdict)
        authorid = bookdict.get('authorid')

        if authorid:
            bookdict['status'] = bookstatus
            bookdict['audiostatus'] = audiostatus
            bookdict['reason'] = f"[{thread_name()}] {reason}"
            res = add_bookdict_to_db(bookdict)
            lazylibrarian.importer.update_totals(authorid)
            return res
        return False

    def find_results(self, searchterm=None, queue=None):
        # callers wait on the queue, so always put a result list on it
        if not CONFIG['BNF_API']:
            self.logger.warning('BnF API not enabled, check config')
            queue.put([])
            return False
        if not etree or (not Lang and not iso_langs):
            self.logger.warning('Required modules missing, lxml and/or iso639')
            queue.put([])
            return False
        try:
            resultlist = []
            resultcount = 0
            ignored = 0
            no_author_count = 0
            title = ''
            authorname = ''

            searchisbns = []
            if is_valid_isbn(searchterm):
                searchisbn = re.sub(r'[^0-9X]', '', searchterm.upper())
                searchisbns = self._isbn_forms(searchisbn)
                searchterm = f'isbn: {searchisbn}'

            if '<ll>' in searchterm:  # special token separates title from author
                title, authorname = searchterm.split('<ll>')

            # strip all ascii and non-ascii quotes/apostrophes
            searchterm = strip_quotes(searchterm)

            fullterm = searchterm.replace('<ll>', ' ')
            self.logger.debug(f'Now searching BnF with searchterm: {fullterm}')
            start = 1
            pages = 0
            next_page = True
            while next_page:
                results, in_cache, start = self._search(searchterm, start=start, limit=self.cfg_page_size)
                pages += 1
                self.logger.debug(f"Search page {pages} returned {len(results)}")
                for item in results:
                    book = self._book_dict(item)
                    if not book['authorname']:
                        self.logger.debug('Skipped a result without authorfield.')
                        no_author_count += 1
                        continue
                    if not book['bookname']:
                        self.logger.debug('Skipped a result without title.')
                        continue

                    valid_langs = get_list(CONFIG['IMP_PREFLANG'])
                    if "All" not in valid_langs:  # don't care about languages, accept all
                        booklangs = get_list(book['booklang']) or ['Unknown']
                        if not any(lang in valid_langs for lang in booklangs):
                            self.logger.debug(f"Skipped {book['bookname']} with language {booklangs}")
                            ignored += 1
                            continue

                    if authorname:
                        author_fuzz = fuzz.token_sort_ratio(book['authorname'], authorname, processor=default_process)
                    else:
                        author_fuzz = fuzz.token_sort_ratio(book['authorname'], fullterm, processor=default_process)

                    if title:
                        if title.endswith(')'):
                            title = title.rsplit('(', 1)[0]
                        book_fuzz = fuzz.token_set_ratio(book['bookname'].lower(), title, processor=default_process)
                        # lose a point for each extra word in the fuzzy matches so we get the closest match
                        words = len(get_list(book['bookname']))
                        words -= len(get_list(title))
                        book_fuzz -= abs(words)
                    else:
                        book_fuzz = fuzz.token_set_ratio(book['bookname'].lower(), fullterm, processor=default_process)
                    isbn_fuzz = 0
                    if searchisbns:
                        book_isbns = book['identifiers'].get('isbns', []) if book['identifiers'] else []
                        if set(searchisbns) & set(book_isbns + [book['bookisbn']]):
                            isbn_fuzz = 100
                    highest_fuzz = max((author_fuzz + book_fuzz) / 2, isbn_fuzz)

                    dic = {':': '.', '"': '', '\'': ''}
                    bookname = replace_all(book['bookname'], dic)
                    bookname = unaccented(bookname, only_ascii=False)

                    author_id = ''
                    if book['authorname']:
                        db = database.DBConnection()
                        match = db.match('SELECT AuthorID FROM authors WHERE AuthorName=?', (book['authorname'],))
                        if match:
                            author_id = match['AuthorID']
                        db.close()

                    resultlist.append({
                        'authorname': book['authorname'],
                        'authorid': author_id,
                        'bookid': book['bookid'],
                        'bookname': bookname,
                        'booksub': book['booksub'],
                        'bookisbn': book['bookisbn'],
                        'bookpub': book['bookpub'],
                        'bookdate': book['bookdate'],
                        'booklang': book['booklang'],
                        'booklink': book['booklink'],
                        'bookrate': float(book['bookrate']),
                        'bookrate_count': book['bookrate_count'],
                        'bookimg': book['bookimg'],
                        'bookpages': book['bookpages'],
                        'bookgenre': book['bookgenre'],
                        'bookdesc': book['bookdesc'],
                        'author_fuzz': author_fuzz,
                        'book_fuzz': book_fuzz,
                        'isbn_fuzz': isbn_fuzz,
                        'highest_fuzz': highest_fuzz,
                        'contributors': book['contributors'],
                        'series': book['series'],
                        'source': 'BNF'
                    })
                    resultcount += 1

                if not start:
                    next_page = False
                elif pages >= self.cfg_max_pages:
                    self.logger.debug(f"Stopping BnF search after {pages} pages")
                    next_page = False

            self.logger.debug(f"Returning {resultcount} {plural(resultcount, 'result')} for {searchterm}")
            self.logger.debug(f"Removed {ignored} unwanted language {plural(ignored, 'result')}")
            self.logger.debug(f"Removed {no_author_count} {plural(no_author_count, 'book')} with no author")
            queue.put(resultlist)
            return resultcount > 0

        except Exception:
            self.logger.error(f'Unhandled exception in BNF.find_results: {traceback.format_exc()}')
            queue.put([])
            return False

    @staticmethod
    def _book_dict(item):
        """ Return all the book info we need as a dictionary or default value if no key """
        mydict = {}
        for val, idx, default in [
            ('bookid', 'id', ''),
            ('authorname', 'authors', ''),
            ('bookname', 'title', ''),
            ('identifiers', 'identifiers', ''),
            ('booklang', 'languages', ''),
            ('bookpub', 'publisher', ''),
            ('booksub', 'subtitle', ''),
            ('bookdate', 'publishedDate', '0000'),
            ('bookrate', 'averageRating', 0),
            ('bookrate_count', 'ratingsCount', 0),
            ('bookpages', 'pageCount', 0),
            ('series_name', 'series', ''),
            ('series_index', 'series_index', ''),
            ('bookdesc', 'description', 'Not available'),
            ('booklink', 'url', ''),
            ('bookimg', 'cover', 'images/nocover.png'),
            ('bookgenre', 'tags', '')
        ]:
            try:
                mydict[val] = item[idx]
            except KeyError:
                mydict[val] = default

        # massage into a standard layout across all providers
        if mydict['bookname'] and ':' in mydict['bookname']:
            title, subtitle = mydict['bookname'].split(':', 1)
            mydict['bookname'] = title.strip()
            mydict['booksub'] = subtitle.strip()

        if not mydict['bookdate']:
            mydict['bookdate'] = '0000'
        if isinstance(mydict['booklang'], list):
            mydict['booklang'] = ','.join(mydict['booklang'])
        if isinstance(mydict['bookgenre'], list):
            if lazylibrarian.GRGENRES:
                genre_limit = lazylibrarian.GRGENRES.get('genreLimit', 3)
            else:
                genre_limit = 3
            mydict['bookgenre'] = ','.join(mydict['bookgenre'][:genre_limit])

        mydict['contributors'] = []
        authornames = mydict['authorname']
        if len(authornames) > 1:
            for authorname in authornames[1:]:
                authorname, _ = lazylibrarian.importer.get_preferred_author(authorname)
                mydict['contributors'].append(["", " ".join(authorname.split())])
        mydict['authorname'], _ = lazylibrarian.importer.get_preferred_author(authornames[0])

        mydict['bookisbn'] = ''
        if mydict['identifiers'] and 'isbn' in mydict['identifiers']:
            mydict['bookisbn'] = mydict['identifiers']['isbn']

        mydict['series'] = []
        if mydict['series_name']:
            # no series id from BnF, so use the bookid, which starts with 'BNF' like the series ids
            # the database merges by name. Unnumbered series are kept, see bn.py
            series_index = mydict['series_index'] or ''
            if isinstance(series_index, float) and series_index.is_integer():
                series_index = int(series_index)
            mydict['series'] = [(mydict['series_name'], mydict['bookid'], str(series_index) if series_index else '')]
        mydict['source'] = 'BNF'
        return mydict
