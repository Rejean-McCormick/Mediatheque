"""Independent tests for relation weights, paths, matrix and bounded block search."""
import contextlib, itertools, json, math, pathlib, sqlite3, sys, tempfile, unittest, zlib
import numpy as np
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'06_GUI/koa_mediatheque_gui'))
from koa_mediatheque.services import textometry_relations as r,textometry_service as svc

class RelationsTests(unittest.TestCase):
    def setUp(self):
        self.ts=['T01.01','T01.02','T01.03','T02.01'];self.catalog=[dict(target=t,kind='theme') for t in self.ts]
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.path=pathlib.Path(tmp.name)/'test.sqlite'
        # Two blocks per document; last partial block of 50 words in doc 4.
        self.counts={1:[[4,4,0,0],[0,0,0,0]],2:[[3,3,0,0],[0,0,0,0]],3:[[4,0,4,0],[0,4,0,0]],4:[[0,0,0,0],[1,1,0,0]],5:[[0,0,0,0],[0,0,0,0]]}
        with contextlib.closing(sqlite3.connect(self.path)) as db,db:
            db.executescript('CREATE TABLE documents(id PRIMARY KEY,words,text_path,reference_id);CREATE TABLE stat_docs(doc PRIMARY KEY,blocks);CREATE TABLE stat_targets(target PRIMARY KEY,kind);CREATE TABLE stat_profiles(doc,target,n,blocks,PRIMARY KEY(target,doc));')
            db.executemany('INSERT INTO stat_targets VALUES (?,?)',[(t,'theme') for t in self.ts]);db.execute("INSERT INTO stat_targets VALUES ('lemma:a','lemma')")
            for d,rows in self.counts.items():
                db.execute('INSERT INTO documents VALUES (?,?,?,?)',(d,250 if d==4 else 400,f'doc{d}',f'ref{d}'));db.execute('INSERT INTO stat_docs VALUES (?,2)',(d,))
                for j,t in enumerate(self.ts):
                    pairs=[(i,row[j]) for i,row in enumerate(rows) if row[j]];n=sum(v for i,v in pairs)
                    if n:db.execute('INSERT INTO stat_profiles VALUES (?,?,?,?)',(d,t,n,zlib.compress(json.dumps(pairs).encode())))
            db.execute('INSERT INTO stat_profiles VALUES (?,?,?,?)',(1,'lemma:a',2,zlib.compress(b'[[0,2]]')))
    def test_weights(self):
        edges=[dict(a='a',b='b',blocks=10,lift=4),dict(a='a',b='c',blocks=100,lift=2),dict(a='b',b='c',blocks=100,lift=1)]
        actual=r.discriminant(edges,1,1,100);self.assertEqual(len(actual),2);self.assertAlmostEqual(actual[0]['weight'],math.log(4)/11);self.assertGreater(actual[1]['weight'],actual[0]['weight']);self.assertEqual(len(r.discriminant(edges,50,1,100)),1)
    def test_communities(self):
        nodes=list('abcde');edges=[dict(a='a',b='b',weight=10),dict(a='c',b='d',weight=10),dict(a='b',b='c',weight=.1)]
        groups,q=r.communities(nodes,edges);self.assertEqual(groups,[['a','b'],['c','d'],['e']]);self.assertGreater(q,.49)
        self.assertEqual(r.communities(nodes[::-1],edges[::-1]),(groups,q));self.assertEqual(r.communities(nodes,[]),([[x] for x in nodes],0.))
        # Independent modularity sum over all ordered node pairs.
        adj=r.graph(nodes,edges);m=sum(sum(v.values()) for v in adj.values())/2;expected=sum(adj[a].get(b,0)-sum(adj[a].values())*sum(adj[b].values())/(2*m) for g in groups for a in g for b in g)/(2*m);self.assertAlmostEqual(q,expected)
    def test_path(self):
        edges=[dict(a='a',b='b',weight=10),dict(a='b',b='c',weight=10),dict(a='a',b='c',weight=1)]
        self.assertEqual(r.shortest_path('abcd',edges,'a','c'),(['a','b','c'],.2));self.assertEqual(r.shortest_path('abcd',edges,'a','d'),([],None));self.assertEqual(r.shortest_path('abcd',edges,'a','a'),(['a'],0.))
    def test_matrix(self):
        with svc.connection(self.path) as db:
            ts,docs,mat=r.document_matrix(db,self.catalog);self.assertEqual(ts,self.ts);self.assertEqual(mat.shape,(5,4));np.testing.assert_equal(mat,np.array([np.sum(x,axis=0) for x in self.counts.values()]));np.testing.assert_allclose(r.idf(mat),1+np.log(6/(1+np.count_nonzero(mat,axis=0))))
    def test_similarity(self):
        with svc.connection(self.path) as db:
            result=r.document_similarity(db,self.catalog,1,minimum=2,weighting='uniform');self.assertEqual(result['compared'],4);self.assertEqual([v['id'] for v in result['results']],[2,4,3]);self.assertAlmostEqual(result['results'][0]['score'],1);self.assertAlmostEqual(result['results'][-1]['score'],math.sqrt(2/3));self.assertEqual(result['results'][-1]['shared'],2)
            with self.assertRaises(ValueError):r.document_similarity(db,self.catalog,5)
    def test_block_search(self):
        with svc.connection(self.path) as db:
            q={self.ts[0]:4,self.ts[1]:4};result=r.passage_similarity(db,self.catalog,1,q,doc_limit=3,minimum=2,min_words=100);self.assertEqual(result['blocks_scanned'],6);self.assertEqual([(x['id'],x['block']) for x in result['results']],[(2,1)]);self.assertAlmostEqual(result['results'][0]['score'],1);self.assertEqual((result['results'][0]['first'],result['results'][0]['end']),(0,200))
            result=r.passage_similarity(db,self.catalog,1,q,doc_limit=3,minimum=2,min_words=1);self.assertEqual({(x['id'],x['block']) for x in result['results']},{(2,1),(4,2)});tail=next(x for x in result['results'] if x['id']==4);self.assertEqual((tail['first'],tail['end']),(200,250))
            self.assertEqual(len(r.passage_similarity(db,self.catalog,1,q,doc_limit=1,minimum=2,min_words=1)['results']),1)
    def test_invalid_and_read_only(self):
        with svc.connection(self.path) as db:
            with self.assertRaises(ValueError):r.document_similarity(db,self.catalog,99)
            with self.assertRaises(ValueError):r.passage_similarity(db,self.catalog,1,{self.ts[0]:-1})
            with self.assertRaises(sqlite3.OperationalError):db.execute('DELETE FROM stat_profiles')
    def test_corrupt_block(self):
        with contextlib.closing(sqlite3.connect(self.path)) as db,db:db.execute('UPDATE stat_profiles SET blocks=? WHERE doc=2',(zlib.compress(b'[[0,99]]'),))
        with svc.connection(self.path) as db,self.assertRaises(ValueError):r.passage_similarity(db,self.catalog,1,{self.ts[0]:1,self.ts[1]:1},doc_limit=3)
if __name__=='__main__':unittest.main()
