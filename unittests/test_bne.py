#  This file is part of Lazylibrarian.
#
# Purpose:
#   Testing functionality in bne.py (Biblioteca Nacional de España) without network access

from queue import Queue
from unittest import mock

from lxml import etree

from lazylibrarian import bne, database
from lazylibrarian.config2 import CONFIG
from lazylibrarian.dbupgrade import has_column
from unittests.unittesthelpers import LLTestCaseWithStartup

# Shortened copies of real records from https://catalogo.bne.es/view/sru/34BNE_INST (recordSchema=marcxml)
BNE_RESPONSE = """<?xml version="1.0" encoding="UTF-8" standalone="no"?>
<searchRetrieveResponse xmlns="http://www.loc.gov/zing/srw/">
<version>1.2</version>
<numberOfRecords>4</numberOfRecords>
<records>
<record><recordSchema>marcxml</recordSchema><recordPacking>xml</recordPacking><recordData>
<record xmlns="http://www.loc.gov/MARC21/slim">
  <leader>01537nam a2200397 c 4500</leader>
  <controlfield tag="001">991005991939708606</controlfield>
  <controlfield tag="008">171109s2016    sp            000 F spa^^</controlfield>
  <datafield ind1=" " ind2=" " tag="020"><subfield code="a">978-84-663-2918-7</subfield></datafield>
  <datafield ind1="1" ind2=" " tag="100">
    <subfield code="a">Pérez-Reverte, Arturo</subfield><subfield code="d">1951-</subfield>
    <subfield code="4">aut</subfield></datafield>
  <datafield ind1="1" ind2="3" tag="245">
    <subfield code="a">El caballero del jubón amarillo</subfield>
    <subfield code="c">Arturo Pérez-Reverte</subfield></datafield>
  <datafield ind1=" " ind2=" " tag="250"><subfield code="a">1ª ed.</subfield></datafield>
  <datafield ind1=" " ind2=" " tag="260">
    <subfield code="a">[Barcelona]</subfield><subfield code="b">Debolsillo</subfield>
    <subfield code="c">2016</subfield></datafield>
  <datafield ind1=" " ind2=" " tag="300"><subfield code="a">319 p.</subfield>
    <subfield code="c">19 cm</subfield></datafield>
  <datafield ind1="0" ind2=" " tag="490">
    <subfield code="a">Las aventuras del capitán Alatriste</subfield><subfield code="v">v. 5</subfield></datafield>
  <datafield ind1=" " ind2="7" tag="655">
    <subfield code="a">Novelas de acción y aventuras</subfield><subfield code="2">tgfbne</subfield></datafield>
  <datafield ind1=" " ind2="7" tag="655">
    <subfield code="a">Novelas históricas</subfield><subfield code="2">tgfbne</subfield></datafield>
  <datafield ind1="1" ind2=" " tag="800">
    <subfield code="a">Pérez-Reverte, Arturo</subfield><subfield code="d">1951-</subfield>
    <subfield code="t">Las aventuras del capitán Alatriste (Debolsillo)</subfield>
    <subfield code="v">v. 5</subfield></datafield>
</record>
</recordData><recordIdentifier>991005991939708606</recordIdentifier><recordPosition>1</recordPosition></record>
<record><recordSchema>marcxml</recordSchema><recordPacking>xml</recordPacking><recordData>
<record xmlns="http://www.loc.gov/MARC21/slim">
  <leader>01453nam a2200337 c 4500</leader>
  <controlfield tag="001">991036789129708606</controlfield>
  <controlfield tag="008">250312s2025    sp a          000 1 spa^^</controlfield>
  <datafield ind1=" " ind2=" " tag="020"><subfield code="a">979-13-87741-75-4</subfield></datafield>
  <datafield ind1="1" ind2=" " tag="100">
    <subfield code="a">Giménez, Carlos</subfield><subfield code="d">1941-</subfield>
    <subfield code="e">autor</subfield><subfield code="4">aut</subfield></datafield>
  <datafield ind1="1" ind2="3" tag="245">
    <subfield code="a">El Capitán Alatriste</subfield>
    <subfield code="c">Arturo Pérez-Reverte ; guion de Carlos Giménez ; dibujo de Joan Mundet</subfield></datafield>
  <datafield ind1=" " ind2="1" tag="264">
    <subfield code="a">[Barcelona]</subfield><subfield code="b">Alfaguara</subfield>
    <subfield code="c">[2025]</subfield></datafield>
  <datafield ind1=" " ind2="4" tag="264"><subfield code="c">©2025</subfield></datafield>
  <datafield ind1=" " ind2=" " tag="300"><subfield code="a">375 páginas</subfield>
    <subfield code="c">30 cm</subfield></datafield>
  <datafield ind1=" " ind2="7" tag="655">
    <subfield code="a">Cómics de acción y aventuras</subfield><subfield code="2">tgfbne</subfield></datafield>
  <datafield ind1="1" ind2=" " tag="700">
    <subfield code="a">Mundet, Joan</subfield><subfield code="d">1956-</subfield>
    <subfield code="e">dibujante</subfield><subfield code="4">art</subfield></datafield>
  <datafield ind1="1" ind2=" " tag="700">
    <subfield code="i">Novelización gráfica de (obra)</subfield>
    <subfield code="a">Pérez-Reverte, Arturo</subfield><subfield code="d">1951-</subfield>
    <subfield code="t">El capitán Alatriste</subfield></datafield>
</record>
</recordData><recordPosition>2</recordPosition></record>
<record><recordSchema>marcxml</recordSchema><recordPacking>xml</recordPacking><recordData>
<record xmlns="http://www.loc.gov/MARC21/slim">
  <leader>04285cgm a2200733I  4500</leader>
  <controlfield tag="001">991009818319708606</controlfield>
  <controlfield tag="008">071210s2006    sp 147 g          v spa^^</controlfield>
  <datafield ind1="1" ind2="0" tag="245">
    <subfield code="a">Alatriste</subfield><subfield code="h">[Videograbación]</subfield></datafield>
</record>
</recordData><recordPosition>3</recordPosition></record>
<record><recordSchema>marcxml</recordSchema><recordPacking>xml</recordPacking><recordData>
<record xmlns="http://www.loc.gov/MARC21/slim">
  <leader>01647nam a2200421 c 4500</leader>
  <controlfield tag="001">991005998029708606</controlfield>
  <controlfield tag="008">171110s2016    sp            000 f spa^^</controlfield>
  <datafield ind1=" " ind2=" " tag="020"><subfield code="a">978-84-663-2914-9</subfield></datafield>
  <datafield ind1="1" ind2=" " tag="041"><subfield code="a">spa</subfield>
    <subfield code="h">eng</subfield></datafield>
  <datafield ind1="1" ind2=" " tag="100">
    <subfield code="a">Pérez-Reverte, Arturo</subfield><subfield code="d">1951-</subfield>
    <subfield code="4">aut</subfield></datafield>
  <datafield ind1="1" ind2="3" tag="245">
    <subfield code="a">El capitán Alatriste /</subfield>
    <subfield code="h">[Texto impreso] :</subfield>
    <subfield code="b">novela</subfield>
    <subfield code="c">Arturo y Carlota Pérez-Reverte</subfield></datafield>
  <datafield ind1=" " ind2=" " tag="260">
    <subfield code="a">[Barcelona]</subfield><subfield code="b">Debolsillo</subfield>
    <subfield code="c">2016</subfield></datafield>
  <datafield ind1=" " ind2=" " tag="300"><subfield code="a">217, [6] p.</subfield></datafield>
  <datafield ind1="1" ind2=" " tag="490">
    <subfield code="a">Colección Espiral</subfield><subfield code="v">73</subfield></datafield>
  <datafield ind1="0" ind2=" " tag="490">
    <subfield code="a">Las aventuras del capitán Alatriste</subfield><subfield code="v">v. 1</subfield></datafield>
  <datafield ind1=" " ind2=" " tag="520">
    <subfield code="a">Las aventuras de un veterano de los tercios de Flandes</subfield></datafield>
  <datafield ind1="1" ind2=" " tag="700">
    <subfield code="a">Pérez-Reverte, Carlota</subfield><subfield code="d">1983-</subfield>
    <subfield code="4">aut</subfield></datafield>
</record>
</recordData><recordPosition>4</recordPosition></record>
</records>
</searchRetrieveResponse>
"""


