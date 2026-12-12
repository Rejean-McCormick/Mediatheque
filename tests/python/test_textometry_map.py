"""Read-only cartography: synthetic data, no Streamlit dependency."""
import contextlib, json, math, pathlib, sqlite3, sys, tempfile, unittest
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_service as svc, textometry_map as cm

class MapTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.path=pathlib.Path(tmp.name)/'test.sqlite'
        self.catalog=[dict(target=t,kind='theme',docs=d,n=n,density=den) for t,d,n,den in [('T01.01',2,6,3),('T01.02',1,3,1.5),('T02.01',1,2,1)]]
        with contextlib.closing(sqlite3.connect(self.path)) as db,db:
            db.executescript('''CREATE TABLE stat_targets(target PRIMARY KEY,kind);CREATE TABLE stat_docs(doc PRIMARY KEY,blocks);CREATE TABLE documents(id PRIMARY KEY,words,text_path,reference_id);CREATE TABLE stat_profiles(target,doc,n,density,coverage,dp,peak200,ambiguous,sections,PRIMARY KEY(target,doc));CREATE TABLE stat_pairs(a,b,blocks);CREATE TABLE stat_global(target,n,docs,density,ambiguous);''')
            db.executemany('INSERT INTO stat_targets VALUES (?,?)',[(r['target'],'theme') for r in self.catalog]);db.executemany('INSERT INTO stat_global VALUES (?,?,?,?,?)',[(r['target'],r['n'],r['docs'],r['density'],0) for r in self.catalog])
            db.executemany('INSERT INTO documents VALUES (?,?,?,?)',[(1,1000,'test1','ref1'),(2,1000,'test2','ref2')]);db.executemany('INSERT INTO stat_docs VALUES (?,?)',[(1,5),(2,5)])
            db.executemany('INSERT INTO stat_profiles VALUES (?,?,?,?,?,?,?,?,?)',[('T01.01',1,5,5.,.6,.5,3,0,2),('T01.01',2,1,1.,.2,.8,1,0,1),('T01.02',1,3,3.,.4,.5,2,0,1),('T02.01',2,2,2.,.4,.6,1,0,2)])
            db.executemany('INSERT INTO stat_pairs VALUES (?,?,?)',[('T01.01','T01.02',2),('T01.01','T02.01',1)])
    def test_edges_and_filter(self):
        with svc.connection(self.path) as db:
            edges=cm.corpus_edges(db);self.assertEqual(len(edges),2);self.assertEqual(edges[0]['a_blocks'],4);self.assertEqual(edges[0]['b_blocks'],2);self.assertEqual(edges[0]['lift'],2.5)
            self.assertEqual([r['target'] for r in cm.neighbors(edges,'T01.01',min_lift=2)],['T01.02']);self.assertEqual([r['target'] for r in cm.neighbors(edges,'T01.01',group='T02')],['T02.01']);self.assertEqual(cm.neighbors(edges,'T01.01',min_blocks=3),[])
    def test_corrupt_pair(self):
        with contextlib.closing(sqlite3.connect(self.path)) as db,db:db.execute('UPDATE stat_pairs SET blocks=99')
        with svc.connection(self.path) as db,self.assertRaises(ValueError):cm.corpus_edges(db)
    def test_dense_comparison(self):
        with svc.connection(self.path) as db:
            ids,rows=cm.profiles(db,[1,2],self.catalog);self.assertEqual(len(rows),6);self.assertEqual([i['id'] for i in ids],[1,2]);self.assertEqual(next(r['n'] for r in rows if r['doc']==2 and r['target']=='T01.02'),0)
            self.assertEqual(cm.ranked([r for r in rows if r['doc']==1],metric='lift')[0]['target'],'T01.02')
            for docs in ([1,1],[99],[],[True]):
                with self.assertRaises(ValueError):cm.profiles(db,docs,self.catalog)
    def test_calibrated_modes(self):
        c={r['target']:{'rare_or_small_sample':'False','density_p90':'4','local_min':'3','coverage_p75':'.5'} for r in self.catalog}
        with svc.connection(self.path) as db:
            _,rows=cm.profiles(db,[1,2],self.catalog)
            for mode in svc.MODES:
                actual={(r['doc'],r['target']) for r in cm.eligible_profiles(db,rows,mode,c,self.catalog)}
                expected=set()
                for r in rows:
                    where,args=svc.predicate(mode,c[r['target']],lift=2,global_density=next(g['density'] for g in self.catalog if g['target']==r['target']))
                    if db.execute('SELECT 1 FROM stat_profiles s JOIN documents d ON d.id=s.doc WHERE s.doc=? AND s.target=? AND '+where,(r['doc'],r['target'],*args)).fetchone():expected.add((r['doc'],r['target']))
                self.assertEqual(actual,expected)
    def test_local_spans(self):
        spans=[dict(start=0,end=3,targets=['T01.01','lemma:a','lemma:b']),dict(start=0,end=4,targets=['T01.01','lemma:a']),dict(start=4,end=7,targets=['T01.01']),dict(start=4,end=8,targets=['lemma:a']),dict(start=9,end=11,targets=['T01.01','lemma:a'])]
        self.assertEqual(cm.local_links(spans,['T01.01','lemma:a']),[dict(a='T01.01',b='lemma:a',shared=2)])
    def test_layout_and_spec(self):
        grid=cm.grid_nodes(self.catalog,lambda t:t);self.assertEqual([(x['x'],x['y']) for x in grid],[(1,16),(2,16),(1,15)])
        nodes=cm.radial(dict(id='T01.01',n=5),[dict(id='T01.02',n=2)],str,cm.domain,'n');self.assertAlmostEqual(nodes[1]['y'],.9);self.assertEqual(len(set(n['id'] for n in nodes)),2)
        spec=cm.graph_spec(nodes,[dict(a='T01.01',b='T01.02',weight=2)],edge_label='Blocs');json.dumps(spec,allow_nan=False)
        self.assertEqual(spec['layer'][0]['data']['values'][0]['weight'],2);self.assertEqual(spec['layer'][1]['params'][0]['select']['fields'],['id']);self.assertEqual(spec['layer'][0]['encoding']['tooltip'][-1]['title'],'Blocs')
        with self.assertRaises(ValueError):cm.graph_spec(nodes,[dict(a='T01.01',b='absent',weight=2)])
    def test_selection(self):
        self.assertEqual(cm.selected_node({'selection':{'node_pick':[{'id':'T01.01'}]}},{'T01.01'}),'T01.01')
        for bad in (None,{}, {'selection':{'node_pick':[{'id':'bad'}]}},{'selection':{'node_pick':[1,2]}}):self.assertIsNone(cm.selected_node(bad,{'T01.01'}))
if __name__=='__main__':unittest.main()
