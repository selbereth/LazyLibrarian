#  This file is part of Lazylibrarian.
#
# Purpose:
#   Testing functionality in kb.py (Koninklijke Bibliotheek) without network access

from queue import Queue
from unittest import mock

from lxml import etree

from lazylibrarian import database, kb
from lazylibrarian.config2 import CONFIG
from lazylibrarian.dbupgrade import has_column
from unittests.unittesthelpers import LLTestCaseWithStartup

# Shortened copies of real records from https://jsru.kb.nl/sru/sru (x-collection=GGC, recordSchema=dcx)
KB_RESPONSE = """<?xml version="1.0" encoding="UTF-8"?>
<srw:searchRetrieveResponse xmlns:srw="http://www.loc.gov/zing/srw/">
<srw:version>1.2</srw:version>
<srw:numberOfRecords>4</srw:numberOfRecords>
<srw:records>
<srw:record><srw:recordPacking>xml</srw:recordPacking><srw:recordData>
<srw_dc:dc xmlns:srw_dc="info:srw/schema/1/dc-v1.1" xmlns:mods="http://www.loc.gov/mods"
  xmlns:dcx="http://krait.kb.nl/coop/tel/handbook/telterms.html" xmlns:dcterms="http://purl.org/dc/terms/"
  xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
   <dc:type xml:lang="nl">boek</dc:type>
   <dc:type xsi:type="DCMIType">Text</dc:type>
   <dc:identifier xsi:type="dcterms:URI">http://resolver.kb.nl/resolve?urn=PPN:341389684</dc:identifier>
   <dc:identifier xsi:type="OCLC">809372367</dc:identifier>
   <dc:identifier xsi:type="dcterms:ISBN">9789022564073</dc:identifier>
   <dc:identifier xsi:type="dcterms:ISBN">9789460231186</dc:identifier>
   <dc:title xml:lang="nl" xsi:type="dcx:maintitle">De Hobbit</dc:title>
   <dcx:recordIdentifier xsi:type="dcterms:URI">https://opc-kb.oclc.org/DB=1/PPN?PPN=341389684</dcx:recordIdentifier>
   <dc:language xml:lang="nl">nederlands</dc:language>
   <dc:language xsi:type="dcterms:ISO639-2">dut</dc:language>
   <dc:date>2012</dc:date>
   <dcterms:extent>253 p</dcterms:extent>
   <dcterms:extent>23 cm</dcterms:extent>
   <dc:subject xml:lang="nl" xsi:type="dcx:CBKgenre">Fantasy verhalen</dc:subject>
   <dc:subject xml:lang="nl" xsi:type="dcx:doctype">Kinderboek</dc:subject>
   <dc:subject xsi:type="dcx:NUR">334</dc:subject>
   <dc:subject xml:lang="nl" xsi:type="dcx:UNESCO">Proza (romans/novellen)</dc:subject>
   <dc:creator dcx:recordIdentifier="AC:068553420" dcx:role="aut">Tolkien, J.R.R.</dc:creator>
   <dc:contributor dcx:recordIdentifier="AC:068659172" dcx:role="trl">Schuchart, Max</dc:contributor>
   <dc:publisher>Amsterdam : Boekerij</dc:publisher>
   <dcterms:isPartOf xsi:type="dcx:collectionIdentifier">Algemene Catalogus KB</dcterms:isPartOf>
   <mods:edition>34#34e dr</mods:edition>
</srw_dc:dc>
</srw:recordData></srw:record>
<srw:record><srw:recordPacking>xml</srw:recordPacking><srw:recordData>
<srw_dc:dc xmlns:srw_dc="info:srw/schema/1/dc-v1.1" xmlns:mods="http://www.loc.gov/mods"
  xmlns:dcx="http://krait.kb.nl/coop/tel/handbook/telterms.html" xmlns:dcterms="http://purl.org/dc/terms/"
  xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
   <dc:type xml:lang="nl">boek</dc:type>
   <dc:identifier xsi:type="dcterms:ISBN">9789026331412</dc:identifier>
   <dc:title xml:lang="nl" xsi:type="dcx:maintitle">Morgen ben ik weer thuis</dc:title>
   <dcx:recordIdentifier xsi:type="dcterms:URI">http://picarta.pica.nl/DB=2.4/PPN?PPN=41063940X</dcx:recordIdentifier>
   <dc:language xsi:type="dcterms:ISO639-2">dut</dc:language>
   <dc:date>[2016]</dc:date>
   <dc:creator dcx:role="aut">Vlugt, Simone van der (1966-)</dc:creator>
   <dc:publisher>Amsterdam : Ambo|Anthos</dc:publisher>
   <dcterms:abstract>Het tweede deel in een thrillerreeks.</dcterms:abstract>
   <dcterms:isPartOf>Boektoppers 2016</dcterms:isPartOf>
   <dcterms:isPartOf>Lois ; 2</dcterms:isPartOf>
</srw_dc:dc>
</srw:recordData></srw:record>
<srw:record><srw:recordPacking>xml</srw:recordPacking><srw:recordData>
<srw_dc:dc xmlns:srw_dc="info:srw/schema/1/dc-v1.1"
  xmlns:dcx="http://krait.kb.nl/coop/tel/handbook/telterms.html" xmlns:dcterms="http://purl.org/dc/terms/"
  xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
   <dc:type xml:lang="nl">artikel</dc:type>
   <dc:title xml:lang="en" xsi:type="dcx:maintitle">The Northern nobility</dc:title>
   <dcx:recordIdentifier xsi:type="dcterms:URI">http://picarta.pica.nl/DB=2.4/PPN?PPN=115570837</dcx:recordIdentifier>
   <dc:creator>Shippey, Tom</dc:creator>
</srw_dc:dc>
</srw:recordData></srw:record>
<srw:record><srw:recordPacking>xml</srw:recordPacking><srw:recordData>
<srw_dc:dc xmlns:srw_dc="info:srw/schema/1/dc-v1.1"
  xmlns:dcx="http://krait.kb.nl/coop/tel/handbook/telterms.html" xmlns:dcterms="http://purl.org/dc/terms/"
  xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
   <dc:type xml:lang="nl">boek</dc:type>
   <dc:identifier xsi:type="dcterms:ISBN">9789024580959</dc:identifier>
   <dc:title xml:lang="nl" xsi:type="dcx:maintitle">Het zwaard der voorzienigheid</dc:title>
   <dc:title xml:lang="nl" xsi:type="dcx:subtitle">verhalen</dc:title>
   <dcx:recordIdentifier xsi:type="dcterms:URI">https://opc-kb.oclc.org/DB=1/PPN?PPN=421234567</dcx:recordIdentifier>
   <dc:language xsi:type="dcterms:ISO639-2">dut</dc:language>
   <dc:date>2019</dc:date>
   <dc:creator>Sapkowski, Andrzej</dc:creator>
   <dc:publisher>Amsterdam : Luitingh-Sijthoff</dc:publisher>
   <dcterms:isPartOf dcx:recordIdentifier="AC:377344680">The Witcher = (De Hekser) ; boek II</dcterms:isPartOf>
</srw_dc:dc>
</srw:recordData></srw:record>
</srw:records>
</srw:searchRetrieveResponse>
"""