class BNETest(LLTestCaseWithStartup):

    @classmethod
    def setUpClass(cls) -> None:
        rc = super().setUpClass()
        cls.bne_api = CONFIG.get_bool('BNE_API')
        cls.preflang = CONFIG.get_csv('IMP_PREFLANG')
        CONFIG.set_bool('BNE_API', True)
        CONFIG.set_csv('IMP_PREFLANG', 'Spanish')
        return rc

    @classmethod
    def tearDownClass(cls) -> None:
        CONFIG.set_bool('BNE_API', cls.bne_api)
        CONFIG.set_csv('IMP_PREFLANG', cls.preflang)
        return super().tearDownClass()

    @staticmethod
    def records():
        xml_data = etree.XML(BNE_RESPONSE.encode("utf-8"))
        return xml_data.xpath('.//srw:record/srw:recordData/marc21:record', namespaces=bne.BNE.NS)

    def test_mms_id(self):
        self.assertEqual(bne.BNE.mms_id('BNE991005991939708606'), '991005991939708606')
        self.assertEqual(bne.BNE.mms_id('bne991005991939708606'), '991005991939708606')
        self.assertEqual(bne.BNE.mms_id('991005991939708606'), '991005991939708606')

    def test_parse_record(self):
        book = bne.BNE()._parse_marc21_record(self.records()[0])
        self.assertEqual(book['bneid'], '991005991939708606')
        self.assertEqual(book['title'], 'El caballero del jubón amarillo')
        self.assertEqual(book['authors'], ['Pérez-Reverte, Arturo'])
        self.assertEqual(book['isbn'], '9788466329187')
        self.assertEqual(book['pubdate'], '2016')
        self.assertEqual(book['pages'], 319)
        self.assertEqual(book['publisher_name'], 'Debolsillo')
        self.assertEqual(book['publisher_location'], 'Barcelona')
        self.assertEqual(book['languages'], ['Spanish'])
        self.assertEqual(book['subjects'], ['Novelas de acción y aventuras', 'Novelas históricas'])
        self.assertEqual(book['edition'], '1ª ed.')
        self.assertEqual((book['series'], book['series_index']), ('Las aventuras del capitán Alatriste', '5'))

    def test_parse_264_and_roles(self):
        book = bne.BNE()._parse_marc21_record(self.records()[1])
        self.assertEqual(book['pubdate'], '2025')
        self.assertEqual(book['pages'], 375)
        self.assertEqual(book['publisher_name'], 'Alfaguara')
        # the illustrator and the adapted work are not writers
        self.assertEqual(book['authors'], ['Giménez, Carlos'])
        # no 041, the language comes from 008
        self.assertEqual(book['languages'], ['Spanish'])

    def test_parse_skips_films(self):
        self.assertIsNone(bne.BNE()._parse_marc21_record(self.records()[2]))

    def test_parse_isbd_subtitle_and_imprint_series(self):
        book = bne.BNE()._parse_marc21_record(self.records()[3])
        self.assertEqual(book['title'], 'El capitán Alatriste')
        self.assertEqual(book['subtitle'], 'novela')
        self.assertEqual(book['authors'], ['Pérez-Reverte, Arturo', 'Pérez-Reverte, Carlota'])
        self.assertEqual(book['pages'], 217)
        # only the language of the text, not the original language
        self.assertEqual(book['languages'], ['Spanish'])
        self.assertEqual(book['comments'], 'Las aventuras de un veterano de los tercios de Flandes')
        # an imprint collection is not a series
        self.assertEqual((book['series'], book['series_index']), ('Las aventuras del capitán Alatriste', '1'))

    def test_series_index(self):
        self.assertEqual(bne.BNE._series_index('5'), '5')
        self.assertEqual(bne.BNE._series_index('v. 5'), '5')
        self.assertEqual(bne.BNE._series_index('vol. 3'), '3')
        self.assertEqual(bne.BNE._series_index('libro IV'), '4')
        self.assertEqual(bne.BNE._series_index('1,5'), '1.5')
        self.assertIsNone(bne.BNE._series_index(''))

    def test_imprint_series_dropped(self):
        bne_api = bne.BNE()
        self.assertIsNone(bne_api._clean_series('Colección Austral', 'Espasa'))
        self.assertIsNone(bne_api._clean_series('Alfaguara digital', 'Alfaguara'))
        self.assertIsNone(bne_api._clean_series('Debolsillo. Best seller', 'Debolsillo'))
        self.assertEqual(bne_api._clean_series('Las aventuras del capitán Alatriste', 'Debolsillo'),
                         'Las aventuras del capitán Alatriste')

    def test_meta_record_and_book_dict(self):
        bne_api = bne.BNE()
        meta = bne_api._create_meta_record(bne_api._parse_marc21_record(self.records()[0]), '')
        self.assertEqual(meta['id'], 'BNE991005991939708606')
        self.assertEqual(meta['authors'], ['Arturo Pérez-Reverte'])
        self.assertIn('docid=alma991005991939708606', meta['url'])
        book = bne_api._book_dict(meta)
        self.assertEqual(book['bookid'], 'BNE991005991939708606')
        self.assertEqual(book['bookisbn'], '9788466329187')
        self.assertEqual(book['booklang'], 'Spanish')
        self.assertEqual(book['series'], [('Las aventuras del capitán Alatriste', 'BNE991005991939708606', '5')])
        self.assertEqual(book['source'], 'BNE')

    def test_query_variations(self):
        bne_api = bne.BNE()
        self.assertEqual(bne_api._create_query_variations(bneid='991005991939708606'),
                         ['alma.mms_id=991005991939708606'])
        self.assertEqual(bne_api._create_query_variations(isbn='9788466329187'), ['alma.isbn=9788466329187'])
        queries = bne_api._create_query_variations(
            authors='Arturo Pérez-Reverte', title='El capitán Alatriste (Las aventuras del capitán Alatriste, #1)')
        self.assertEqual(queries[0], 'alma.creator all "Arturo Pérez-Reverte" and '
                                     'alma.title all "El capitán Alatriste" and alma.mms_material_type=BK')
        # CQL syntax characters are not passed on
        queries = bne_api._create_query_variations(title='La sombra "del" (viento)')
        self.assertTrue(all('(' not in query for query in queries))

    def test_language_filter(self):
        self.assertEqual(bne.BNE()._bne_language(), 'spa')
        CONFIG.set_csv('IMP_PREFLANG', 'Spanish, Catalan')
        try:
            self.assertEqual(bne.BNE()._bne_language(), '')
        finally:
            CONFIG.set_csv('IMP_PREFLANG', 'Spanish')

    def test_find_results_isbn(self):
        with mock.patch.object(bne.BNE, '_execute_query', return_value=(self.records(), False, 4)) as query:
            queue = Queue()
            self.assertTrue(bne.BNE().find_results('978-84-663-2918-7', queue))
            self.assertEqual(query.call_args[0][0], 'alma.isbn=9788466329187')
        results = queue.get()
        best = max(results, key=lambda item: item['highest_fuzz'])
        self.assertEqual(best['bookid'], 'BNE991005991939708606')
        self.assertEqual(best['isbn_fuzz'], 100)
        self.assertEqual(best['source'], 'BNE')

    def test_disabled(self):
        CONFIG.set_bool('BNE_API', False)
        try:
            queue = Queue()
            self.assertFalse(bne.BNE().find_results('La sombra del viento', queue))
            self.assertEqual(queue.get(), [])
        finally:
            CONFIG.set_bool('BNE_API', True)

    def test_bne_id_column(self):
        db = database.DBConnection()
        try:
            self.assertTrue(has_column(db, 'books', 'bne_id'))
        finally:
            db.close()
