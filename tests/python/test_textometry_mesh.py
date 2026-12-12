"""Contract tests for navigation; no real documents or network."""
import array, contextlib, hashlib, json, pathlib, sqlite3, struct, sys, tempfile, unittest, zlib
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_service as s, textometry_mesh as m

class MeshTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.path=pathlib.Path(tmp.name)/'test.sqlite'
        # Token 0 shared by two themes; additional distinct starts, mixed forms, phrase.
        self.text='VERITAS veritatis causa immaculata conceptio '+('est '*195)+'veritatem causa'
        self.starts=array.array('I',(x.start() for x in s.WORD.finditer(self.text)))
        self.ends=[x.end() for x in s.WORD.finditer(self.text)]
        self.h=hashlib.sha256(self.text.encode()).hexdigest()
        with contextlib.closing(sqlite3.connect(self.path)) as db,db:
            db.executescript('''CREATE TABLE stat_targets(target TEXT PRIMARY KEY,kind TEXT);CREATE TABLE documents(id INTEGER PRIMARY KEY,words,text_path,reference_id,sha256);CREATE TABLE stat_profiles(target,doc,n,density,coverage,dp,peak200,ambiguous,blocks,PRIMARY KEY(target,doc));CREATE TABLE stat_docs(doc PRIMARY KEY,blocks);CREATE TABLE stat_pairs(a,b,blocks);CREATE TABLE rules(id PRIMARY KEY,theme_id,notion_id,match_key,lemmas);CREATE TABLE postings(rule,doc,n,positions);''')
            targets=['T01.01','T01.02','lemma:veritas','lemma:causa','lemma:causare','notion:immaculate-conception']
            db.executemany('INSERT INTO stat_targets VALUES (?,?)',[(t,'theme' if t[0]=='T' else t.split(':')[0]) for t in targets]);
            for d in range(1,4):
                db.execute('INSERT INTO documents VALUES (?,?,?,?,?)',(d,len(self.starts),f'doc{d}',f'ref{d}',self.h if d==1 else str(d)*64))
                db.execute('INSERT INTO stat_docs VALUES (?,2)',(d,))
            # True stats for first doc; second doc disjoint; third only T01.01.
            for t,d,pairs in [('T01.01',1,[(0,2),(1,1)]),('T01.02',1,[(0,2),(1,1)]),('lemma:veritas',1,[(0,2),(1,1)]),('lemma:causa',1,[(0,1),(1,1)]),('lemma:causare',1,[(0,1),(1,1)]),('notion:immaculate-conception',1,[(0,1)]),('T01.01',2,[(0,2)]),('T01.02',2,[(1,1)]),('T01.01',3,[(0,1)])]:
                n=sum(v for _,v in pairs);db.execute('INSERT INTO stat_profiles VALUES (?,?,?,?,?,?,?,?,?)',(t,d,n,1000*n/len(self.starts),len(pairs)/2,.5,max(v for _,v in pairs),0,zlib.compress(json.dumps(pairs).encode())))
            rules=[(1,'T01.01','','ueritas','veritas'),(2,'T01.02','','ueritas','verus|veritas'),(3,'T01.01','','ueritatis','veritas'),(4,'T01.01','','ueritatem','veritas'),(5,'T01.02','','causa','causa|causare'),(6,'T01.01','immaculate-conception','immaculata conceptio','')]
            db.executemany('INSERT INTO rules VALUES (?,?,?,?,?)',rules)
            for rule,indices in [(1,[(0,0)]),(2,[(0,0)]),(3,[(1,1)]),(4,[(200,200)]),(5,[(2,2),(201,201)]),(6,[(3,4)])]:
                prev=0;buf=b''
                for i,j in indices:
                    a,b=self.starts[i],self.ends[j];buf+=struct.pack('<II',a-prev,b-a);prev=a
                db.execute('INSERT INTO postings VALUES (?,?,?,?)',(rule,1,len(indices),zlib.compress(buf)))
            db.execute("INSERT INTO stat_pairs VALUES ('T01.01','T01.02',2)")
        self.meta={'index_version':'test'}
    def test_document_profile(self):
        with s.connection(self.path) as db:
            rows=m.document_targets(db,1,'theme');self.assertEqual({r['target']:r['n'] for r in rows},{'T01.01':3,'T01.02':3})
    def test_local_dedup_and_original(self):
        with s.connection(self.path) as db:
            rows,spans=m.local_targets(db,1,self.text,self.starts,0,200);counts={r['target']:r['n'] for r in rows}
            self.assertEqual(counts['lemma:veritas'],2);self.assertEqual(counts['lemma:verus'],1);self.assertEqual(counts['T01.01'],2);self.assertEqual(counts['T01.02'],2)
            self.assertEqual(spans[0]['form'],'VERITAS');self.assertEqual(set(spans[0]['targets']),{'T01.01','T01.02','lemma:veritas','lemma:verus'})
            self.assertEqual(spans[-1]['form'],'immaculata conceptio');self.assertIn('notion:immaculate-conception',spans[-1]['targets']);self.assertNotIn('T01.01',spans[-1]['targets'])
            tail,_=m.local_targets(db,1,self.text,self.starts,200,202);self.assertEqual({r['target']:r['n'] for r in tail}['lemma:veritas'],1)
    def test_cross_document_and_block(self):
        with s.connection(self.path) as db:
            ts=['T01.01','T01.02'];self.assertEqual({r['doc'] for r in m.cross_search(db,ts,'document')},{1,2})
            rows=m.cross_search(db,ts);self.assertEqual(len(rows),1);self.assertEqual(rows[0]['doc'],1);self.assertEqual(rows[0]['matching_blocks'],2);self.assertEqual(rows[0]['best_block'],1)
            self.assertEqual(m.shared_blocks(db,1,ts),[(1,2),(2,1)])
            self.assertEqual(m.shared_blocks(db,1,ts,2),[(1,2)])
            self.assertEqual(len(m.cross_search(db,ts+['notion:immaculate-conception'])),1)
            self.assertFalse(m.cross_search(db,ts+['notion:immaculate-conception'],minimum=2))
    def test_invalid_cross(self):
        with s.connection(self.path) as db:
            for ts in (['T01.01'],['T01.01','T01.01'],['T01.01','unknown']):
                with self.assertRaises(ValueError):m.cross_search(db,ts)
    def test_cooccurrence_margins(self):
        with s.connection(self.path) as db:
            rows=m.related_themes(db,'T01.01');self.assertEqual(rows[0]['target'],'T01.02');self.assertEqual(rows[0]['blocks'],2);self.assertAlmostEqual(rows[0]['lift'],2*6/(4*3))
    def test_reference_roundtrip(self):
        r=m.make_reference(self.meta,{'reference_id':'ref1','sha256':self.h},'lemma:veritas',200,202,self.starts,self.text)
        with s.connection(self.path) as db:
            doc,ref=m.resolve_reference(db,self.meta,json.dumps(r));self.assertEqual(doc,1);m.verify_reference(ref,self.starts,self.text)
            self.assertNotIn('VERITAS',json.dumps(r));self.assertNotIn('text',set(r))
            for changed in ({'index':'other'},{'sha256':'0'*64},{'first':-1},{'target':'unknown'},{'end':203},{'first':True}):
                with self.assertRaises(ValueError):m.resolve_reference(db,self.meta,json.dumps(r|changed))
            with self.assertRaises(ValueError):m.verify_reference(ref|{'start_char':ref['start_char']+1},self.starts,self.text)
    def test_corrupt_blocks(self):
        with self.assertRaises(ValueError):m._counts(zlib.compress(b'[[0,1],[0,1]]'),202,1)
        with self.assertRaises(ValueError):m._counts(zlib.compress(b'[[1,3]]'),202,3)
if __name__=='__main__':unittest.main()
