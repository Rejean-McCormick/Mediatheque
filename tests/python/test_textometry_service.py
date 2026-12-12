"""Contract tests for the read-only native textometry adapter (stdlib only)."""
import csv, hashlib, json, pathlib, sqlite3, struct, sys, tempfile, unittest, zlib
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_service as s

class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=pathlib.Path(self.tmp.name);self.p=self.root/'db.sqlite'
        self.c={'rare_or_small_sample':'False','density_p90':'5','local_min':'3','coverage_p75':'.5'}
        self.text='VERITAS veritatis. <script> veritatem.';raw=self.text.encode();self.h=hashlib.sha256(raw).hexdigest();f=self.root/'02_STORAGE/catholiccorpus-latin/objects'/self.h[:2]/(self.h+'.txt');f.parent.mkdir(parents=True);f.write_bytes(raw);self.obj=f
        with sqlite3.connect(self.p) as db:
            db.executescript('''CREATE TABLE stat_meta(k,v);CREATE TABLE metadata(k,v);CREATE TABLE stat_state(id,finalized);CREATE TABLE stat_docs(doc,words,associations);CREATE TABLE stat_errors(doc);CREATE TABLE stat_targets(target,kind);CREATE TABLE stat_global(target,n,docs,ambiguous,density);CREATE TABLE documents(id,words,text_path,reference_id,sha256,bytes,attribution,source_url,text_url,rights,redistribution);CREATE TABLE stat_profiles(target,doc,n,ambiguous,density,coverage,dp,peak50,at50,peak200,at200,peak1000,at1000,sections,blocks);CREATE TABLE rules(id,rule_id,theme_id,notion_id,match_key,lemmas);CREATE TABLE postings(rule,doc,n,positions);''')
            def j(table,data):db.executemany('INSERT INTO '+table+' VALUES (?,?)',[(k,json.dumps(v)) for k,v in data.items()])
            j('stat_meta',dict(version='textometry-0.2.0',language='la',index_version='fixture',documents=4,words=3004,associations=17));j('metadata',dict(version='latin-mesh-0.1.0',index_version='fixture'))
            db.execute('INSERT INTO stat_state VALUES (1,1)');db.execute("INSERT INTO stat_targets VALUES ('lemma:veritas','lemma')");db.execute("INSERT INTO stat_global VALUES ('lemma:veritas',17,4,0,5.659)")
            for i,w,n,d,c,peak,sec in [(1,1000,6,6,.2,2,1),(2,1000,3,3,.2,3,1),(3,1000,5,5,.6,2,2),(4,4,3,750,1,3,1)]:
                db.execute('INSERT INTO documents VALUES (?,?,?,?,?,?,?,?,?,?,?)',(i,w,'doc'+str(i),'ref',self.h,len(raw),'Test','','','research_noncommercial','review'))
                db.execute('INSERT INTO stat_docs VALUES (?,?,?)',(i,w,n));db.execute('INSERT INTO stat_profiles VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',('lemma:veritas',i,n,0,d,c,.5,peak,0,peak,0,n,0,sec,zlib.compress(json.dumps([[0,n]]).encode())))
            for i,k in enumerate(('ueritas','ueritatis','ueritatem','ueritas'),1):
                db.execute('INSERT INTO rules VALUES (?,?,?,?,?,?)',(i,'r'+str(i),'T01.01','',''+k,'veritas' if i!=4 else 'verus'))
                a,b=[(0,7),(8,17),(28,37),(0,7)][i-1];db.execute('INSERT INTO postings VALUES (?,?,?,?)',(i,4,1,zlib.compress(struct.pack('<II',a,b-a))))
        db.close()
    def test_validate_and_readonly(self):
        with s.connection(self.p) as db:
            self.assertEqual(s.validate(db)[0]['documents'],4)
            with self.assertRaises(sqlite3.OperationalError):db.execute('DELETE FROM stat_docs')
    def test_modes(self):
        with s.connection(self.p) as db:
            for mode,expected in [('Exhaustive',{1,2,3,4}),('Essentielle',{1,2,3}),('Concentrée',{2}),('Transversale',{3})]:
                count,rows=s.search(db,'lemma:veritas',mode,self.c)
                self.assertEqual(count,len(expected));self.assertEqual({r['doc'] for r in rows},expected)
            count,rows=s.search(db,'lemma:veritas','Essentielle',self.c,minimum=4)
            self.assertEqual({r['doc'] for r in rows},{1,3})
            self.assertEqual(s.search(db,'lemma:veritas','Exhaustive',None,page=1,page_size=2)[0],4)
            with self.assertRaises(ValueError):s.search(db,'lemma:veritas','Essentielle',None)
    def test_profile_and_occurrences(self):
        with s.connection(self.p) as db:
            p,blocks,sections=s.profile(db,4,'lemma:veritas');self.assertEqual(blocks[0]['n'],3);self.assertEqual(sections[0]['words'],4)
            text=s.local_text(self.root,p);rows,starts=s.occurrences(db,4,'lemma:veritas',text,3)
            self.assertEqual([r['form'] for r in rows],['VERITAS','veritatis','veritatem']);self.assertEqual(rows[0]['rules'],'r1 | r4');self.assertEqual(len(starts),4)
            marked=s.highlighted(text,rows,0,len(text));self.assertIn('&lt;script&gt;',marked);self.assertNotIn('<script>',marked);self.assertIn('<mark>VERITAS</mark>',marked)
            self.obj.write_bytes(b'changed');self.assertRaises(ValueError,s.local_text,self.root,p)
    def test_stale(self):
        with sqlite3.connect(self.p) as db:db.execute('UPDATE stat_state SET finalized=0')
        db.close()
        with s.connection(self.p) as db:self.assertRaises(ValueError,s.validate,db)
    def test_corrupt_posting(self):
        with self.assertRaises(ValueError):list(s.decode(zlib.compress(b'bad'),1))
    def test_missing_db(self):
        p=self.root/'absent.db'
        with self.assertRaises(sqlite3.OperationalError):
            with s.connection(p):pass
        self.assertFalse(p.exists())
if __name__=='__main__':unittest.main()
