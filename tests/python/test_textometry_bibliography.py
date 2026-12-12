"""Bibliographic parsing, grouping, group density and local text comparison."""
import contextlib,csv,hashlib,pathlib,sqlite3,sys,tempfile,unittest
ROOT=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_bibliography as b,textometry_service as svc

class Tests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=pathlib.Path(tmp.name);self.path=self.root/'fixture.sqlite';self.review=self.root/'review.csv'
        self.catalog=[dict(target=t,kind='theme') for t in ('T01.01','T01.02')]
        self.names=['De veritate [CSEL] (Thomas Aquinas), ed. A.txt','De veritate (Thomas Aquinas), ed. B.txt','Epistola (Auctor incertus).txt','De anima (Pseudo-Thomas Aquinas).txt']
        self.texts=['a b c d e f g','a b c d e f h','a b c d','x y z t']
        with contextlib.closing(sqlite3.connect(self.path)) as db,db:
            db.executescript('CREATE TABLE documents(id PRIMARY KEY,reference_id,sha256,text_path,words,bytes,text_url,raw_url,source_url,attribution,rights,redistribution);CREATE TABLE stat_docs(doc PRIMARY KEY);CREATE TABLE stat_targets(target PRIMARY KEY,kind);CREATE TABLE stat_profiles(doc,target,n);')
            db.executemany('INSERT INTO stat_targets VALUES (?,?)',[(x['target'],'theme') for x in self.catalog]);self.hashes=[]
            for i,(name,text) in enumerate(zip(self.names,self.texts),1):
                raw=text.encode();h=hashlib.sha256(raw).hexdigest();self.hashes.append(h);p=self.root/'02_STORAGE/catholiccorpus-latin/objects'/h[:2]/(h+'.txt');p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
                db.execute('INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',(i,str(i),h,'02_corpus_corporum/Philosophica/'+name,len(text.split()),len(raw),'https://text','https://raw','https://source','credit','research_noncommercial','review'));db.execute('INSERT INTO stat_docs VALUES (?)',(i,))
            db.executemany('INSERT INTO stat_profiles VALUES (?,?,?)',[(1,'T01.01',3),(2,'T01.01',2),(2,'T01.02',1),(3,'T01.02',1)])
    def test_parse(self):
        r=b.parse_path('02_corpus_corporum/Corpus epistolarum Bullingeri/Epistola ad A (B) (Heinrich Bullinger (Antistes)), Bullinger Digi.txt');self.assertEqual(r['author'],'Heinrich Bullinger (Antistes)');self.assertEqual(r['title'],'Epistola ad A (B)');self.assertEqual(r['edition'],'Bullinger Digi');self.assertEqual(r['genre'],'Correspondance')
    def test_truncated_and_dates(self):
        r=b.parse_path('02_corpus_corporum/Poetica/Title (Incomplete.txt');self.assertFalse(r['author']);self.assertIn('délimiteurs incomplets',r['flags']);r=b.parse_path('02_corpus_corporum/Poetica/Title 1342 (A), ed. 1900.txt');self.assertEqual(r['date_hints'],['1342']);self.assertIsNone(r['date']);self.assertEqual(b.century(1300),'13e siècle ap. J.-C.');self.assertEqual(b.century(-101),'2e siècle av. J.-C.')
    def test_groups(self):
        with svc.connection(self.path) as db:
            rows=b.metadata(db,self.review);s=b.summary(rows);self.assertEqual(s['author_labels'],4);self.assertEqual(s['author_groups'],1);self.assertEqual(s['work_groups'],1);self.assertEqual(s['multi_document_work_groups'],1);self.assertEqual([r['id'] for r in b.groups(rows,'work_key')[0][1]],[1,2]);self.assertEqual(len(rows),4);self.assertEqual(s['dated'],0)
    def write_review(self,h):
        with self.review.open('w',encoding='utf-8',newline='') as f:
            w=csv.writer(f,delimiter=';');w.writerow(['reference_id','sha256','author','title','composition_year','evidence']);w.writerow(['1',h,'Thomas Aquinas','De veritate','1256','Local reviewed reference'])
    def test_review(self):
        self.write_review(self.hashes[0]);
        with svc.connection(self.path) as db:
            rows=b.metadata(db,self.review);self.assertEqual(rows[0]['date'],1256);self.assertEqual(rows[0]['period'],'13e siècle ap. J.-C.');self.assertEqual(b.summary(rows)['reviewed'],1);self.assertEqual(rows[1]['date'],None)
        self.write_review('x');
        with svc.connection(self.path) as db,self.assertRaises(ValueError):b.metadata(db,self.review)
    def test_aggregate(self):
        with svc.connection(self.path) as db:
            rows=b.metadata(db,self.review);res=b.aggregate(db,self.catalog,rows[:2]);self.assertEqual(res['words'],14);self.assertEqual(res['documents'],2);a,c=res['profiles'];self.assertEqual(a['n'],5);self.assertEqual(c['coverage'],.5);self.assertAlmostEqual(a['density'],5000/14);self.assertAlmostEqual(a['lift'],22/14);self.assertAlmostEqual(c['lift'],22/28)
            allr=b.aggregate(db,self.catalog,rows);self.assertTrue(all(abs(x['lift']-1)<1e-12 for x in allr['profiles']))
    def test_text_overlap(self):
        with svc.connection(self.path) as db:
            s=b.compare_texts(db,self.root,1,2);self.assertEqual(s['shared'],2);self.assertEqual(s['jaccard'],.5);self.assertAlmostEqual(s['containment_a'],2/3);self.assertIsNone(b.compare_texts(db,self.root,3,4)['jaccard'])
            with self.assertRaises(ValueError):b.compare_texts(db,self.root,1,2,max_words=6)
            with self.assertRaises(sqlite3.OperationalError):db.execute('DELETE FROM documents')
    def test_corrupt_text(self):
        h=self.hashes[0];(self.root/'02_STORAGE/catholiccorpus-latin/objects'/h[:2]/(h+'.txt')).write_text('bad');
        with svc.connection(self.path) as db,self.assertRaises(ValueError):b.compare_texts(db,self.root,1,2)
if __name__=='__main__':unittest.main()
