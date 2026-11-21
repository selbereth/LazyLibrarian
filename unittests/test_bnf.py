#  This file is part of Lazylibrarian.
#
# Purpose:
#   Testing functionality in bnf.py (Bibliothèque nationale de France) without network access

from queue import Queue
from unittest import mock

from lxml import etree

from lazylibrarian import bnf, database
from lazylibrarian.config2 import CONFIG
from lazylibrarian.dbupgrade import has_column
from unittests.unittesthelpers import LLTestCaseWithStartup

# Shortened copies of real records from https://catalogue.bnf.fr/api/SRU (recordSchema=unimarcXchange)
BNF_RESPONSE = """<?xml version="1.0" encoding="UTF-8"?>
<srw:searchRetrieveResponse xmlns:srw="http://www.loc.gov/zing/srw/">
<srw:version>1.2</srw:version>
<srw:numberOfRecords>4</srw:numberOfRecords>
<srw:records>
<srw:record><srw:recordData>
<mxc:record xmlns:mxc="info:lc/xmlns/marcxchange-v2" format="UNIMARC" id="ark:/12148/cb37090406c" type="Bibliographic">
<mxc:leader>     cam  22        450 </mxc:leader>
<mxc:controlfield tag="003">http://catalogue.bnf.fr/ark:/12148/cb37090406c</mxc:controlfield>
<mxc:datafield tag="010" ind1=" " ind2=" "><mxc:subfield code="a">2-07-054129-0</mxc:subfield><mxc:subfield code="b">br.</mxc:subfield></mxc:datafield>
<mxc:datafield tag="073" ind1=" " ind2="0"><mxc:subfield code="a">9782070541294</mxc:subfield></mxc:datafield>
<mxc:datafield tag="101" ind1="1" ind2=" "><mxc:subfield code="a">fre</mxc:subfield><mxc:subfield code="c">eng</mxc:subfield></mxc:datafield>
<mxc:datafield tag="200" ind1="1" ind2=" "><mxc:subfield code="a">Harry Potter et la chambre des secrets</mxc:subfield><mxc:subfield code="b">Texte imprimé</mxc:subfield><mxc:subfield code="f">J. K. Rowling</mxc:subfield></mxc:datafield>
<mxc:datafield tag="210" ind1=" " ind2=" "><mxc:subfield code="a">[Paris]</mxc:subfield><mxc:subfield code="c">Gallimard</mxc:subfield><mxc:subfield code="d">1999</mxc:subfield></mxc:datafield>
<mxc:datafield tag="215" ind1=" " ind2=" "><mxc:subfield code="a">275 p.</mxc:subfield><mxc:subfield code="d">24 cm</mxc:subfield></mxc:datafield>
<mxc:datafield tag="225" ind1="1" ind2="9"><mxc:subfield code="a">Harry Potter.</mxc:subfield><mxc:subfield code="v">2</mxc:subfield></mxc:datafield>
<mxc:datafield tag="461" ind1=" " ind2="0"><mxc:subfield code="0">37012608</mxc:subfield><mxc:subfield code="t">Harry Potter.</mxc:subfield><mxc:subfield code="v">2</mxc:subfield></mxc:datafield>
<mxc:datafield tag="608" ind1=" " ind2=" "><mxc:subfield code="a">Romans</mxc:subfield><mxc:subfield code="2">CNLJ</mxc:subfield></mxc:datafield>
<mxc:datafield tag="700" ind1=" " ind2="|"><mxc:subfield code="a">Rowling</mxc:subfield><mxc:subfield code="b">J. K.</mxc:subfield><mxc:subfield code="f">1965-....</mxc:subfield><mxc:subfield code="4">070</mxc:subfield></mxc:datafield>
<mxc:datafield tag="702" ind1=" " ind2="|"><mxc:subfield code="a">Ménard</mxc:subfield><mxc:subfield code="b">Jean-François</mxc:subfield><mxc:subfield code="4">730</mxc:subfield></mxc:datafield>
</mxc:record>
</srw:recordData></srw:record>
<srw:record><srw:recordData>
<mxc:record xmlns:mxc="info:lc/xmlns/marcxchange-v2" format="UNIMARC" id="ark:/12148/cb47413795h" type="Bibliographic">
<mxc:leader>     nam  22        450 </mxc:leader>
<mxc:datafield tag="101" ind1="0" ind2=" "><mxc:subfield code="a">fre</mxc:subfield></mxc:datafield>
<mxc:datafield tag="200" ind1="1" ind2=" "><mxc:subfield code="a">\x88L'\x89humanité en péril</mxc:subfield><mxc:subfield code="e">virons de bord, toute !</mxc:subfield></mxc:datafield>
<mxc:datafield tag="214" ind1=" " ind2="0"><mxc:subfield code="a">Paris</mxc:subfield><mxc:subfield code="c">J'ai lu</mxc:subfield><mxc:subfield code="d">2020-</mxc:subfield></mxc:datafield>
<mxc:datafield tag="214" ind1=" " ind2="3"><mxc:subfield code="a">impr. en France</mxc:subfield></mxc:datafield>
<mxc:datafield tag="225" ind1="|" ind2=" "><mxc:subfield code="a">J'ai lu</mxc:subfield><mxc:subfield code="v">12345</mxc:subfield></mxc:datafield>
<mxc:datafield tag="410" ind1=" " ind2="0"><mxc:subfield code="0">34229028</mxc:subfield><mxc:subfield code="t">J'ai lu</mxc:subfield></mxc:datafield>
<mxc:datafield tag="700" ind1=" " ind2="|"><mxc:subfield code="a">Vargas</mxc:subfield><mxc:subfield code="b">Fred</mxc:subfield><mxc:subfield code="4">070</mxc:subfield></mxc:datafield>
</mxc:record>
</srw:recordData></srw:record>
<srw:record><srw:recordData>
<mxc:record xmlns:mxc="info:lc/xmlns/marcxchange-v2" format="UNIMARC" id="ark:/12148/cb371381846" type="Bibliographic">
<mxc:leader>     cas  22      i 450 </mxc:leader>
<mxc:datafield tag="200" ind1="1" ind2=" "><mxc:subfield code="a">Une Aventure d'Astérix le Gaulois</mxc:subfield></mxc:datafield>
<mxc:datafield tag="702" ind1=" " ind2="|"><mxc:subfield code="a">Goscinny</mxc:subfield><mxc:subfield code="b">René</mxc:subfield><mxc:subfield code="4">070</mxc:subfield></mxc:datafield>
</mxc:record>
</srw:recordData></srw:record>
<srw:record><srw:recordData>
<mxc:record xmlns:mxc="info:lc/xmlns/marcxchange-v2" format="UNIMARC" id="ark:/12148/cb46590197h" type="Bibliographic">
<mxc:leader>     cam  22        450 </mxc:leader>
<mxc:datafield tag="010" ind1=" " ind2=" "><mxc:subfield code="a">978-2-01-400114-3</mxc:subfield></mxc:datafield>
<mxc:datafield tag="101" ind1="0" ind2=" "><mxc:subfield code="a">fre</mxc:subfield></mxc:datafield>
<mxc:datafield tag="200" ind1="1" ind2=" "><mxc:subfield code="a">Astérix le Gaulois</mxc:subfield><mxc:subfield code="f">texte de René Goscinny</mxc:subfield></mxc:datafield>
<mxc:datafield tag="214" ind1=" " ind2="0"><mxc:subfield code="a">Vanves</mxc:subfield><mxc:subfield code="c">Hachette</mxc:subfield><mxc:subfield code="d">DL 2019</mxc:subfield></mxc:datafield>
<mxc:datafield tag="215" ind1=" " ind2=" "><mxc:subfield code="a">1 vol. (126 p.)</mxc:subfield></mxc:datafield>
<mxc:datafield tag="330" ind1=" " ind2=" "><mxc:subfield code="a">L'intégrale des 44 planches originales.</mxc:subfield></mxc:datafield>
<mxc:datafield tag="461" ind1=" " ind2="0"><mxc:subfield code="t">Astérix</mxc:subfield><mxc:subfield code="v">tome I</mxc:subfield></mxc:datafield>
<mxc:datafield tag="700" ind1=" " ind2="|"><mxc:subfield code="a">Goscinny</mxc:subfield><mxc:subfield code="b">René</mxc:subfield><mxc:subfield code="4">070</mxc:subfield></mxc:datafield>
<mxc:datafield tag="702" ind1=" " ind2="|"><mxc:subfield code="a">Uderzo</mxc:subfield><mxc:subfield code="b">Albert</mxc:subfield><mxc:subfield code="4">440</mxc:subfield></mxc:datafield>
</mxc:record>
</srw:recordData></srw:record>
</srw:records>
</srw:searchRetrieveResponse>
"""


