# Biblioteca Nacional de España (National Library of Spain) metadata source
# Adapted from lazylibrarian/kb.py
# SPDX-License-Identifier: GPL-3.0-or-later

# The BNE catalogue (Alma) through the public SRU interface, records in MARC21 (marcxml schema)
# documentation: https://www.bne.es/en/profiles/librarians/record-supply/descarga-sru
# indexes: https://catalogo.bne.es/view/sru/34BNE_INST?version=1.2&operation=explain
# example
# https://catalogo.bne.es/view/sru/34BNE_INST?version=1.2&operation=searchRetrieve&recordSchema=marcxml
#     &query=alma.creator all "Pérez-Reverte" and alma.title all "capitán alatriste"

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


class BNE:
    def __init__(self):
        return

    __bnename__ = "Biblioteca Nacional de España"
    __bneid__ = "bne"

    logger = logging.getLogger(__name__)
    searchinglogger = logging.getLogger('special.searching')
    active = True

    # Book ids are the Alma record number (MMS id) with this prefix, as a bare MMS id looks like a GoodReads id
    ID_PREFIX = 'BNE'
    # Publishers' imprint series and collections, not real book series
    cfg_unwanted_series_names = [
        r'^Colecci[oó]n\b', r'^Biblioteca\b', r'^Bibliotheca\b', r'^Serie\b', r'\bdigital$', r'^Narrativa\b',
        r'^Novela\b', r'^Best ?sellers?\b', r'^Bolsillo\b', r'^Debolsillo', r'^Booket', r'^Austral\b',
        r'^Punto de lectura', r'^Letras\b', r'^Áncora y Delfín', r'^Ancora y Delfin', r'^Contemporánea',
        r'^Compactos', r'^Andanzas', r'^Tiempo de memoria', r'^Autores españoles', r'^Clásicos\b',
        r'^Literatura\b', r'^Grandes\b', r'^Obras\b', r'^Lecturas\b', r'^El barco de vapor', r'^Gran angular',
        r'^Alfaguara\b', r'^Destino\b', r'^Planeta\b', r'^Tusquets', r'^Anagrama', r'^Seix Barral',
    ]
    # Imprint series run to hundreds of numbers, a book series rarely does
    cfg_max_series_index = 100
    # The genre/form thesaurus of the BNE, other 655 vocabularies are rarely used
    GENRE_VOCABULARIES = ('tgfbne',)
    # BNE 'alma.language' filter values (MARC language codes), keyed by what IMP_PREFLANG may hold for that language
    BNE_LANGUAGES = {
        'spa': ['es', 'spa', 'spanish', 'castilian', 'español', 'castellano'],
        'cat': ['ca', 'cat', 'catalan', 'català'],
        'glg': ['gl', 'glg', 'galician', 'galego'],
        'baq': ['eu', 'baq', 'eus', 'basque', 'euskara'],
        'eng': ['en', 'eng', 'en-us', 'en-gb', 'english'],
        'fre': ['fr', 'fre', 'fra', 'french'],
        'ger': ['de', 'ger', 'deu', 'german'],
        'ita': ['it', 'ita', 'italian'],
        'por': ['pt', 'por', 'portuguese'],
    }
    # Relator codes ($4) or terms ($e) BNE gives the writer of a book, most older records give no role at all
    AUTHOR_RELATORS = ('aut', 'autor', 'autora', 'guionista', '')
    # Records per page, the most the SRU server returns
    cfg_page_size = 50
    # Stop paging a search after this many pages
    cfg_max_pages = 20
    # Longest author name tried when splitting free text into title and author
    cfg_max_author_words = 3

    QUERYURL = 'https://catalogo.bne.es/view/sru/34BNE_INST?%s'
    BOOKURL = 'https://catalogo.bne.es/discovery/fulldisplay?docid=alma%s&context=L&vid=34BNE_INST:CATALOGO'
    NS = {'srw': 'http://www.loc.gov/zing/srw/',
          'marc21': 'http://www.loc.gov/MARC21/slim'}

    @classmethod
    def mms_id(cls, bookid):
        """ The BNE record number of a book id, 'BNE991005991939708606' -> '991005991939708606' """
        bookid = str(bookid or '').strip()
        if bookid.upper().startswith(cls.ID_PREFIX):
            bookid = bookid[len(cls.ID_PREFIX):]
        return bookid

    def _search(self, query: str, generic_cover: str = "", start=0, limit=10) -> tuple[list, bool, int]:
        """ Return a list of meta records, whether the results came from cache,
            and the record position to fetch the next page from (0 if no more pages) """
        try:
            if not self.active:
                return [], False, 0

            val = []
            in_cache = 0
            next_start = 0

            bneid = None
            isbn = ''
            title = ''
            author = ''

            free_text = False
            if query.startswith('bne-id:'):
                bneid = self.mms_id(query.replace('bne-id:', ''))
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
            queries = self._create_query_variations(bneid, isbn, author, title)
            # Filter on the server, BNE holds many translations that would only be dropped later
            language = '' if bneid or isbn else self._bne_language()
            seen = set()
            for cql in queries:
                try:
                    if language:
                        cql = f'{cql} and alma.language={language}'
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
                        book_data = self._parse_marc21_record(record)
                        if not book_data or book_data['bneid'] in seen:
                            continue
                        seen.add(book_data['bneid'])
                        meta_record = self._create_meta_record(book_data, generic_cover)
                        if meta_record:
                            val.append(meta_record)
                    if not free_text:
                        break

                except Exception as e:
                    self.logger.warning(f"BNE search error: {e}")
                    continue

            return val, bool(in_cache), next_start

        except Exception as e:
            self.logger.error(f"BNE search failed for query '{query}': {e}")
            return [], False, 0

    @staticmethod
    def _cql_words(text):
        """ Words of a search term as a CQL string, without characters CQL would read as syntax """
        text = re.sub(r'[\"\\()=<>/*?^]', ' ', text)
        return ' '.join(text.split())

    def _create_query_variations(self, bneid=None, isbn=None, authors=None, title=None):
        """Create CQL query variations with increasing fuzziness"""
        queries = []
        # Only books, the catalogue also holds films, music, maps and journals
        book = ' and alma.mms_material_type=BK'

        if bneid:
            queries.append(f'alma.mms_id={bneid}')
        elif isbn:
            # the isbn index matches isbn-10 against isbn-13
            queries.append(f'alma.isbn={isbn}')
        else:
            # a series suffix like 'El capitán Alatriste (Las aventuras del capitán Alatriste, #1)'
            # is not part of the title
            if title:
                title = re.sub(r'\s*\([^)]*\)\s*$', '', title).strip() or title
            title = self._cql_words(title or '')
            authors = self._cql_words(authors or '')
            if title and authors:
                queries.append(f'alma.creator all "{authors}" and alma.title all "{title}"{book}')
                # Spanish joiner removal for fuzzy matching
                spanish_tokens = self._strip_spanish_joiners(title.split())
                if spanish_tokens and spanish_tokens != title.split():
                    queries.append(f'alma.creator all "{authors}" and '
                                   f'alma.title all "{" ".join(spanish_tokens)}"{book}')
            elif title:
                title_tokens = title.split()
                queries.append(f'alma.title all "{title}"{book}')
                # BNE needs every title word in the title, so try each split of free text
                # like "Alatriste Perez-Reverte" into title and a short author name
                for i in range(1, len(title_tokens)):
                    if len(title_tokens) - i <= self.cfg_max_author_words:
                        queries.append(f'alma.title all "{" ".join(title_tokens[:i])}" and '
                                       f'alma.creator all "{" ".join(title_tokens[i:])}"{book}')
                    if i <= self.cfg_max_author_words:
                        queries.append(f'alma.creator all "{" ".join(title_tokens[:i])}" and '
                                       f'alma.title all "{" ".join(title_tokens[i:])}"{book}')
                if len(title_tokens) <= self.cfg_max_author_words:
                    queries.append(f'alma.creator all "{title}"{book}')
            elif authors:
                queries.append(f'alma.creator all "{authors}"{book}')

        return queries

    def _execute_query(self, cql, start=1, limit=10):
        """ Query the BNE SRU server, return a list of MARC21 records,
            whether they came from cache and the number of matching records """
        if not etree:
            self.logger.error('BNE query unavailable: lxml module missing')
            return [], False, 0
        headers = {
            'Accept': 'application/xml, text/xml',
            'Accept-Language': 'en-US,en;q=0.9,es;q=0.8',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive'
        }

        # LL stores author names decomposed, eg 'é' as 'e' plus a combining acute accent
        cql = unicodedata.normalize('NFC', cql)
        params = {
            'version': '1.2',
            'operation': 'searchRetrieve',
            'recordSchema': 'marcxml',
            'query': cql,
            'startRecord': start or 1,
            'maximumRecords': min(limit, self.cfg_page_size),
        }
        query_url = self.QUERYURL % urlencode(params)
        self.logger.debug(f'BNE Query URL: {query_url}')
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
                if BLOCKHANDLER.is_blocked('BNE'):
                    return [], False, 0

                content, ok = fetch_url(query_url, headers=headers, raw=True)
                if not ok:
                    self.logger.error(f'BNE query error: {content}')
                    if 'status 429' in str(content) or 'status 503' in str(content):
                        BLOCKHANDLER.block_provider_backoff('BNE', str(content))
                    return [], False, 0

                xml_data = etree.XML(content)
                diagnostic = xml_data.xpath('.//srw:diagnostics//*[local-name()="message"]/text()',
                                            namespaces=self.NS)
                if diagnostic:
                    # a query the server can't run, eg a word it reads as CQL syntax, don't cache it
                    self.logger.warning(f'BNE query error: {diagnostic[0]}')
                    return [], False, 0
                self.logger.debug(f"CacheHandler: Storing xml {hashfilename}")
                with open(syspath(hashfilename), "wb") as cachefile:
                    cachefile.write(content)

            records = xml_data.xpath('.//srw:record/srw:recordData/marc21:record', namespaces=self.NS)
            total = 0
            with contextlib.suppress(IndexError, ValueError):
                total = int(xml_data.xpath('./srw:numberOfRecords/text()', namespaces=self.NS)[0])
            self.logger.info(f'BNE found {len(records)} of {total} records')
            return records, valid_cache, total
        except Exception as e:
            self.logger.error(f'BNE query error: {e}')
            self.logger.error(f'{traceback.format_exc()}')
            return [], False, 0

    def _controlfield(self, record, tag):
        with contextlib.suppress(IndexError):
            return record.xpath(f'./marc21:controlfield[@tag="{tag}"]/text()', namespaces=self.NS)[0]
        return ''

    def _datafields(self, record, tag, ind2=None):
        """ The datafields of a record with this tag, optionally only those with this second indicator """
        fields = record.xpath(f'./marc21:datafield[@tag="{tag}"]', namespaces=self.NS)
        if ind2 is not None:
            fields = [field for field in fields if field.get('ind2') == ind2]
        return fields

    def _subfields(self, field, code):
        """ The texts of the subfields with this code of a datafield """
        return [' '.join(sub.text.split()) for sub in field.xpath(f'./marc21:subfield[@code="{code}"]',
                                                                  namespaces=self.NS)
                if sub.text and sub.text.strip()]

    def _subfield(self, field, code):
        found = self._subfields(field, code)
        return found[0] if found else ''

    def _parse_marc21_record(self, record):
        """Parse a BNE MARC21 record into book data"""
        book = {
            'bneid': None,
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

        # Only keep books: language material (a, or t for a manuscript), published as a monograph.
        # The catalogue also holds films, music, maps and journals
        leader = ''
        with contextlib.suppress(IndexError):
            leader = record.xpath('./marc21:leader/text()', namespaces=self.NS)[0]
        if len(leader) < 8 or leader[6] not in 'at' or leader[7] != 'm':
            return None

        book['bneid'] = self._controlfield(record, '001').strip()
        if not book['bneid']:
            return None

        self._extract_publisher_info(record, book)

        title_fields = self._datafields(record, '245')
        if not title_fields:
            return None
        title_field = title_fields[0]
        # title and the number and name of a part, eg 'Obras completas. 2, Novelas'
        title = ' '.join(self._subfields(title_field, 'a') + self._subfields(title_field, 'n') +
                         self._subfields(title_field, 'p'))
        book['title'] = self._strip_isbd(title)
        if not book['title']:
            return None
        subtitle = self._subfield(title_field, 'b')
        if subtitle:
            book['subtitle'] = self._strip_isbd(subtitle)

        self._extract_authors(record, book)
        self._extract_series(record, book)

        for field in self._datafields(record, '020'):
            for isbn in self._subfields(field, 'a'):
                # eg '84-204-6942-4 (rúst.)'
                isbn = re.sub(r'[^0-9X]', '', isbn.split('(')[0].upper())
                if len(isbn) in (10, 13) and isbn not in book['isbns']:
                    book['isbn'] = book['isbn'] or isbn
                    book['isbns'].append(isbn)

        dates = [self._subfield(field, 'c') for field in self._datafields(record, '264', '1')]
        dates += [self._subfield(field, 'c') for field in self._datafields(record, '260')]
        dates.append(self._controlfield(record, '008')[7:11])
        for date in dates:
            match = re.search(r'(\d{4})', date or '')
            if match:
                book['pubdate'] = match.group(1)
                break

        for field in self._datafields(record, '300'):
            extent = self._subfield(field, 'a')
            # eg '319 p.', '217, [6] p.', '375 páginas', '105, [4] h.'
            match = re.match(r'^\[?(\d+)\]?.*?\b(p|pág|págs|página|páginas|h|hojas)\b', extent)
            if match:
                book['pages'] = int(match.group(1))
                break

        self._extract_languages(record, book)

        abstracts = []
        for field in self._datafields(record, '520'):
            abstracts.extend(self._subfields(field, 'a'))
        if abstracts:
            book['comments'] = '<br>'.join(abstracts)

        for field in self._datafields(record, '655'):
            if self._subfield(field, '2') not in self.GENRE_VOCABULARIES:
                continue
            subject = self._strip_isbd(self._subfield(field, 'a'))
            if subject and subject not in book['subjects']:
                book['subjects'].append(subject)

        for field in self._datafields(record, '250'):
            book['edition'] = self._strip_isbd(self._subfield(field, 'a')) or None
            break

        return book

    @staticmethod
    def _strip_isbd(text):
        """Remove trailing punctuation the catalogue keeps, eg 'El capitán Alatriste /'"""
        if text:
            text = re.sub(r'[\s/:;,=+]+$', '', text.strip())
            # Remove a trailing full stop, but not from an abbreviation or initial like 'J.R.R.' or 'ed.'
            if text.endswith('.') and not re.search(r'(\b\w{1,2}|\.\w+)\.$', text):
                text = text[:-1]
        return text

    def _person(self, field):
        """ The name of a 100/700 datafield, 'Pérez-Reverte, Arturo', or '' """
        name = self._strip_isbd(self._subfield(field, 'a'))
        # 'Pérez-Reverte, Arturo,' keeps its comma when a date follows
        return name.rstrip(',').strip()

    def _roles(self, field):
        return [role.lower().strip(' .,') for role in self._subfields(field, '4') + self._subfields(field, 'e')]

    def _extract_authors(self, record, book):
        """ Writers from the 100 main entry and 700 added entries with an author role.
            700 entries for a work (with a $t title), eg the novel a film is based on, are not writers """
        writers = []
        for field in self._datafields(record, '100'):
            name = self._person(field)
            roles = self._roles(field)
            if name and (not roles or any(role in self.AUTHOR_RELATORS for role in roles)):
                writers.append(name)
        for field in self._datafields(record, '700'):
            if self._subfield(field, 't') or self._subfield(field, 'i'):
                continue
            name = self._person(field)
            roles = self._roles(field)
            if name and roles and any(role in self.AUTHOR_RELATORS for role in roles if role):
                writers.append(name)
        if not writers:
            # eg a book with an illustrator or translator as main entry
            for field in self._datafields(record, '100') + self._datafields(record, '110'):
                name = self._person(field)
                if name:
                    writers.append(name)
        book['authors'] = self._uniq(writers)

    def _extract_publisher_info(self, record, book):
        """ Publisher from the 264 publication statement, or the older 260 """
        for field in self._datafields(record, '264', '1') + self._datafields(record, '260'):
            name = self._strip_isbd(self._subfield(field, 'b')).strip('[]')
            location = self._strip_isbd(self._subfield(field, 'a')).strip('[]')
            # eg 'Barcelona (España)'
            location = re.sub(r'\s*\([^)]*\)$', '', location)
            if name and 'no identificado' not in name:
                book['publisher_name'] = name
                book['publisher_location'] = location if location and 'no identificado' not in location else None
                break

    def _extract_series(self, record, book):
        """ Series from the 490 series statement and the 800/830 series added entries, eg
            490 'Las aventuras del capitán Alatriste ; v. 5' or 800 $t 'Las aventuras del capitán Alatriste
            (Debolsillo)'. A numbered series is preferred to an unnumbered one """
        candidates = []
        statements = [(self._subfield(field, 'a'), self._subfield(field, 'v'))
                      for field in self._datafields(record, '490')]
        statements += [(self._subfield(field, 't'), self._subfield(field, 'v'))
                       for field in self._datafields(record, '800')]
        statements += [(self._subfield(field, 'a'), self._subfield(field, 'v'))
                       for field in self._datafields(record, '830')]
        for name, volume in statements:
            # the number can be in the name, eg 'Las aventuras del capitán Alatriste ; 5'
            if ' ; ' in name and not volume:
                name, _, volume = name.partition(' ; ')
            # a qualifier for the publisher, eg 'Las aventuras del capitán Alatriste (Debolsillo)'
            name = re.sub(r'\s*\([^)]*\)\s*$', '', name)
            # a parallel name or the author, eg 'Saga Millennium = Millennium' or 'Alatriste / Pérez-Reverte'
            name = name.split(' = ')[0].split(' / ')[0]
            # a name the catalogue supplied, eg '[Biblioteca Arturo Pérez-Reverte]'
            name = self._strip_isbd(name.replace('[', '').replace(']', ''))
            # 'Saga Crepúsculo' is the Crepúsculo series
            name = re.sub(r'^(saga|serie|trilog[ií]a)\s+', '', name, flags=re.IGNORECASE)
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
        """ The number of a book in its series, from eg '5', 'v. 5', 'vol. 3', 'libro II' or '1,5' """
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
        """ Languages from the MARC language codes in 041 $a, or 008 if there is no 041, as English names """
        codes = []
        for field in self._datafields(record, '041'):
            codes.extend(self._subfields(field, 'a'))
        if not codes:
            codes.append(self._controlfield(record, '008')[35:38])
        for lang_code in codes:
            lang_code = lang_code.lower().strip()
            if not re.match(r'^[a-z]{3}$', lang_code):
                continue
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
                self.logger.warning(f"Unknown language code from BNE: {lang_code}")

    def _create_meta_record(self, book_data, generic_cover):
        """Create MetaRecord from parsed book data"""
        if not book_data.get('title') or not book_data.get('authors'):
            return None

        title = book_data['title']
        if book_data.get('subtitle'):
            title = f"{title} : {book_data['subtitle']}"

        # Clean author names, BNE gives 'Surname, Forename', eg 'Pérez-Reverte, Arturo'
        authors = [re.sub(r"^([^,]+), (.+)$", r"\2 \1", author) for author in book_data['authors']]

        publisher_parts = []
        if book_data.get('publisher_location'):
            publisher_parts.append(book_data['publisher_location'])
        if book_data.get('publisher_name'):
            publisher_parts.append(book_data['publisher_name'])
        publisher = " ; ".join(publisher_parts)

        identifiers = {'bne-id': book_data['bneid']}
        if book_data.get('isbn'):
            identifiers['isbn'] = book_data['isbn']
            identifiers['isbns'] = book_data.get('isbns', [])

        try:
            seriesindex = float(book_data['series_index']) if book_data.get('series_index') else 0
        except ValueError:
            seriesindex = 0

        return {
            "id": f"{self.ID_PREFIX}{book_data['bneid']}",
            "title": title,
            "authors": authors,
            "url": self.BOOKURL % book_data['bneid'],
            "source": {
                "id": self.__bneid__,
                "description": self.__bnename__,
                "link": "https://www.bne.es/",
            },
            # BNE has no cover service, covers are found later using the isbn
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
    def _strip_spanish_joiners(wordlist):
        """Remove Spanish joiners and articles from list of words"""
        return [word for word in wordlist if word.lower() not in (
            'el', 'la', 'los', 'las', 'un', 'una', 'unos', 'unas', 'y', 'e', 'o', 'u', 'de', 'del', 'al',
            'a', 'en', 'con', 'por', 'para', 'sin')]

    @staticmethod
    def _uniq(list_with_duplicates):
        """Remove duplicates from a list while preserving order"""
        unique_list = []
        for item in list_with_duplicates:
            if item not in unique_list:
                unique_list.append(item)
        return unique_list

    def get_author_books(self, authorid=None, authorname=None, bookstatus="Skipped",
                         audiostatus="Skipped", entrystatus='Active', refresh=False, reason='bne.get_author_books'):
        if not CONFIG['BNE_API']:
            self.logger.warning('BNE API not enabled, check config')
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

            self.logger.debug(f'[{auth_id}:{auth_name}] Now processing books with BNE API')
            db.action("UPDATE authors SET Status='Loading' WHERE AuthorID=?", (auth_id,))

            results = self._author_results(auth_name)
            if not results:
                self.logger.warning(f"No results from BNE for {auth_name}")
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
            self.logger.error(f'Unhandled exception in bne_get_author_books: {traceback.format_exc()}')
        finally:
            db.action("UPDATE authors SET Status=? WHERE AuthorID=?", (entrystatus, auth_id,))
            db.close()

    def _author_results(self, auth_name):
        """ Search BNE for an author, keep only books they wrote. BNE also returns books where
            they illustrated, translated or are the subject """
        resultqueue = Queue()
        self.find_results(f"<ll>{auth_name}", resultqueue)
        results = resultqueue.get()
        wanted = unaccented(auth_name)
        return [item for item in results if fuzz.token_sort_ratio(
            unaccented(item['authorname']), wanted, processor=default_process) >= 90]

    def _bne_language(self):
        """ Return the BNE language filter for IMP_PREFLANG, or empty string if the
            preferred languages are not exactly one language BNE can filter on """
        languages = set()
        for pref in get_list(CONFIG['IMP_PREFLANG']):
            pref = pref.lower()
            if pref == 'all':
                return ''
            for language, names in self.BNE_LANGUAGES.items():
                if pref in names:
                    languages.add(language)
                    break
            else:
                return ''  # eg 'Unknown', or a language we can't name for BNE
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
        results, in_cache, _ = self._search(f"bne-id:{bookid}", start=1, limit=5)
        bookdict = None
        for bk in results:
            bookdict = self._book_dict(bk)
            if bookdict and bookdict['bookid'] == bookid:
                break
        return bookdict, in_cache

    def add_bookid_to_db(self, bookid=None, bookstatus=None, audiostatus=None, reason='bne.add_bookid_to_db'):
        # Find details on a book from provider using bookid
        # Ensure author in database, add book to database using provided or default statuses and reason
        if not CONFIG['BNE_API']:
            self.logger.warning('BNE API not enabled, check config')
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
            self.logger.debug(f'BookID {bookid} not found at BNE')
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
                                                                                       reason=f"BNE add {bookid}:{bookdict['bookname']}",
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
        if not CONFIG['BNE_API']:
            self.logger.warning('BNE API not enabled, check config')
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
                # BNE matches isbns without hyphens or spaces
                searchisbn = re.sub(r'[^0-9X]', '', searchterm.upper())
                searchisbns = self._isbn_forms(searchisbn)
                searchterm = f'isbn: {searchisbn}'

            if '<ll>' in searchterm:  # special token separates title from author
                title, authorname = searchterm.split('<ll>')

            # strip all ascii and non-ascii quotes/apostrophes
            searchterm = strip_quotes(searchterm)

            fullterm = searchterm.replace('<ll>', ' ')
            self.logger.debug(f'Now searching BNE with searchterm: {fullterm}')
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
                        'source': 'BNE'
                    })
                    resultcount += 1

                if not start:
                    next_page = False
                elif pages >= self.cfg_max_pages:
                    self.logger.debug(f"Stopping BNE search after {pages} pages")
                    next_page = False

            self.logger.debug(f"Returning {resultcount} {plural(resultcount, 'result')} for {searchterm}")
            self.logger.debug(f"Removed {ignored} unwanted language {plural(ignored, 'result')}")
            self.logger.debug(f"Removed {no_author_count} {plural(no_author_count, 'book')} with no author")
            queue.put(resultlist)
            return resultcount > 0

        except Exception:
            self.logger.error(f'Unhandled exception in BNE.find_results: {traceback.format_exc()}')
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
            # no series id from BNE, so use the bookid, which starts with 'BNE' like the series ids
            # the database merges by name. Unnumbered series are kept, see bn.py
            series_index = mydict['series_index'] or ''
            if isinstance(series_index, float) and series_index.is_integer():
                series_index = int(series_index)
            mydict['series'] = [(mydict['series_name'], mydict['bookid'], str(series_index) if series_index else '')]
        mydict['source'] = 'BNE'
        return mydict
