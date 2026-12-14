import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile, ZIP_DEFLATED, ZIP_STORED

CLI = Path(__file__).resolve().parent / 'epub_check.py'
CONTAINER = '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>'
OPF = '''<package xmlns="http://www.idpf.org/2007/opf" version="3.0">
<manifest><item id="c" href="ch.xhtml" media-type="application/xhtml+xml"/>
<item id="n" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>
<item id="notes" href="notes.xhtml" media-type="application/xhtml+xml"/></manifest>
<spine><itemref idref="c"/><itemref idref="notes"/></spine></package>'''
def xhtml(body):
    return '<html xmlns="http://www.w3.org/1999/xhtml" xmlns:epub="http://www.idpf.org/2007/ops"><head><title>Fixture</title></head><body>'+body+'</body></html>'
NAV = xhtml('<nav epub:type="toc"><ol><li><a href="ch.xhtml#ch">一章</a></li></ol></nav>')
CH = xhtml('<h1 id="ch">一章</h1><p>阅读和校订<a id="r1" epub:type="noteref" href="notes.xhtml#n1">1</a></p>')
NOTES = xhtml('<aside epub:type="footnote" id="n1"><p>校订示例 <a href="ch.xhtml#r1">返回</a></p></aside>')

class TestCLI(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.epub = Path(self.temp.name)/'小样.epub'

    def fixture(self, replace=None, compression=ZIP_STORED):
        files = {'META-INF/container.xml':CONTAINER, 'OPS/book.opf':OPF,
                 'OPS/nav.xhtml':NAV,'OPS/ch.xhtml':CH,'OPS/notes.xhtml':NOTES}
        files.update(replace or {})
        with ZipFile(self.epub,'w',ZIP_DEFLATED) as z:
            z.writestr('mimetype',b'application/epub+zip',compress_type=compression)
            for name,value in files.items():
                if value is not None:
                    z.writestr(name,value)

    def invoke(self,*args):
        result = subprocess.run([sys.executable,str(CLI),str(self.epub),'--json',*args],
                                capture_output=True,text=True,encoding='utf-8',check=False)
        self.assertEqual(result.stderr,'')
        report = json.loads(result.stdout)
        return result.returncode, {x['code'] for x in report['findings']}

    def test_clean_cross_chapter_note_and_toc(self):
        self.fixture()
        before = self.epub.read_bytes()
        self.assertEqual(self.invoke(),(0,set()))
        self.assertEqual(self.epub.read_bytes(),before)

    def test_broken_toc_and_duplicates(self):
        self.fixture({'OPS/nav.xhtml':NAV.replace('#ch','#not-found'),
                      'OPS/ch.xhtml':CH.replace('</h1>','</h1><p id="ch">重复</p>')})
        self.assertEqual(self.invoke(),(1,{'LINK_MISSING_ANCHOR','DUPLICATE_ANCHOR'}))

    def test_review_and_strict(self):
        self.fixture({'OPS/ch.xhtml':CH.replace('阅读和校订','阅  读和校�'),
                      'OPS/notes.xhtml':NOTES.replace('<a href="ch.xhtml#r1">返回</a>','')})
        expect = {'CJK_WIDE_SPACE','OCR_REPLACEMENT','NOTE_BACKLINK'}
        self.assertEqual(self.invoke(),(0,expect))
        self.assertEqual(self.invoke('--strict'),(1,expect))

    def test_missing_resource_and_package_errors(self):
        self.fixture({'OPS/notes.xhtml':None,'OPS/book.opf':OPF.replace('idref="notes"','idref="lost"')},ZIP_DEFLATED)
        self.assertEqual(self.invoke(),(1,{'MIMETYPE','MANIFEST_MISSING_FILE',
                                          'SPINE_MISSING_ID','LINK_MISSING_FILE'}))

    def test_invalid_archive(self):
        self.epub.write_text('not an ebook')
        self.assertEqual(self.invoke(),(2,{'UNREADABLE_EPUB'}))

    def test_external_link_ignored_and_percent_path(self):
        self.fixture({'OPS/ch.xhtml': CH.replace('</h1>','</h1><p><a href="https://example.org/">参考</a></p>'),
                      'OPS/nav.xhtml':NAV.replace('ch.xhtml','%63h.xhtml')})
        self.assertEqual(self.invoke(),(0,set()))