class BNFTest(LLTestCaseWithStartup):

    @classmethod
    def setUpClass(cls) -> None:
        rc = super().setUpClass()
        cls.bnf_api = CONFIG.get_bool('BNF_API')
        cls.preflang = CONFIG.get_csv('IMP_PREFLANG')
        CONFIG.set_bool('BNF_API', True)
        CONFIG.set_csv('IMP_PREFLANG', 'French')
        return rc

    @classmethod
    def tearDownClass(cls) -> None:
        CONFIG.set_bool('BNF_API', cls.bnf_api)
        CONFIG.set_csv('IMP_PREFLANG', cls.preflang)
        return super().tearDownClass()

    @staticmethod
    def records():
        xml_data = etree.XML(BNF_RESPONSE.encode("utf-8"))
        return xml_data.xpath('.//srw:record/srw:recordData/mxc:record', namespaces=bnf.BNF.NS)

    def test_ark_name(self):
        self.assertEqual(bnf.BNF.ark_name('BNF37090406c'), '37090406c')
        self.assertEqual(bnf.BNF.ark_name('cb37090406C'), '37090406c')
        self.assertEqual(bnf.BNF.ark_name('37090406c'), '37090406c')

    def test_parse_record(self):
        book = bnf.BNF()._parse_record(self.records()[0])
        self.assertEqual(book['bnfid'], '37090406c')
        self.assertEqual(book['title'], 'Harry Potter et la chambre des secrets')
        # the translator is not a writer
        self.assertEqual(book['authors'], ['J. K. Rowling'])
        self.assertEqual(book['isbn'], '9782070541294')
        self.assertEqual(book['isbns'], ['9782070541294', '2070541290'])
        self.assertEqual(book['pubdate'], '1999')
        self.assertEqual(book['pages'], 275)
        self.assertEqual(book['publisher_name'], 'Gallimard')
        self.assertEqual(book['publisher_location'], 'Paris')
        # the language of the text, not the original language
        self.assertEqual(book['languages'], ['French'])
        self.assertEqual(book['subjects'], ['Romans'])
        self.assertEqual((book['series'], book['series_index']), ('Harry Potter', '2'))

    def test_parse_collection_is_not_series(self):
        book = bnf.BNF()._parse_record(self.records()[1])
        # non sorting markers removed
        self.assertEqual(book['title'], "L'humanité en péril")
        self.assertEqual(book['subtitle'], 'virons de bord, toute !')
        self.assertEqual(book['publisher_name'], "J'ai lu")
        self.assertEqual(book['pubdate'], '2020')
        self.assertIsNone(book['series'])

    def test_parse_skips_serials(self):
        self.assertIsNone(bnf.BNF()._parse_record(self.records()[2]))

    def test_parse_roman_index_and_illustrator(self):
        book = bnf.BNF()._parse_record(self.records()[3])
        self.assertEqual((book['series'], book['series_index']), ('Astérix', '1'))
        self.assertEqual(book['authors'], ['René Goscinny'])
        self.assertEqual(book['pubdate'], '2019')
        self.assertEqual(book['comments'], "L'intégrale des 44 planches originales.")

    def test_series_index(self):
        self.assertEqual(bnf.BNF._series_index('2'), '2')
        self.assertEqual(bnf.BNF._series_index('tome 3'), '3')
        self.assertEqual(bnf.BNF._series_index('année 2'), '2')
        self.assertEqual(bnf.BNF._series_index('vol. IV'), '4')
        self.assertIsNone(bnf.BNF._series_index(''))

    def test_imprint_series_dropped(self):
        bnf_api = bnf.BNF()
        self.assertIsNone(bnf_api._clean_series('Folio policier', 'Gallimard'))
        self.assertIsNone(bnf_api._clean_series('Gallimard jeunesse', 'Gallimard'))
        self.assertEqual(bnf_api._clean_series('Harry Potter', 'Gallimard'), 'Harry Potter')

    def test_meta_record_and_book_dict(self):
        bnf_api = bnf.BNF()
        meta = bnf_api._create_meta_record(bnf_api._parse_record(self.records()[0]), '')
        self.assertEqual(meta['id'], 'BNF37090406c')
        self.assertEqual(meta['url'], 'https://catalogue.bnf.fr/ark:/12148/cb37090406c')
        book = bnf_api._book_dict(meta)
        self.assertEqual(book['bookid'], 'BNF37090406c')
        self.assertEqual(book['bookisbn'], '9782070541294')
        self.assertEqual(book['booklang'], 'French')
        self.assertEqual(book['series'], [('Harry Potter', 'BNF37090406c', '2')])
        self.assertEqual(book['source'], 'BNF')

    def test_query_variations(self):
        bnf_api = bnf.BNF()
        self.assertEqual(bnf_api._create_query_variations(bnfid='37090406c'),
                         ['bib.persistentid all "ark:/12148/cb37090406c"'])
        # BnF only finds an isbn-10 hyphenated, so the isbn-13 goes first
        self.assertEqual(bnf_api._create_query_variations(isbn='2070541290'),
                         ['bib.isbn all "9782070541294"', 'bib.isbn all "2070541290"'])
        queries = bnf_api._create_query_variations(authors='J. K. Rowling',
                                                   title='Harry Potter et la chambre des secrets (Harry Potter, #2)')
        self.assertEqual(queries[0], 'bib.author all "J. K. Rowling" and '
                                     'bib.title all "Harry Potter et la chambre des secrets" and bib.doctype any "a"')
        # CQL syntax characters are not passed on
        queries = bnf_api._create_query_variations(title='Harry Potter "et" la (chambre)', free_text=True)
        self.assertTrue(all('(' not in query for query in queries))

    def test_language_filter(self):
        self.assertEqual(bnf.BNF()._bnf_language(), 'fre')
        CONFIG.set_csv('IMP_PREFLANG', 'French, English')
        try:
            self.assertEqual(bnf.BNF()._bnf_language(), '')
        finally:
            CONFIG.set_csv('IMP_PREFLANG', 'French')

    def test_find_results_isbn(self):
        with mock.patch.object(bnf.BNF, '_execute_query', return_value=(self.records(), False, 4)) as query:
            queue = Queue()
            self.assertTrue(bnf.BNF().find_results('2-07-054129-0', queue))
            self.assertEqual(query.call_args[0][0], 'bib.isbn all "9782070541294"')
        results = queue.get()
        best = max(results, key=lambda item: item['highest_fuzz'])
        self.assertEqual(best['bookid'], 'BNF37090406c')
        self.assertEqual(best['isbn_fuzz'], 100)
        self.assertEqual(best['source'], 'BNF')

    def test_disabled(self):
        CONFIG.set_bool('BNF_API', False)
        try:
            queue = Queue()
            self.assertFalse(bnf.BNF().find_results('Le Hobbit', queue))
            self.assertEqual(queue.get(), [])
        finally:
            CONFIG.set_bool('BNF_API', True)

    def test_bnf_id_column(self):
        db = database.DBConnection()
        try:
            self.assertTrue(has_column(db, 'books', 'bnf_id'))
        finally:
            db.close()