class KBTest(LLTestCaseWithStartup):

    @classmethod
    def setUpClass(cls) -> None:
        rc = super().setUpClass()
        cls.kb_api = CONFIG.get_bool('KB_API')
        cls.preflang = CONFIG.get_csv('IMP_PREFLANG')
        CONFIG.set_bool('KB_API', True)
        CONFIG.set_csv('IMP_PREFLANG', 'Dutch')
        return rc

    @classmethod
    def tearDownClass(cls) -> None:
        CONFIG.set_bool('KB_API', cls.kb_api)
        CONFIG.set_csv('IMP_PREFLANG', cls.preflang)
        return super().tearDownClass()

    @staticmethod
    def records():
        xml_data = etree.XML(KB_RESPONSE.encode("utf-8"))
        return xml_data.xpath('.//srw:record/srw:recordData/srw_dc:dc', namespaces=kb.KB.NS)

    def test_ppn(self):
        self.assertEqual(kb.KB.ppn('KB341389684'), '341389684')
        self.assertEqual(kb.KB.ppn('kb41063940x'), '41063940X')
        self.assertEqual(kb.KB.ppn('341389684'), '341389684')

    def test_parse_record(self):
        book = kb.KB()._parse_dc_record(self.records()[0])
        self.assertEqual(book['kbid'], '341389684')
        self.assertEqual(book['title'], 'De Hobbit')
        self.assertEqual(book['authors'], ['Tolkien, J.R.R.'])
        self.assertEqual(book['isbn'], '9789022564073')
        self.assertEqual(book['isbns'], ['9789022564073', '9789460231186'])
        self.assertEqual(book['pubdate'], '2012')
        self.assertEqual(book['pages'], 253)
        self.assertEqual(book['publisher_name'], 'Boekerij')
        self.assertEqual(book['publisher_location'], 'Amsterdam')
        self.assertEqual(book['languages'], ['Dutch'])
        self.assertEqual(book['subjects'], ['Fantasy verhalen', 'Proza'])
        self.assertEqual(book['edition'], '34e dr')
        # the KB collection is not a series
        self.assertIsNone(book['series'])

    def test_parse_series_and_life_dates(self):
        book = kb.KB()._parse_dc_record(self.records()[1])
        self.assertEqual(book['kbid'], '41063940X')
        self.assertEqual(book['authors'], ['Vlugt, Simone van der'])
        self.assertEqual(book['pubdate'], '2016')
        # a reading list is not a series, the numbered series wins
        self.assertEqual((book['series'], book['series_index']), ('Lois', '2'))

    def test_parse_skips_articles(self):
        self.assertIsNone(kb.KB()._parse_dc_record(self.records()[2]))

    def test_parse_parallel_series_name_and_roman_index(self):
        book = kb.KB()._parse_dc_record(self.records()[3])
        self.assertEqual((book['series'], book['series_index']), ('The Witcher', '2'))
        self.assertEqual(book['subtitle'], 'verhalen')
        # no role given, still the writer
        self.assertEqual(book['authors'], ['Sapkowski, Andrzej'])

    def test_series_index(self):
        self.assertEqual(kb.KB._series_index('2'), '2')
        self.assertEqual(kb.KB._series_index('dl. 3'), '3')
        self.assertEqual(kb.KB._series_index('boek IV'), '4')
        self.assertEqual(kb.KB._series_index('1,5'), '1.5')
        self.assertIsNone(kb.KB._series_index(''))

    def test_imprint_series_dropped(self):
        kb_api = kb.KB()
        self.assertIsNone(kb_api._clean_series('Prisma-boeken', 'Het Spectrum'))
        self.assertIsNone(kb_api._clean_series('Boekerij thrillers', 'Boekerij'))
        self.assertEqual(kb_api._clean_series('Lois', 'Ambo|Anthos'), 'Lois')

    def test_meta_record_and_book_dict(self):
        kb_api = kb.KB()
        meta = kb_api._create_meta_record(kb_api._parse_dc_record(self.records()[1]), '')
        self.assertEqual(meta['id'], 'KB41063940X')
        self.assertEqual(meta['authors'], ['Simone van der Vlugt'])
        self.assertIn('PPN=41063940X', meta['url'])
        book = kb_api._book_dict(meta)
        self.assertEqual(book['bookid'], 'KB41063940X')
        self.assertEqual(book['bookisbn'], '9789026331412')
        self.assertEqual(book['booklang'], 'Dutch')
        self.assertEqual(book['series'], [('Lois', 'KB41063940X', '2')])
        self.assertEqual(book['source'], 'KB')

    def test_query_variations(self):
        kb_api = kb.KB()
        self.assertEqual(kb_api._create_query_variations(kbid='341389684'), ['dc.recordIdentifier=341389684'])
        self.assertEqual(kb_api._create_query_variations(isbn='9789022564073'),
                         ['dc.identifier=9789022564073', 'dc.identifier=902256407X'])
        queries = kb_api._create_query_variations(authors='Simone van der Vlugt',
                                                  title='Morgen ben ik weer thuis (Lois, #2)')
        self.assertEqual(queries[0], 'dc.creator all "Simone van der Vlugt" and '
                                     'dc.title all "Morgen ben ik weer thuis" and dc.type=boek')
        # CQL syntax characters are not passed on
        queries = kb_api._create_query_variations(title='Harry Potter "en" de (geheime) kamer')
        self.assertTrue(all('(' not in query for query in queries))

    def test_language_filter(self):
        self.assertEqual(kb.KB()._kb_language(), 'dut')
        CONFIG.set_csv('IMP_PREFLANG', 'Dutch, English')
        try:
            self.assertEqual(kb.KB()._kb_language(), '')
        finally:
            CONFIG.set_csv('IMP_PREFLANG', 'Dutch')

    def test_find_results_isbn(self):
        with mock.patch.object(kb.KB, '_execute_query', return_value=(self.records(), False, 4)) as query:
            queue = Queue()
            self.assertTrue(kb.KB().find_results('978-90-225-6407-3', queue))
            self.assertEqual(query.call_args[0][0], 'dc.identifier=9789022564073')
        results = queue.get()
        best = max(results, key=lambda item: item['highest_fuzz'])
        self.assertEqual(best['bookid'], 'KB341389684')
        self.assertEqual(best['isbn_fuzz'], 100)
        self.assertEqual(best['source'], 'KB')

    def test_disabled(self):
        CONFIG.set_bool('KB_API', False)
        try:
            queue = Queue()
            self.assertFalse(kb.KB().find_results('De Hobbit', queue))
            self.assertEqual(queue.get(), [])
        finally:
            CONFIG.set_bool('KB_API', True)

    def test_kb_id_column(self):
        db = database.DBConnection()
        try:
            self.assertTrue(has_column(db, 'books', 'kb_id'))
        finally:
            db.close()
