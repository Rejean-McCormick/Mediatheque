import pathlib, sys, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_tei as t

class Tests(unittest.TestCase):
    def extract(self,body,text):
        with tempfile.TemporaryDirectory() as td:
            p=pathlib.Path(td)/'t.xml';p.write_text('<TEI><text><body>'+body+'</body></text></TEI>',encoding='utf8');return t.extract(t.parse_xml(p),text,len(list(t.svc.WORD.finditer(text))))
    def test_prefix(self):
        r=self.extract('<p>alpha beta.</p> <p>gamma delta.</p>','metadata  1900\n alpha beta. gamma delta.');self.assertEqual(r['alignment'],'exact_substring');self.assertEqual([(x['first'],x['end']) for x in r['sections']],[(1,3),(3,5)]);self.assertEqual(r['sections'][0]['start_char'],16)
    def test_middle_insertion(self):
        r=self.extract('<div><p>alpha beta.</p> <p>gamma delta.</p></div>','alpha beta. metadata gamma delta.');self.assertEqual(r['alignment'],'exact_insertion');self.assertEqual(r['sections'][0]['mapping'],'crosses_insertion');self.assertEqual([(x['first'],x['end']) for x in r['sections'][1:]],[(0,2),(3,5)])
    def test_bom(self):
        r=self.extract('\ufeff<p>alpha beta.</p>','alpha beta.');self.assertEqual(r['alignment'],'exact_xml_prefix');self.assertEqual(r['sections'][0]['first'],0)
    def test_duplicate(self):
        r=self.extract('<p>alpha beta</p>','alpha beta alpha beta');self.assertEqual(r['alignment'],'mismatch')
    def test_glued(self):
        r=self.extract('<p>alpha beta</p>','xalpha beta');self.assertEqual(r['alignment'],'mismatch')
    def test_replacement(self):
        r=self.extract('<p>alpha beta</p>','alpha zeta');self.assertEqual(r['alignment'],'mismatch')
    def test_split(self):
        r=self.extract('al<p>ph</p>a <p>beta</p>','prefix alpha beta');self.assertEqual(r['alignment'],'exact_substring');self.assertEqual(r['sections'][0]['mapping'],'split_token');self.assertEqual(r['sections'][1]['first'],2)
if __name__=='__main__':unittest.main()
