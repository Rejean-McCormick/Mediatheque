import hashlib,json,pathlib,sqlite3,struct,sys,tempfile,unittest,zlib
import numpy as np
ROOT=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_structure_compare as c,textometry_tei as tei

class ComparisonTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=pathlib.Path(tmp.name);self.meta={'index_version':'a'*64}
        self.db=sqlite3.connect(':memory:');self.db.row_factory=sqlite3.Row;self.addCleanup(self.db.close)
        self.db.executescript('CREATE TABLE documents(id,words,text_path,reference_id);CREATE TABLE stat_docs(doc);CREATE TABLE stat_targets(target,kind);CREATE TABLE stat_profiles(target,doc,n);CREATE TABLE rules(id,theme_id,notion_id,match_key);CREATE TABLE postings(rule,doc,n,positions);INSERT INTO stat_targets VALUES ("A","theme"),("B","theme"),("C","theme");INSERT INTO rules VALUES (1,"A","","alpha"),(2,"B","","beta"),(3,"C","","gamma");')
        self.docs={};self.refs=[]
        for i,words,targets in [(1,'alpha beta alpha gamma',[1,2,1,3]),(2,'alpha beta gamma beta',[1,2,3,2]),(3,'alpha alpha alpha alpha',[1,1,1,1])]:
            text=words.encode();sha=hashlib.sha256(text).hexdigest();rid=f'{i:032x}'
            d=dict(id=i,reference_id=rid,sha256=sha,words=4,bytes=len(text),rights='research_noncommercial',redistribution='review',index_version=self.meta['index_version'],raw_url='source',raw_path='path',source_url='site',attribution='credit');self.docs[i]=d
            path=self.root/'02_STORAGE/catholiccorpus-latin/objects'/sha[:2]/(sha+'.txt');path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(text)
            raw=tei.rawfile(self.root,rid);raw.parent.mkdir(parents=True,exist_ok=True);raw.write_bytes(b'<TEI/>')
            starts=[0];ends=[]
            for word in words.split():ends.append(starts[-1]+len(word));starts.append(ends[-1]+1)
            starts[-1]=len(text)
            ranges=[dict(tag='div',path='/div[1]',mapping='range',first=0,end=4,start_char=0,end_char=len(text)),dict(tag='p',path='/div[1]/p[1]',mapping='range',first=0,end=2,start_char=0,end_char=starts[2]),dict(tag='p',path='/div[1]/p[2]',mapping='range',first=2,end=4,start_char=starts[2],end_char=len(text))]
            r=dict(**tei.binding(d),status='parsed',alignment='exact_whitespace',sections=ranges,raw_bytes=6,raw_sha256=tei.sha(raw));tei.save(tei.receipt(self.root,rid),r);self.refs.append(c.reference(self.meta,d,r,ranges[0]))
            self.db.execute('INSERT INTO documents VALUES (?,?,?,?)',(i,4,'path',rid));self.db.execute('INSERT INTO stat_docs VALUES (?)',(i,))
            for rule in set(targets):
                indices=[j for j,t in enumerate(targets) if t==rule];prev=0;blob=b''
                for j in indices:blob+=struct.pack('<II',starts[j]-prev,ends[j]-starts[j]);prev=starts[j]
                self.db.execute('INSERT INTO postings VALUES (?,?,?,?)',(rule,i,len(indices),zlib.compress(blob)));self.db.execute('INSERT INTO stat_profiles VALUES (?,?,?)',('ABC'[rule-1],i,len(indices)))
    def test_roundtrip(self):
        refs=c.import_bundle(json.dumps(c.bundle(self.refs[:2])).encode());self.assertEqual(refs,self.refs[:2]);d,s,p=c.resolve(self.db,self.root,self.meta,refs[0],self.docs);self.assertEqual(c.counts(p,s),{'A':2,'B':1,'C':1})
    def test_tampered_reference(self):
        for k,v in [('first',1),('end_char',2),('path','/unknown'),('doc',2),('index_version','b'*64),('raw_sha256','b'*64),('text_sha256','b'*64),('first',True)]:
            with self.subTest(k=k,v=v),self.assertRaises(ValueError):c.resolve(self.db,self.root,self.meta,{**self.refs[0],k:v},self.docs)
    def test_corrupt_xml(self):
        tei.rawfile(self.root,self.docs[1]['reference_id']).write_bytes(b'<BAD/>')
        with self.assertRaises(ValueError):c.resolve(self.db,self.root,self.meta,self.refs[0],self.docs)
    def test_compare(self):
        r=c.compare(self.db,self.root,self.meta,self.docs,self.refs,'uniform');self.assertEqual(len(r['pairs']),3);self.assertEqual(r['profiles'][0]['counts'],[2,1,4]);self.assertEqual(r['profiles'][1]['densities'],[250,500,0]);self.assertEqual(r['profiles'][1]['spread'],500);self.assertAlmostEqual(r['pairs'][0]['cosine'],(2*2**.5+1)/4);self.assertEqual(r['pairs'][1]['only_a'],2)
    def test_bundles(self):
        for refs in ([],[self.refs[0]]*2,self.refs*2):
            with self.assertRaises(ValueError):c.bundle(refs)
        with self.assertRaises(ValueError):c.import_bundle(b'x'*262145)
    def test_scan_and_boundary(self):
        ranges=[dict(tag='p',first=0,end=2),dict(tag='p',first=2,end=4)];pos={'A':[0,2],'B':[1],'C':[3]};out=list(c.scan_ranges(ranges,pos,list(pos),np.array([1,1,0]),np.ones(3),{'p'},1,2));self.assertEqual(len(out),1);self.assertAlmostEqual(out[0][1],1);self.assertEqual(out[0][2],2)
    def test_related(self):
        r=c.related(self.db,self.root,self.meta,self.docs,self.refs[0],['p','div'],1,2,2,1,'uniform');self.assertTrue(r['complete']);self.assertEqual(r['compared_documents'],2);self.assertEqual(r['shortlisted_documents'],1);self.assertEqual(r['ranges'],3);self.assertEqual(r['matches'],3);self.assertEqual(len(r['results']),1);self.assertEqual(r['results'][0]['reference']['doc'],2);c.resolve(self.db,self.root,self.meta,r['results'][0]['reference'],self.docs)
    def test_related_errors(self):
        tei.rawfile(self.root,self.docs[2]['reference_id']).write_bytes(b'bad');r=c.related(self.db,self.root,self.meta,self.docs,self.refs[0],['p'],1,2,2);self.assertFalse(r['complete']);self.assertEqual(len(r['errors']),1)
if __name__=='__main__':unittest.main()
