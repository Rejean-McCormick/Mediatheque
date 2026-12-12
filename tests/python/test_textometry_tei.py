import hashlib,json,pathlib,sys,tempfile,unittest,sqlite3,csv,urllib.parse
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_tei as t

XML='''<?xml version="1.0"?><TEI xmlns="http://www.tei-c.org/ns/1.0"><teiHeader><fileDesc><titleStmt><title>De test</title><author ref="urn:author:1">Auctor</author><editor>Editor</editor></titleStmt><publicationStmt><date when="1901"/></publicationStmt><sourceDesc><bibl><title>Edition</title><date>1890</date></bibl></sourceDesc></fileDesc><profileDesc><creation><date notBefore="1200" notAfter="1250"/></creation></profileDesc></teiHeader><text><body><div type="chapter" n="1"><head>Veritas</head> <p>alpha <hi>beta</hi> gamma.</p><pb n="1"/> <p>delta epsilon.</p></div></body></text></TEI>'''
TEXT='Veritas alpha beta gamma. delta epsilon.'
class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=pathlib.Path(tmp.name);self.path=self.root/'a.xml';self.path.write_text(XML,encoding='utf8');h=hashlib.sha256(TEXT.encode()).hexdigest();rid='a'*32;p=t.COL+'Poetica/Test.xml'
        self.d=dict(id=1,reference_id=rid,sha256=h,words=6,bytes=len(TEXT.encode()),raw_path=p,text_path=t.COL+'Poetica/Test.txt',raw_url=t.BASE+'blob/'+t.REV+'/'+urllib.parse.quote(p,safe='/'),download_url=t.BASE+'resolve/'+t.REV+'/'+urllib.parse.quote(p,safe='/'),index_version='i',rights='research_noncommercial',redistribution='review',source_url='https://mlat.uzh.ch',attribution='credit')
        self.meta=dict(documents=1,words=6,index_version='i');obj=self.root/'02_STORAGE/catholiccorpus-latin/objects'/h[:2]/(h+'.txt');obj.parent.mkdir(parents=True);obj.write_bytes(TEXT.encode())
    def extract(self,text=TEXT,words=6):return t.extract(t.parse_xml(self.path),text,words)
    def test_fields(self):
        r=self.extract();self.assertEqual(r['titles'],['De test']);self.assertEqual(r['authors'],['Auctor']);self.assertEqual(r['date_facts'],3);self.assertEqual(r['authority_facts'],1);self.assertTrue(any('/creation[' in x['path'] for x in r['facts']));self.assertEqual(r['header_count'],1)
    def test_alignment(self):
        r=self.extract('Veritas\nalpha beta gamma.  delta epsilon.');self.assertEqual(r['alignment'],'exact_whitespace');ps=[s for s in r['sections'] if s['tag']=='p'];self.assertEqual([(x['first'],x['end']) for x in ps],[(1,4),(4,6)]);self.assertEqual(ps[0]['start_char'],8);self.assertEqual([s['anchor_word'] for s in r['sections'] if s['tag']=='pb'],[4]);self.assertEqual(self.extract('Veritas alpha beta gamma. delta zeta.')['alignment'],'mismatch');self.assertFalse(any('first' in x for x in self.extract('unrelated',1)['sections']))
    def test_split_and_empty(self):
        self.path.write_text('<TEI><text><body>al<seg><p>ph</p></seg>a <p/> beta</body></text></TEI>');r=self.extract('alpha beta',2);self.assertEqual(r['alignment'],'exact_whitespace');self.assertEqual([x['mapping'] for x in r['sections']],['split_token','empty'])
    def test_xml_security(self):
        for s in ['<!DOCTYPE TEI [<!ENTITY x SYSTEM "file:///etc/passwd">]><TEI>&x;</TEI>','<!DOCTYPE TEI [<!ENTITY x "text">]><TEI>&x;</TEI>','<TEI><bad></TEI>']:
            self.path.write_text(s)
            with self.assertRaises((ValueError,t.expat.ExpatError)):t.parse_xml(self.path)
        self.path.write_text('<!DOCTYPE TEI SYSTEM "https://invalid.example/never"><TEI/>');self.assertEqual(t.tag(t.parse_xml(self.path)),'TEI')
    def fake_fetch(self,d,path):
        path.parent.mkdir(parents=True,exist_ok=True);raw=self.path.read_bytes();path.write_bytes(raw);return hashlib.sha256(raw).hexdigest(),len(raw),None
    def test_resume_and_integrity(self):
        with patch.object(t,'fetch',side_effect=self.fake_fetch) as f:
            a=t.process(self.root,self.d);b=t.process(self.root,self.d);self.assertEqual(a,b);self.assertEqual(f.call_count,1);self.assertEqual(a['status'],'parsed');r,err=t.collect(self.root,[self.d],self.meta);self.assertTrue(r['complete']);self.assertFalse(err);self.assertEqual(r['mapped_ranges'],4)
            t.rawfile(self.root,self.d['reference_id']).write_text('bad')
            with self.assertRaises(ValueError):t.process(self.root,self.d)
            with self.assertRaises(ValueError):t.read_receipt(self.root,{**self.d,'sha256':'0'*64})
    def test_parse_error_preserved(self):
        self.path.write_text('<TEI><broken>')
        with patch.object(t,'fetch',side_effect=self.fake_fetch) as f:
            self.assertEqual(t.process(self.root,self.d)['status'],'parse_error');self.assertEqual(t.process(self.root,self.d)['status'],'parse_error');self.assertEqual(f.call_count,1);r,e=t.collect(self.root,[self.d],self.meta);self.assertFalse(r['complete']);self.assertEqual(r['errors'],1);self.assertTrue(t.rawfile(self.root,self.d['reference_id']).exists())
    def test_plan(self):
        folder=self.root/'04_EXPORTS/catholiccorpus-latin';folder.mkdir(parents=True);t.save(folder/'source-sidecars.json',{'02_corpus_corporum/_source.json':{'license_details':'Non-commercial use permitted','attribution_required':True}});r={**self.d,'language_state':'latin_candidate','duplicate_of':'','state':'ready_nc','raw_revision':t.REV,'text_revision':t.TEXT_REV,'word_count':'6','source_sidecars':"['02_corpus_corporum/_source.json']"}
        def write(r):
            with (folder/'document-manifest.csv').open('w',newline='',encoding='utf8') as f:w=csv.DictWriter(f,fieldnames=list(r),delimiter=';');w.writeheader();w.writerow(r)
        write(r);db=sqlite3.connect(':memory:');self.addCleanup(db.close);db.row_factory=sqlite3.Row;keys=list(self.d);db.execute('CREATE TABLE documents('+','.join(k+(' INTEGER' if k in ('id','words','bytes') else ' TEXT') for k in keys)+')');db.execute('INSERT INTO documents VALUES('+','.join('?' for k in keys)+')',list(self.d.values()));db.execute('CREATE TABLE stat_docs(doc)');db.execute('INSERT INTO stat_docs VALUES(1)');self.assertEqual(t.plan(db,self.root,self.meta),[self.d]);write({**r,'raw_revision':'wrong'});
        with self.assertRaises(ValueError):t.plan(db,self.root,self.meta)
    def test_no_body(self):
        self.path.write_text('<TEI><teiHeader><titleStmt><title>Test</title></titleStmt></teiHeader></TEI>');r=self.extract();self.assertEqual(r['alignment'],'no_body');self.assertEqual(r['titles'],['Test'])
if __name__=='__main__':unittest.main()
