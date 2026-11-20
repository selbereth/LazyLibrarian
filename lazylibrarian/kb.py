# Koninklijke Bibliotheek (National Library of the Netherlands) metadata source
# Adapted from lazylibrarian/bn.py
# SPDX-License-Identifier: GPL-3.0-or-later

# The KB catalogue (GGC collection) through the public SRU interface, records in Dublin Core (dcx schema)
# documentation: https://www.kb.nl/en/research-find/for-researchers/datasets-and-apis
# example
# https://jsru.kb.nl/sru/sru?version=1.2&operation=searchRetrieve&x-collection=GGC&recordSchema=dcx
#     &query=dc.creator all "Tolkien" and dc.title all "hobbit"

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


class KB:
    def __init__(self):
        return

    __kbname__ = "Koninklijke Bibliotheek"
    __kbid__ = "kb"

    logger = logging.getLogger(__name__)
    searchinglogger = logging.getLogger('special.searching')
    active = True

    # Book ids are the KB record number (PPN) with this prefix, as a bare PPN looks like a GoodReads or DNB id
    ID_PREFIX = 'KB'
    # Publishers' imprint series and reading lists, not real book series
    cfg_unwanted_series_names = [
        r'^Boektoppers', r'^Grote Letter', r'Grote Letter Boeken$', r'^Prisma', r'-boeken$', r'^Zwarte Beertjes',
        r'^Ooievaar', r'^Salamander', r'^Rainbow', r'^Literaire Juweeltjes', r'^Bruna', r'^Marka',
        r'^Singel pockets', r'^Pockets', r'^Poema', r'^Ambo', r'^Meulenhoff', r'^De Boekerij', r'^Kluitman',
        r'^Dwarsligger', r'^Geschenk', r'^Boekenweek', r'^Leeslicht', r'^Zoeklicht', r'^Zomerlezen', r'^Lees!',
        r'^Bizon', r'^Libelle', r'bookazine', r'bibliotheek$', r'^Zelf ?lezen', r'^AVI', r'^Leesleeuw',
        # reading series for schools, by school year or reading level
        r'\bGroep \d', r'\bSchooljaar\b', r'\bSerie \d', r'\bAVI\b', r'samenleesboek', r'drie-turven-boek',
    ]
    # Imprint series run to hundreds of numbers, a book series rarely does
    cfg_max_series_index = 100
    # The subject vocabularies that hold genres, others are codes (NUR), target audiences (doctype)
    # or library classifications
    GENRE_TYPES = ('dcx:CBKgenre', 'dcx:CBKthema', 'dcx:UNESCO')
    # KB 'dc.language' filter values (ISO 639-2/B), keyed by what IMP_PREFLANG may hold for that language
    KB_LANGUAGES = {
        'dut': ['nl', 'nld', 'dut', 'dutch', 'flemish', 'nederlands'],
        'eng': ['en', 'eng', 'en-us', 'en-gb', 'english'],
        'ger': ['de', 'ger', 'deu', 'german'],
        'fre': ['fr', 'fre', 'fra', 'french'],
        'fry': ['fy', 'fry', 'frisian', 'western frisian'],
        'spa': ['es', 'spa', 'spanish'],
        'ita': ['it', 'ita', 'italian'],
    }
    # Roles (MARC relator codes) KB gives the writer of a book, most records give no role at all
    AUTHOR_ROLES = ('aut', '')
    # Records per page, the SRU server returns a whole author in one or two pages
    cfg_page_size = 250
    # Stop paging a search after this many pages
    cfg_max_pages = 10
    # Longest author name tried when splitting free text into title and author
    cfg_max_author_words = 3

    QUERYURL = 'https://jsru.kb.nl/sru/sru?%s'
    BOOKURL = 'https://webggc.oclc.org/cbs/DB=2.37/PPN?PPN=%s'
    NS = {'srw': 'http://www.loc.gov/zing/srw/',
          'srw_dc': 'info:srw/schema/1/dc-v1.1',
          'dc': 'http://purl.org/dc/elements/1.1/',
          'dcterms': 'http://purl.org/dc/terms/',
          'dcx': 'http://krait.kb.nl/coop/tel/handbook/telterms.html',
          'mods': 'http://www.loc.gov/mods',
          'xsi': 'http://www.w3.org/2001/XMLSchema-instance'}
    XSI_TYPE = '{http://www.w3.org/2001/XMLSchema-instance}type'
    XML_LANG = '{http://www.w3.org/XML/1998/namespace}lang'
    DCX_ROLE = '{http://krait.kb.nl/coop/tel/handbook/telterms.html}role'

    @classmethod
    def ppn(cls, bookid):
        """ The KB record number of a book id, 'KB341389684' -> '341389684' """
        bookid = str(bookid or '').strip()
        if bookid.upper().startswith(cls.ID_PREFIX):
            bookid = bookid[len(cls.ID_PREFIX):]
        return bookid.upper()

    def _search(self, query: str, generic_cover: str = "", start=0, limit=10) -> tuple[list, bool, int]:
        """ Return a list of meta records, whether the results came from cache,
            and the record position to fetch the next page from (0 if no more pages) """
        try:
            if not self.active:
                return [], False, 0

            val = []
            in_cache = 0
            next_start = 0

            kbid = None
            isbn = ''
            title = ''
            author = ''

            free_text = False
            if query.startswith('kb-id:'):
                kbid = self.ppn(query.replace('kb-id:', ''))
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
            queries = self._create_query_variations(kbid, isbn, author, title)
            # Filter on the server, KB holds many translations that would only be dropped later
            language = '' if kbid or isbn else self._kb_language()
            seen = set()
            for cql in queries:
                try:
                    if language:
                        cql = f'{cql} and dc.language={language}'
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
                        book_data = self._parse_dc_record(record)
                        if not book_data or book_data['kbid'] in seen:
                            continue
                        seen.add(book_data['kbid'])
                        meta_record = self._create_meta_record(book_data, generic_cover)
                        if meta_record:
                            val.append(meta_record)
                    if not free_text:
                        break

                except Exception as e:
                    self.logger.warning(f"KB search error: {e}")
                    continue

            return val, bool(in_cache), next_start

        except Exception as e:
            self.logger.error(f"KB search failed for query '{query}': {e}")
            return [], False, 0

    @staticmethod
    def _cql_words(text):
        """ Words of a search term as a CQL string, without characters CQL would read as syntax """
        text = re.sub(r'[\"\\()=<>/*?^]', ' ', text)
        return ' '.join(text.split())

    def _create_query_variations(self, kbid=None, isbn=None, authors=None, title=None):
        """Create CQL query variations with increasing fuzziness"""
        queries = []
        # Only books, the catalogue also holds articles, maps and music
        book = ' and dc.type=boek'

        if kbid:
            queries.append(f'dc.recordIdentifier={kbid}')
        elif isbn:
            # KB does not match isbn-10 against isbn-13, try both
            for isbn_form in self._isbn_forms(isbn):
                queries.append(f'dc.identifier={isbn_form}')
        else:
            # a series suffix like 'Morgen ben ik weer thuis (Lois, #2)' is not part of the title
            if title:
                title = re.sub(r'\s*\([^)]*\)\s*$', '', title).strip() or title
            title = self._cql_words(title or '')
            authors = self._cql_words(authors or '')
            if title and authors:
                queries.append(f'dc.creator all "{authors}" and dc.title all "{title}"{book}')
                # Dutch joiner removal for fuzzy matching
                dutch_tokens = self._strip_dutch_joiners(title.split())
                if dutch_tokens and dutch_tokens != title.split():
                    queries.append(f'dc.creator all "{authors}" and dc.title all "{" ".join(dutch_tokens)}"{book}')
            elif title:
                title_tokens = title.split()
                queries.append(f'dc.title all "{title}"{book}')
                # KB needs every title word in the title, so try each split of free text
                # like "Lois Vlugt" into title and a short author name
                for i in range(1, len(title_tokens)):
                    if len(title_tokens) - i <= self.cfg_max_author_words:
                        queries.append(f'dc.title all "{" ".join(title_tokens[:i])}" and '
                                       f'dc.creator all "{" ".join(title_tokens[i:])}"{book}')
                    if i <= self.cfg_max_author_words:
                        queries.append(f'dc.creator all "{" ".join(title_tokens[:i])}" and '
                                       f'dc.title all "{" ".join(title_tokens[i:])}"{book}')
                if len(title_tokens) <= self.cfg_max_author_words:
                    queries.append(f'dc.creator all "{title}"{book}')
            elif authors:
                queries.append(f'dc.creator all "{authors}"{book}')

        return queries

    def _execute_query(self, cql, start=1, limit=10):
        """ Query the KB SRU server, return a list of Dublin Core records,
            whether they came from cache and the number of matching records """
        if not etree:
            self.logger.error('KB query unavailable: lxml module missing')
            return [], False, 0
        headers = {
            'Accept': 'application/xml, text/xml',
            'Accept-Language': 'en-US,en;q=0.9,nl;q=0.8',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive'
        }

        # LL stores author names decomposed, eg 'ë' as 'e' plus a combining diaeresis
        cql = unicodedata.normalize('NFC', cql)
        params = {
            'version': '1.2',
            'operation': 'searchRetrieve',
            'x-collection': 'GGC',
            'recordSchema': 'dcx',
            'query': cql,
            'startRecord': start or 1,
            'maximumRecords': limit,
        }
        query_url = self.QUERYURL % urlencode(params)
        self.logger.debug(f'KB Query URL: {query_url}')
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
                if BLOCKHANDLER.is_blocked('KB'):
                    return [], False, 0

                content, ok = fetch_url(query_url, headers=headers, raw=True)
                if not ok:
                    self.logger.error(f'KB query error: {content}')
                    if 'status 429' in str(content) or 'status 503' in str(content):
                        BLOCKHANDLER.block_provider_backoff('KB', str(content))
                    return [], False, 0

                xml_data = etree.XML(content)
                diagnostic = xml_data.xpath('.//srw:diagnostics//*[local-name()="message"]/text()',
                                            namespaces=self.NS)
                if diagnostic:
                    # a query the server can't run, eg a word it reads as CQL syntax, don't cache it
                    self.logger.warning(f'KB query error: {diagnostic[0]}')
                    return [], False, 0
                self.logger.debug(f"CacheHandler: Storing xml {hashfilename}")
                with open(syspath(hashfilename), "wb") as cachefile:
                    cachefile.write(content)

            records = xml_data.xpath('.//srw:record/srw:recordData/srw_dc:dc', namespaces=self.NS)
            total = 0
            with contextlib.suppress(IndexError, ValueError):
                total = int(xml_data.xpath('./srw:numberOfRecords/text()', namespaces=self.NS)[0])
            self.logger.info(f'KB found {len(records)} of {total} records')
            return records, valid_cache, total
        except Exception as e:
            self.logger.error(f'KB query error: {e}')
            self.logger.error(f'{traceback.format_exc()}')
            return [], False, 0

    def _elements(self, record, name, xsi_type=None):
        """ The elements called name (eg 'dc:title') of a record, optionally only those with
            this xsi:type, or only those without any xsi:type if xsi_type is '' """
        found = []
        for elem in record.xpath(f'./{name}', namespaces=self.NS):
            elem_type = elem.get(self.XSI_TYPE)
            if xsi_type is None or (elem_type or '') == xsi_type:
                found.append(elem)
        return found

    def _texts(self, record, name, xsi_type=None):
        return [' '.join(elem.text.split()) for elem in self._elements(record, name, xsi_type)
                if elem.text and elem.text.strip()]

    def _parse_dc_record(self, record):
        """Parse a KB Dublin Core record into book data"""
        book = {
            'kbid': None,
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

        # Only keep books, the catalogue also holds articles, maps, journals and music.
        # E-books are books too, typed 'boek' plus 'online resource'
        types = [elem.text.strip().lower() for elem in self._elements(record, 'dc:type')
                 if elem.text and elem.get(self.XML_LANG) == 'nl']
        if 'boek' not in types:
            return None

        book['kbid'] = self._record_ppn(record)
        if not book['kbid']:
            return None

        self._extract_publisher_info(record, book)

        titles = self._texts(record, 'dc:title', 'dcx:maintitle') or self._texts(record, 'dc:title')
        if not titles:
            return None
        book['title'] = self._strip_isbd(titles[0])
        subtitles = self._texts(record, 'dc:title', 'dcx:subtitle')
        if subtitles:
            book['subtitle'] = self._strip_isbd(subtitles[0])

        self._extract_authors(record, book)
        self._extract_series(record, book)

        for isbn in self._texts(record, 'dc:identifier', 'dcterms:ISBN'):
            isbn = re.sub(r'[^0-9X]', '', isbn.split('(')[0].upper())
            if len(isbn) in (10, 13):
                book['isbn'] = book['isbn'] or isbn
                book['isbns'].append(isbn)

        for date in self._texts(record, 'dc:date'):
            match = re.search(r'(\d{4})', date)
            if match:
                book['pubdate'] = match.group(1)
                break

        for extent in self._texts(record, 'dcterms:extent'):
            match = re.match(r'^\[?(\d+)\]?\s*(p|pagina|blz|pages)\b', extent)
            if match:
                book['pages'] = int(match.group(1))
                break

        self._extract_languages(record, book)

        abstracts = self._texts(record, 'dcterms:abstract')
        if abstracts:
            book['comments'] = '<br>'.join(abstracts)

        for genre_type in self.GENRE_TYPES:
            for subject in self._texts(record, 'dc:subject', genre_type):
                # UNESCO terms come with a qualifier, eg 'Proza (romans/novellen)'
                subject = re.sub(r'\s*\(.*\)$', '', subject).strip()
                if subject and subject not in book['subjects']:
                    book['subjects'].append(subject)

        with contextlib.suppress(IndexError):
            # mods:edition holds the edition number then its text, eg '34#34e dr'
            book['edition'] = self._texts(record, 'mods:edition')[0].split('#')[-1]

        return book

    def _record_ppn(self, record):
        """ The KB record number (PPN), from the catalogue link, eg
            https://opc-kb.oclc.org/DB=1/PPN?PPN=341389684 or http://picarta.pica.nl/DB=2.4/PPN?PPN=37364454X """
        for text in self._texts(record, 'dcx:recordIdentifier') + self._texts(record, 'dc:identifier',
                                                                              'dcterms:URI'):
            match = re.search(r'PPN[=:]([0-9]+[0-9X])', text, flags=re.IGNORECASE)
            if match:
                return match.group(1).upper()
        return ''

    @staticmethod
    def _strip_isbd(text):
        """Remove trailing punctuation the catalogue keeps, eg 'Harry Potter en de geheime kamer /'"""
        if text:
            text = re.sub(r'[\s/:;,=+]+$', '', text.strip())
            # Remove a trailing full stop, but not from an abbreviation or initial like 'J.K.' or 'dl.'
            if text.endswith('.') and not re.search(r'(\b\w{1,2}|\.\w+)\.$', text):
                text = text[:-1]
        return text

    def _extract_authors(self, record, book):
        """ Writers from dc:creator. KB gives the role (MARC relator code) in dcx:role, often no role
            at all. Illustrators, translators and narrators are contributors, or creators with a role """
        writers, others = [], []
        for elem in self._elements(record, 'dc:creator'):
            if not elem.text or not elem.text.strip():
                continue
            # strip life dates, eg 'Vlugt, Simone van der (1966-)'
            name = re.sub(r'\s*\(\s*\d{3,4}\s*-\s*(\d{3,4})?\s*\)\s*$', '', ' '.join(elem.text.split()))
            name = self._strip_isbd(name)
            if (elem.get(self.DCX_ROLE) or '').lower() in self.AUTHOR_ROLES:
                writers.append(name)
            else:
                others.append(name)
        if not writers and not others:
            # some records only list the writer as contributor with role aut
            for elem in self._elements(record, 'dc:contributor'):
                if elem.text and (elem.get(self.DCX_ROLE) or '').lower() == 'aut':
                    writers.append(self._strip_isbd(' '.join(elem.text.split())))
        book['authors'] = self._uniq(writers or others)

    def _extract_publisher_info(self, record, book):
        """ Publisher from dc:publisher, 'Amsterdam : Boekerij' """
        for publisher in self._texts(record, 'dc:publisher'):
            location, _, name = publisher.rpartition(' : ')
            name = self._strip_isbd(name).strip('[]')
            location = self._strip_isbd(location).strip('[]')
            if name:
                book['publisher_name'] = name
                book['publisher_location'] = location or None
                break

    def _extract_series(self, record, book):
        """ Series from dcterms:isPartOf without a type (the typed ones name KB collections), eg 'Lois ; 2'
            or 'The Witcher = (De Hekser) ; boek II'. A numbered series is preferred to an unnumbered one """
        candidates = []
        for text in self._texts(record, 'dcterms:isPartOf', ''):
            name, _, volume = text.partition(' ; ')
            # a parallel name, eg 'The Witcher = (De Hekser)', or the author, eg 'De griezelbus / Paul van Loon'
            name = name.split(' = ')[0].split(' / ')[0]
            # a name the catalogue supplied, eg '[Harry Potter] ; III'
            name = self._strip_isbd(name.replace('[', '').replace(']', ''))
            # 'Harry Potter-reeks' is the Harry Potter series
            name = re.sub(r'[\s-]+(reeks|serie)$', '', name, flags=re.IGNORECASE)
            name = self._clean_series(name, book['publisher_name'])
            if not name:
                continue
            series_index = self._series_index(volume)
            if series_index and float(series_index) > self.cfg_max_series_index:
                continue
            candidates.append((name, series_index))
        if not candidates:
            return
        numbered = [item for item in candidates if item[1]]
        book['series'], book['series_index'] = (numbered or candidates)[0]

    @staticmethod
    def _series_index(volume):
        """ The number of a book in its series, from eg '2', 'dl. 3', 'boek II' or '1,5' """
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
        """ Languages from the ISO 639-2 coded dc:language, as English names """
        for lang_code in self._texts(record, 'dc:language', 'dcterms:ISO639-2'):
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
            elif lang_code not in ('und', 'zxx', 'mul'):
                self.logger.warning(f"Unknown language code from KB: {lang_code}")

    def _create_meta_record(self, book_data, generic_cover):
        """Create MetaRecord from parsed book data"""
        if not book_data.get('title') or not book_data.get('authors'):
            return None

        title = book_data['title']
        if book_data.get('subtitle'):
            title = f"{title} : {book_data['subtitle']}"

        # Clean author names, KB gives 'Surname, Forename', eg 'Vlugt, Simone van der'
        authors = [re.sub(r"^([^,]+), (.+)$", r"\2 \1", author) for author in book_data['authors']]

        publisher_parts = []
        if book_data.get('publisher_location'):
            publisher_parts.append(book_data['publisher_location'])
        if book_data.get('publisher_name'):
            publisher_parts.append(book_data['publisher_name'])
        publisher = " ; ".join(publisher_parts)

        identifiers = {'kb-id': book_data['kbid']}
        if book_data.get('isbn'):
            identifiers['isbn'] = book_data['isbn']
            identifiers['isbns'] = book_data.get('isbns', [])

        try:
            seriesindex = float(book_data['series_index']) if book_data.get('series_index') else 0
        except ValueError:
            seriesindex = 0

        return {
            "id": f"{self.ID_PREFIX}{book_data['kbid']}",
            "title": title,
            "authors": authors,
            "url": self.BOOKURL % book_data['kbid'],
            "source": {
                "id": self.__kbid__,
                "description": self.__kbname__,
                "link": "https://www.kb.nl/",
            },
            # KB has no cover service, covers are found later using the isbn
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
    def _strip_dutch_joiners(wordlist):
        """Remove Dutch joiners and articles from list of words"""
        return [word for word in wordlist if word.lower() not in (
            'de', 'het', 'een', 'en', 'of', 'van', 'in', 'op', 'te', 'met', 'voor', 'aan', 'om')]

    @staticmethod
    def _uniq(list_with_duplicates):
        """Remove duplicates from a list while preserving order"""
        unique_list = []
        for item in list_with_duplicates:
            if item not in unique_list:
                unique_list.append(item)
        return unique_list

    def get_author_books(self, authorid=None, authorname=None, bookstatus="Skipped",
                         audiostatus="Skipped", entrystatus='Active', refresh=False, reason='kb.get_author_books'):
        if not CONFIG['KB_API']:
            self.logger.warning('KB API not enabled, check config')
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

            self.logger.debug(f'[{auth_id}:{auth_name}] Now processing books with KB API')
            db.action("UPDATE authors SET Status='Loading' WHERE AuthorID=?", (auth_id,))

            results = self._author_results(auth_name)
            if not results:
                self.logger.warning(f"No results from KB for {auth_name}")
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
            self.logger.error(f'Unhandled exception in kb_get_author_books: {traceback.format_exc()}')
        finally:
            db.action("UPDATE authors SET Status=? WHERE AuthorID=?", (entrystatus, auth_id,))
            db.close()

    def _author_results(self, auth_name):
        """ Search KB for an author, keep only books they wrote. KB also returns books where
            they illustrated, translated or are the subject """
        resultqueue = Queue()
        self.find_results(f"<ll>{auth_name}", resultqueue)
        results = resultqueue.get()
        wanted = unaccented(auth_name)
        return [item for item in results if fuzz.token_sort_ratio(
            unaccented(item['authorname']), wanted, processor=default_process) >= 90]

    def _kb_language(self):
        """ Return the KB language filter for IMP_PREFLANG, or empty string if the
            preferred languages are not exactly one language KB can filter on """
        languages = set()
        for pref in get_list(CONFIG['IMP_PREFLANG']):
            pref = pref.lower()
            if pref == 'all':
                return ''
            for language, names in self.KB_LANGUAGES.items():
                if pref in names:
                    languages.add(language)
                    break
            else:
                return ''  # eg 'Unknown', or a language we can't name for KB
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
        results, in_cache, _ = self._search(f"kb-id:{bookid}", start=1, limit=5)
        bookdict = None
        for bk in results:
            bookdict = self._book_dict(bk)
            if bookdict and bookdict['bookid'] == bookid:
                break
        return bookdict, in_cache

    def add_bookid_to_db(self, bookid=None, bookstatus=None, audiostatus=None, reason='kb.add_bookid_to_db'):
        # Find details on a book from provider using bookid
        # Ensure author in database, add book to database using provided or default statuses and reason
        if not CONFIG['KB_API']:
            self.logger.warning('KB API not enabled, check config')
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
            self.logger.debug(f'BookID {bookid} not found at KB')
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
                                                                                       reason=f"KB add {bookid}:{bookdict['bookname']}",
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
        if not CONFIG['KB_API']:
            self.logger.warning('KB API not enabled, check config')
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
                # KB stores isbns without hyphens or spaces
                searchisbn = re.sub(r'[^0-9X]', '', searchterm.upper())
                searchisbns = self._isbn_forms(searchisbn)
                searchterm = f'isbn: {searchisbn}'

            if '<ll>' in searchterm:  # special token separates title from author
                title, authorname = searchterm.split('<ll>')

            # strip all ascii and non-ascii quotes/apostrophes
            searchterm = strip_quotes(searchterm)

            fullterm = searchterm.replace('<ll>', ' ')
            self.logger.debug(f'Now searching KB with searchterm: {fullterm}')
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
                        'source': 'KB'
                    })
                    resultcount += 1

                if not start:
                    next_page = False
                elif pages >= self.cfg_max_pages:
                    self.logger.debug(f"Stopping KB search after {pages} pages")
                    next_page = False

            self.logger.debug(f"Returning {resultcount} {plural(resultcount, 'result')} for {searchterm}")
            self.logger.debug(f"Removed {ignored} unwanted language {plural(ignored, 'result')}")
            self.logger.debug(f"Removed {no_author_count} {plural(no_author_count, 'book')} with no author")
            queue.put(resultlist)
            return resultcount > 0

        except Exception:
            self.logger.error(f'Unhandled exception in KB.find_results: {traceback.format_exc()}')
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
            # no series id from KB, so use the bookid, which starts with 'KB' like the series ids
            # the database merges by name. Unnumbered series are kept, see bn.py
            series_index = mydict['series_index'] or ''
            if isinstance(series_index, float) and series_index.is_integer():
                series_index = int(series_index)
            mydict['series'] = [(mydict['series_name'], mydict['bookid'], str(series_index) if series_index else '')]
        mydict['source'] = 'KB'
        return mydict
