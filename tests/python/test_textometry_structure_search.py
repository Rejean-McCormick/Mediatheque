import hashlib,pathlib,sqlite3,sys,tempfile,unittest,struct,zlib
ROOT=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_structure_search as s,textometry_tei as tei

def section(path,tag,a,b):return dict(path=path,tag=tag,first=a,end=b,mapping='range')
class StructureSearchTests(unittest.TestCase):
    def setUp(self):
        self.rs=[section('/TEI[1]/body[1]/div[1]','div',0,6),section('/TEI[1]/body[1]/div[1]/other[1]/p[1]','p',0,2),section('/TEI[1]/body[1]/div[1]/p[1]','p',2,6)]
        self.pos={'A':[0,2,4],'B':[0,3],'C':[]}
    def test_hierarchy(self):
        by,parents,kids=s.hierarchy(self.rs);p=self.rs[0]['path'];self.assertEqual(kids[None],[p]);self.assertEqual(kids[p],[x['path'] for x in self.rs[1:]]);self.assertEqual(parents[self.rs[1]['path']],p)
        with self.assertRaises(ValueError):s.hierarchy(self.rs+self.rs)
    def test_context(self):
        full,part=s.context(self.rs,1,3);self.assertEqual(full,[self.rs[0]]);self.assertEqual(len(part),2);self.assertEqual(s.context(self.rs,2,3)[0][0],self.rs[2]);self.assertEqual(s.context(self.rs,6,7),([],[]))
    def test_intersection(self):
        r=list(s.intersections(self.rs,self.pos,['A','B'],6,{'p'},1,1));self.assertEqual([x['counts'] for x in r],[{'A':1,'B':1},{'A':2,'B':1}]);self.assertEqual(len(list(s.intersections(self.rs,self.pos,['A','B'],6,{'p'},2,1))),0);self.assertEqual(len(list(s.intersections(self.rs,self.pos,['A','B'],6,{'p'},1,3))),1)
        self.assertIsNone(next(s.intersections(self.rs,self.pos,['A','B'],6,{'div'},1,1))['lift'])
    def test_absent_and_boundary(self):
        self.assertEqual(list(s.intersections(self.rs,self.pos,['A','C'],6,{'div','p'},1,1)),[]);self.assertEqual(s.window(self.rs[2],self.pos,'B',['A','B']),dict(first=2,end=6,cross_targets=['A','B']))
        with self.assertRaises(ValueError):s.window(self.rs[1],self.pos,'C')
    def test_pairs(self):
        a=s.local_pairs(self.pos,self.rs[1],['A','B'])[0];self.assertEqual(a['shared_starts'],1);self.assertFalse(a['distinct_starts']);self.assertTrue(s.local_pairs(self.pos,self.rs[0],['A','B'])[0]['distinct_starts'])
    def test_candidates(self):
        with sqlite3.connect(':memory:') as db:
            db.executescript('CREATE TABLE stat_targets(target,kind);CREATE TABLE stat_profiles(target,doc,n);INSERT INTO stat_targets VALUES ("A","theme"),("B","theme"),("C","notion");INSERT INTO stat_profiles VALUES ("A",1,2),("B",1,1),("A",2,3);')
            self.assertEqual(s.candidates(db,['A','B'],1),{1});self.assertEqual(s.candidates(db,['A','B'],2),set())
            for t in (['A','A'],['A','C'],['A']):
                with self.assertRaises(ValueError):s.candidates(db,t,1)
    def test_mass_top_and_excluded(self):
        with tempfile.TemporaryDirectory() as tmp,sqlite3.connect(':memory:') as db:
            root=pathlib.Path(tmp);text='alpha beta gamma delta epsilon zeta';sha=hashlib.sha256(text.encode()).hexdigest();rid='a'*32
            d=dict(id=1,reference_id=rid,sha256=sha,words=6,bytes=len(text),rights='research_noncommercial',redistribution='review',index_version='i',raw_url='source',raw_path='path',source_url='site',attribution='credit')
            path=root/'02_STORAGE/catholiccorpus-latin/objects'/sha[:2]/(sha+'.txt');path.parent.mkdir(parents=True);path.write_text(text,encoding='utf8');raw=tei.rawfile(root,rid);raw.parent.mkdir(parents=True);raw.write_bytes(b'<TEI/>')
            starts=[0,6,11,17,23,31,len(text)]
            ranges=[{**r,'start_char':starts[r['first']],'end_char':starts[r['end']]} for r in self.rs]
            r=dict(**tei.binding(d),status='parsed',alignment='exact_whitespace',sections=ranges,raw_bytes=6,raw_sha256=tei.sha(raw));tei.save(tei.receipt(root,rid),r)
            db.executescript('CREATE TABLE stat_targets(target,kind);CREATE TABLE stat_profiles(target,doc,n);CREATE TABLE rules(id,theme_id,notion_id,match_key);CREATE TABLE postings(rule,doc,n,positions);INSERT INTO stat_targets VALUES ("A","theme"),("B","theme");INSERT INTO stat_profiles VALUES ("A",1,3),("B",1,2),("A",2,1),("B",2,1);INSERT INTO rules VALUES (1,"A","","alpha"),(2,"B","","beta");')
            def blob(spans):
                prev=0;bs=b''
                for a,b in spans:bs+=struct.pack('<II',a-prev,b-a);prev=a
                return zlib.compress(bs)
            db.executemany('INSERT INTO postings VALUES (?,1,?,?)',[(1,3,blob([(0,5),(11,16),(23,30)])),(2,2,blob([(0,5),(17,22)]))])
            d2={**d,'id':2,'reference_id':'b'*32};out=s.search(db,root,[d,d2],['A','B'],['p','div'],limit=1)
            self.assertTrue(out['complete'],out);self.assertEqual(out['matches'],3);self.assertEqual(len(out['rows']),1);self.assertEqual(out['rows'][0]['tag'],'div');self.assertEqual(out['excluded']['missing'],1)
            raw.write_bytes(b'bad');out=s.search(db,root,[d],['A','B'],['p']);self.assertFalse(out['complete']);self.assertEqual(len(out['errors']),1)
if __name__=='__main__':unittest.main()
